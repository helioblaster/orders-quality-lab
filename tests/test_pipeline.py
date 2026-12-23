import csv
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline import COLUMNS, read_validate, deduplicate, validate, run

HERE = Path(__file__).resolve().parents[1]

class PipelineTests(unittest.TestCase):
    def test_amount_is_integer_cents(self):
        row = dict(zip(COLUMNS, ["O-001","2026-10-01","online","paid","250.50"]))
        self.assertEqual(validate(row)[-1], 25050)
        for value in ("-0.01", "0", "1.001", "NaN", "1e3", "Infinity"):
            with self.subTest(value=value):
                row["amount_brl"] = value
                with self.assertRaises(ValueError):
                    validate(row)
    def test_invalid_date_and_enum(self):
        row = dict(zip(COLUMNS, ["O-001","2026-13-01","online","paid","100"]))
        with self.assertRaises(ValueError): validate(row)
        row["order_date"] = "2026-10-01"
        row["status"] = "unknown"
        with self.assertRaises(ValueError): validate(row)
    def test_quarantine_conflict_and_identical_duplicate(self):
        groups, rejected = read_validate(HERE / "data" / "orders.csv")
        accepted, rejected = deduplicate(groups, rejected)
        self.assertEqual(len(accepted), 7)
        self.assertEqual(len(rejected), 5)
        self.assertNotIn("O-006", {r[0] for r in accepted})
        self.assertEqual([r[2] for r in rejected].count("conflict"), 2)
        self.assertEqual([r[2] for r in rejected].count("duplicate"), 1)
    def test_run_kpis_and_idempotent_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.assertEqual(run(HERE / "data" / "orders.csv", out), (7, 5))
            with (out / "kpis.csv").open(encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            oct_online = next(r for r in rows if (r["month"], r["channel"]) == ("2026-10", "online"))
            self.assertEqual(oct_online["order_count"], "4")
            self.assertEqual(oct_online["paid_count"], "2")
            self.assertEqual(oct_online["paid_brl"], "125.00")
            self.assertEqual(oct_online["refunded_brl"], "80.25")
            self.assertEqual(oct_online["avg_paid_ticket_brl"], "62.50")
            self.assertIn("Aceitos: 7; rejeitados: 5", (out / "dashboard.html").read_text(encoding="utf-8"))
            run(HERE / "data" / "orders.csv", out)
            with closing(sqlite3.connect(out / "orders.sqlite3")) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 7)
    def test_schema_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "wrong.csv"
            src.write_text("wrong,fields\nx,y\n")
            with self.assertRaises(ValueError):
                run(src, Path(d) / "out")
            self.assertFalse((Path(d) / "out").exists())
    def test_empty_paid_average(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "no_paid.csv"
            src.write_text(",".join(COLUMNS) + "\nO-033,2026-10-01,store,canceled,50\n")
            out = Path(d) / "out"
            run(src, out)
            with (out / "kpis.csv").open(encoding="utf-8") as f:
                row = next(csv.DictReader(f))
            self.assertEqual(row["avg_paid_ticket_brl"], "")
            self.assertEqual(row["paid_brl"], "0.00")
