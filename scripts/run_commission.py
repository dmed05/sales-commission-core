#!/usr/bin/env python3
"""Command-line entry point for the invoice-summary pipeline."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from commission_pipeline import PipelineError, run_pipeline  # noqa: E402


def iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD") from exc


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="Create an auditable owner-level summary from an invoice CSV export."
    )
    result.add_argument("--input", required=True, type=Path, help="source invoice CSV")
    result.add_argument("--output-dir", required=True, type=Path, help="new output directory")
    result.add_argument("--start-date", required=True, type=iso_date, help="exclusive lower boundary")
    result.add_argument("--end-date", type=iso_date, help="inclusive upper boundary")
    result.add_argument("--roster", required=True, type=Path, help="approved owner roster CSV")
    result.add_argument("--overrides", type=Path, help="reviewed owner override CSV")
    return result


def main() -> int:
    args = parser().parse_args()
    try:
        outcome = run_pipeline(
            input_path=args.input,
            output_dir=args.output_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            roster_path=args.roster,
            overrides_path=args.overrides,
        )
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        f"Created {outcome.output_dir}: {outcome.invoice_count} invoices, "
        f"grand total {outcome.grand_total:.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
