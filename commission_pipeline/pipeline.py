"""Deterministic, standard-library invoice processing."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable


REQUIRED_COLUMNS = (
    "Status",
    "Date Paid",
    "Name",
    "Service Name",
    "Total",
    "Owner",
    "Contact Owner",
)

SUMMARY_COLUMNS = (
    "resolved_owner",
    "payment_date",
    "customer",
    "service",
    "invoice_count",
    "grouped_total",
    "source_rows",
    "record_type",
)

EXCEPTION_COLUMNS = (
    "source_row",
    "customer",
    "date_paid",
    "total",
    "source_owner",
    "source_contact_owner",
    "exception_reason",
)


class PipelineError(Exception):
    """A user-correctable validation or processing failure."""


@dataclass(frozen=True)
class Invoice:
    source_row: int
    payment_date: date
    customer: str
    service: str
    total: Decimal
    owner: str
    contact_owner: str


@dataclass(frozen=True)
class ResolvedInvoice:
    invoice: Invoice
    resolved_owner: str


@dataclass(frozen=True)
class RunResult:
    invoice_count: int
    grand_total: Decimal
    owner_subtotals: dict[str, Decimal]
    output_dir: Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def _parse_date(value: str, source_row: int) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise PipelineError(
            f"row {source_row}: Date Paid must use YYYY-MM-DD, got {value!r}"
        ) from exc


def _parse_money(value: str, source_row: int) -> Decimal:
    normalized = value.strip().replace("$", "").replace(",", "")
    try:
        amount = Decimal(normalized)
    except InvalidOperation as exc:
        raise PipelineError(f"row {source_row}: invalid Total {value!r}") from exc
    if not amount.is_finite():
        raise PipelineError(f"row {source_row}: Total must be finite")
    return amount.quantize(Decimal("0.01"))


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise PipelineError("input CSV has no header row")
            rows = [{key: value or "" for key, value in row.items()} for row in reader]
            return reader.fieldnames, rows
    except OSError as exc:
        raise PipelineError(f"could not read {path}: {exc}") from exc


def _load_roster(path: Path) -> set[str]:
    fieldnames, rows = _read_csv(path)
    if "owner" not in fieldnames:
        raise PipelineError("roster CSV must contain an 'owner' column")
    roster = {row["owner"].strip() for row in rows if row["owner"].strip()}
    if not roster:
        raise PipelineError("roster CSV contains no owners")
    return roster


def _load_overrides(path: Path | None, roster: set[str]) -> dict[int, str]:
    if path is None:
        return {}
    fieldnames, rows = _read_csv(path)
    required = {"source_row", "resolved_owner", "reason"}
    missing = required.difference(fieldnames)
    if missing:
        raise PipelineError(f"override CSV missing columns: {', '.join(sorted(missing))}")
    overrides: dict[int, str] = {}
    for csv_row, row in enumerate(rows, start=2):
        try:
            source_row = int(row["source_row"])
        except ValueError as exc:
            raise PipelineError(f"override row {csv_row}: invalid source_row") from exc
        owner = row["resolved_owner"].strip()
        if owner not in roster:
            raise PipelineError(f"override row {csv_row}: owner {owner!r} is not in roster")
        if not row["reason"].strip():
            raise PipelineError(f"override row {csv_row}: reason is required")
        if source_row in overrides:
            raise PipelineError(f"duplicate override for source row {source_row}")
        overrides[source_row] = owner
    return overrides


def _select_invoices(
    fieldnames: Iterable[str],
    rows: list[dict[str, str]],
    start_date: date,
    end_date: date | None,
) -> list[Invoice]:
    missing = set(REQUIRED_COLUMNS).difference(fieldnames)
    if missing:
        raise PipelineError(f"input CSV missing columns: {', '.join(sorted(missing))}")
    selected: list[Invoice] = []
    for source_row, row in enumerate(rows, start=2):
        if row["Status"].strip() != "Paid":
            continue
        payment_date = _parse_date(row["Date Paid"], source_row)
        if payment_date <= start_date or (end_date and payment_date > end_date):
            continue
        selected.append(
            Invoice(
                source_row=source_row,
                payment_date=payment_date,
                customer=row["Name"].strip(),
                service=row["Service Name"].strip(),
                total=_parse_money(row["Total"], source_row),
                owner=row["Owner"].strip(),
                contact_owner=row["Contact Owner"].strip(),
            )
        )
    return selected


def _exception_reason(invoice: Invoice, roster: set[str]) -> str | None:
    if not invoice.owner or not invoice.contact_owner:
        return "blank owner field"
    if invoice.owner != invoice.contact_owner:
        return "owner fields conflict"
    if invoice.owner not in roster:
        return "owner is not in approved roster"
    return None


def _write_csv(path: Path, columns: Iterable[str], rows: Iterable[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns))
        writer.writeheader()
        writer.writerows(rows)


def _resolve(
    invoices: list[Invoice], roster: set[str], overrides: dict[int, str], output_dir: Path
) -> list[ResolvedInvoice]:
    resolved: list[ResolvedInvoice] = []
    exceptions: list[dict[str, object]] = []
    selected_rows = {invoice.source_row for invoice in invoices}
    unused_overrides = set(overrides).difference(selected_rows)
    if unused_overrides:
        values = ", ".join(str(value) for value in sorted(unused_overrides))
        raise PipelineError(f"overrides reference non-qualifying source rows: {values}")

    for invoice in invoices:
        reason = _exception_reason(invoice, roster)
        if reason and invoice.source_row not in overrides:
            exceptions.append(
                {
                    "source_row": invoice.source_row,
                    "customer": invoice.customer,
                    "date_paid": invoice.payment_date.isoformat(),
                    "total": f"{invoice.total:.2f}",
                    "source_owner": invoice.owner,
                    "source_contact_owner": invoice.contact_owner,
                    "exception_reason": reason,
                }
            )
            continue
        owner = overrides.get(invoice.source_row, invoice.owner)
        resolved.append(ResolvedInvoice(invoice=invoice, resolved_owner=owner))

    _write_csv(output_dir / "owner-exceptions.csv", EXCEPTION_COLUMNS, exceptions)
    if exceptions:
        raise PipelineError(
            f"{len(exceptions)} ownership exception(s) require review; "
            f"see {output_dir / 'owner-exceptions.csv'}"
        )
    return resolved


def _summary_rows(
    resolved: list[ResolvedInvoice],
) -> tuple[list[dict[str, object]], dict[str, Decimal], Decimal]:
    groups: dict[tuple[str, date, str, str], list[ResolvedInvoice]] = defaultdict(list)
    for item in resolved:
        invoice = item.invoice
        groups[(item.resolved_owner, invoice.payment_date, invoice.customer, invoice.service)].append(item)

    owner_subtotals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    rows: list[dict[str, object]] = []
    for key in sorted(groups, key=lambda value: (value[0].casefold(), -value[1].toordinal(), value[2], value[3])):
        owner, payment_date, customer, service = key
        items = groups[key]
        total = sum((item.invoice.total for item in items), Decimal("0.00"))
        owner_subtotals[owner] += total
        rows.append(
            {
                "resolved_owner": owner,
                "payment_date": payment_date.isoformat(),
                "customer": customer,
                "service": service,
                "invoice_count": len(items),
                "grouped_total": f"{total:.2f}",
                "source_rows": ";".join(str(item.invoice.source_row) for item in items),
                "record_type": "detail",
            }
        )

    for owner in sorted(owner_subtotals, key=str.casefold):
        owner_items = [item for item in resolved if item.resolved_owner == owner]
        rows.append(
            {
                "resolved_owner": owner,
                "payment_date": "",
                "customer": "",
                "service": "",
                "invoice_count": len(owner_items),
                "grouped_total": f"{owner_subtotals[owner]:.2f}",
                "source_rows": ";".join(str(item.invoice.source_row) for item in owner_items),
                "record_type": "owner_subtotal",
            }
        )
    grand_total = sum(owner_subtotals.values(), Decimal("0.00"))
    rows.append(
        {
            "resolved_owner": "",
            "payment_date": "",
            "customer": "",
            "service": "",
            "invoice_count": len(resolved),
            "grouped_total": f"{grand_total:.2f}",
            "source_rows": ";".join(str(item.invoice.source_row) for item in resolved),
            "record_type": "grand_total",
        }
    )
    return rows, dict(owner_subtotals), grand_total


def run_pipeline(
    *,
    input_path: Path,
    output_dir: Path,
    start_date: date,
    end_date: date | None,
    roster_path: Path,
    overrides_path: Path | None = None,
) -> RunResult:
    """Validate, select, resolve, summarize, and reconcile one invoice export."""
    if end_date and end_date <= start_date:
        raise PipelineError("end date must be after start date")
    if output_dir.exists():
        raise PipelineError(f"output directory already exists: {output_dir}")
    output_dir.mkdir(parents=True)

    try:
        fieldnames, source_rows = _read_csv(input_path)
        roster = _load_roster(roster_path)
        overrides = _load_overrides(overrides_path, roster)
        invoices = _select_invoices(fieldnames, source_rows, start_date, end_date)
        resolved = _resolve(invoices, roster, overrides, output_dir)
        summary_rows, owner_subtotals, grand_total = _summary_rows(resolved)
        summary_path = output_dir / "summary.csv"
        _write_csv(summary_path, SUMMARY_COLUMNS, summary_rows)

        detail_count = sum(int(row["invoice_count"]) for row in summary_rows if row["record_type"] == "detail")
        detail_total = sum(
            (Decimal(str(row["grouped_total"])) for row in summary_rows if row["record_type"] == "detail"),
            Decimal("0.00"),
        )
        checks = {
            "selected_count_matches_summary": detail_count == len(resolved),
            "selected_total_matches_summary": detail_total == grand_total,
            "source_rows_are_unique": len({item.invoice.source_row for item in resolved}) == len(resolved),
            "all_owners_are_approved": all(item.resolved_owner in roster for item in resolved),
        }
        metadata = {
            "status": "passed" if all(checks.values()) else "failed",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "boundaries": {
                "exclusive_start_date": start_date.isoformat(),
                "inclusive_end_date": end_date.isoformat() if end_date else None,
            },
            "source_sha256": _sha256(input_path),
            "summary_sha256": _sha256(summary_path),
            "invoice_count": len(resolved),
            "grand_total": f"{grand_total:.2f}",
            "owner_subtotals": {owner: f"{total:.2f}" for owner, total in owner_subtotals.items()},
            "reconciliation_checks": checks,
        }
        (output_dir / "run-metadata.json").write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        if not all(checks.values()):
            raise PipelineError("internal reconciliation failed")
        return RunResult(len(resolved), grand_total, owner_subtotals, output_dir)
    except Exception:
        # Preserve exception evidence, but remove an empty directory created before validation.
        if output_dir.exists() and not any(output_dir.iterdir()):
            output_dir.rmdir()
        raise

