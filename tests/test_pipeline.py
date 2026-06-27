from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from commission_pipeline import PipelineError, run_pipeline


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


class PipelineTests(unittest.TestCase):
    def run_fixture(self, output: Path, **changes):
        arguments = {
            "input_path": FIXTURES / "invoices.csv",
            "output_dir": output,
            "start_date": date(2026, 5, 1),
            "end_date": date(2026, 6, 15),
            "roster_path": FIXTURES / "owner-roster.csv",
            "overrides_path": FIXTURES / "owner-overrides.csv",
        }
        arguments.update(changes)
        return run_pipeline(**arguments)

    def test_generates_reconciled_summary(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run"
            result = self.run_fixture(output)

            self.assertEqual(result.invoice_count, 4)
            self.assertEqual(result.grand_total, Decimal("425.00"))
            self.assertEqual(result.owner_subtotals["Alex Rivera"], Decimal("150.00"))
            self.assertEqual(result.owner_subtotals["Morgan Lee"], Decimal("275.00"))

            metadata = json.loads((output / "run-metadata.json").read_text())
            self.assertEqual(metadata["status"], "passed")
            self.assertTrue(all(metadata["reconciliation_checks"].values()))

    def test_groups_matching_dimensions_and_preserves_lineage(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run"
            self.run_fixture(output)
            with (output / "summary.csv").open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            bluebird = next(row for row in rows if row["customer"] == "Bluebird Bakery")
            self.assertEqual(bluebird["invoice_count"], "2")
            self.assertEqual(bluebird["grouped_total"], "150.00")
            self.assertEqual(bluebird["source_rows"], "3;7")

    def test_start_is_exclusive_and_end_is_inclusive(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run"
            self.run_fixture(output)
            with (output / "summary.csv").open(newline="", encoding="utf-8") as handle:
                detail = [row for row in csv.DictReader(handle) if row["record_type"] == "detail"]
            source_rows = ";".join(row["source_rows"] for row in detail).split(";")
            self.assertNotIn("2", source_rows)
            self.assertIn("8", source_rows)
            self.assertNotIn("6", source_rows)

    def test_open_ended_period_includes_later_invoice(self):
        with tempfile.TemporaryDirectory() as temporary:
            result = self.run_fixture(Path(temporary) / "run", end_date=None)
            self.assertEqual(result.invoice_count, 5)
            self.assertEqual(result.grand_total, Decimal("625.00"))

    def test_unresolved_owner_writes_exception_and_stops(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run"
            with self.assertRaisesRegex(PipelineError, "ownership exception"):
                self.run_fixture(output, overrides_path=None)
            self.assertTrue((output / "owner-exceptions.csv").exists())
            self.assertFalse((output / "summary.csv").exists())

    def test_refuses_to_overwrite_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run"
            self.run_fixture(output)
            with self.assertRaisesRegex(PipelineError, "already exists"):
                self.run_fixture(output)

    def test_source_checksum_is_stable(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run"
            before = (FIXTURES / "invoices.csv").read_bytes()
            self.run_fixture(output)
            self.assertEqual((FIXTURES / "invoices.csv").read_bytes(), before)

    def test_cli_returns_success_and_creates_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run"
            completed = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "run_commission.py"),
                    "--input",
                    str(FIXTURES / "invoices.csv"),
                    "--output-dir",
                    str(output),
                    "--start-date",
                    "2026-05-01",
                    "--end-date",
                    "2026-06-15",
                    "--roster",
                    str(FIXTURES / "owner-roster.csv"),
                    "--overrides",
                    str(FIXTURES / "owner-overrides.csv"),
                ],
                capture_output=True,
                check=False,
                text=True,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("4 invoices, grand total 425.00", completed.stdout)


if __name__ == "__main__":
    unittest.main()

