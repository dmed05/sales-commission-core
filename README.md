# Auditable Sales Commission Reporting Pipeline

A deterministic CSV pipeline for turning paid-invoice exports into owner-level
payment-review summaries. It preserves source lineage, stops on ambiguous owner
assignments, and reconciles counts and totals before a human approval step.

This is the public, synthetic-data implementation of an active operational
workflow. Production invoices, customer information, employee data, approvals,
and organization-specific rules remain in a separate private repository.

> **Scope:** This project summarizes qualifying invoice value. It does not
> calculate commission owed or declare a report ready for payment.

## Why I built it

The original process required repeated spreadsheet filtering, manual ownership
checks, grouping, and total verification. That made exceptions difficult to see
and made it expensive to prove that every reported value came from the source.

I translated that process into explicit stages and controls:

- validate the export before processing;
- apply documented date and status boundaries;
- stop when owner evidence is blank, unfamiliar, or conflicting;
- preserve source-row identifiers through every summary group;
- use `Decimal` rather than binary floating point for money;
- reconcile invoice counts, totals, owners, and lineage;
- leave final payment readiness as a human decision.

## Operational impact

| Before | With the pipeline |
|---|---|
| Repeated manual filtering | Reproducible CLI invocation |
| Ownership ambiguity hidden in rows | Dedicated exception artifact and hard stop |
| Totals checked separately | Reconciliation runs with report generation |
| Weak connection to source data | Source-row lineage in every report group |
| Easy to overwrite a prior draft | New output directory required for each run |

## My role and design decisions

I mapped the manual payment-review process into explicit validation, selection,
ownership, grouping, and reconciliation stages. I defined the data contracts,
built the standard-library Python pipeline and CLI, added automated control
tests, and separated the reusable implementation from private operational data.

The key design decision was to fail closed when ownership is ambiguous rather
than produce a plausible but unverified result. I also kept payment approval
outside the automation boundary: the pipeline prepares auditable evidence, and
a human reviewer decides whether that evidence is ready for payment use.

## Demonstrated engineering skills

- Requirements and workflow design for a real operational process
- Defensive CSV validation and deterministic data transformation
- Exact financial arithmetic with `decimal.Decimal`
- Exception handling with explicit human review boundaries
- Checksums, lineage, reconciliation, and immutable outputs
- Standard-library Python with automated tests and GitHub Actions
- Privacy-conscious separation of reusable code from production data

## Quick start

Requires Python 3.11 or newer. The runtime has no third-party dependencies.

```bash
python3 scripts/run_commission.py \
  --input tests/fixtures/invoices.csv \
  --output-dir demo-output \
  --start-date 2026-05-01 \
  --end-date 2026-06-15 \
  --roster tests/fixtures/owner-roster.csv \
  --overrides tests/fixtures/owner-overrides.csv
```

Expected terminal result:

```text
Created demo-output: 4 invoices, grand total 425.00
```

The command writes:

- `summary.csv`: grouped detail, owner subtotals, grand total, and lineage;
- `owner-exceptions.csv`: unresolved ownership evidence (empty on success);
- `run-metadata.json`: boundaries, checksums, totals, and reconciliation checks.

Run the test suite:

```bash
python3 -m unittest discover -s tests -v
```

## Processing model

```mermaid
flowchart LR
    A[Invoice export] --> B[Validate schema]
    B --> C[Select paid invoices]
    C --> D[Audit ownership]
    D -->|Ambiguous| E[Exception report]
    E --> F[Human-reviewed override]
    F --> D
    D -->|Resolved| G[Group summaries]
    G --> H[Reconcile evidence]
    H --> I[Human payment review]
```

The start date is exclusive and the optional end date is inclusive. A qualifying
row must have `Status` equal to `Paid`. Owner and contact-owner fields must agree
and match the approved roster unless a documented override resolves that source
row.

See [Architecture](docs/architecture.md) for the control boundaries and artifact
model.

## Repository map

```text
commission_pipeline/       Processing and reconciliation logic
scripts/run_commission.py  CLI entry point
tests/fixtures/            Fictional demonstration data
tests/test_pipeline.py     Behavioral and control tests
docs/architecture.md       Design decisions and private/public boundary
.github/workflows/         CI across supported Python versions
```

## Privacy boundary

All names and businesses in `tests/fixtures/` are fictional. Do not copy
production exports or generated operational reports into this repository.
`.gitignore` is only a guardrail; every staged change must still be reviewed.
See [SECURITY.md](SECURITY.md).

## Current status

The public MVP implements validation, selection, owner resolution, grouped
summaries, checksums, and four reconciliation controls. Planned work includes a
formal run manifest, richer exception approval metadata, per-owner report files,
and property-based test coverage.

## License

No open-source license has been selected yet. Until one is added, the default
copyright restrictions apply. Choose a license intentionally before inviting
external reuse or contributions.
