# Architecture and Control Boundaries

## Design objective

Produce a reproducible payment-review summary without allowing the software to
make business decisions that require human authority. The pipeline automates
mechanical checks and transformations; ownership exceptions and payment approval
remain explicit gates.

## Stage responsibilities

| Stage | Responsibility | Failure behavior |
|---|---|---|
| Validate | Confirm required headers and parseable fields | Stop without a report |
| Select | Apply status and registered date boundaries | Exclude nonqualifying rows |
| Resolve | Compare owner fields, roster, and reviewed overrides | Write exceptions and stop |
| Summarize | Group by owner, date, customer, and service | Preserve source-row lineage |
| Reconcile | Recompute counts, totals, uniqueness, and roster membership | Mark the run failed |
| Review | Decide whether the evidence is payment-ready | Human-only decision |

## Artifact lineage

```text
source CSV (read only)
    |
    +-- SHA-256 recorded in run-metadata.json
    |
    +-- qualifying source row numbers
            |
            +-- owner-exceptions.csv (when review is required)
            |
            +-- summary.csv detail groups
                    |
                    +-- owner subtotals
                    +-- grand total
                    +-- summary SHA-256 in run-metadata.json
```

Each detail group retains semicolon-delimited source row numbers. Reconciliation
checks that qualifying source rows are unique, all owners are approved, and the
detail count and total match the run-level values.

## Key decisions

### Exact money representation

Monetary strings are parsed into `Decimal` and quantized to cents. Binary
floating-point values never enter financial calculations.

### Explicit ownership failure

A blank, conflicting, or unknown owner is an exception. The pipeline does not
guess, prefer one source field silently, or assign a default owner. A reviewed
override must identify the source row, approved owner, and reason.

### Output overwrite refusal

The output directory must not already exist. This protects prior evidence and
makes reruns deliberate rather than silently destructive.

### Standard-library runtime

The runtime uses only Python's standard library. This keeps deployment simple
and reduces the dependency surface for a small, sensitive-data workflow.

## Public and private repository split

```text
public core repository             private operations repository
----------------------             -----------------------------
processing engine                 real invoice exports
synthetic fixtures                real generated reports
generic schemas                   employee/customer configuration
tests and CI                      reviewed overrides and approvals
architecture decisions           organization-specific procedures
```

Generic improvements begin with a synthetic regression test in the public
repository. A tagged public release can then be adopted by the private
operations repository without moving production data across the boundary.

