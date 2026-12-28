"""Funding controls, using only fictional project copies."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import ROOT, home
from draw import Job
from engine import DrawError, load
from funding import read_register, reconcile, report
from openpyxl import load_workbook
from test_owner import P, D1, D2, F1, build_draw, freeze
from test_reserve import run


class Funding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = patch.dict("os.environ", {})
        env.start()
        self.addCleanup(env.stop)
        home(self.base / "cache")
        self.root = shutil.copytree(ROOT / "examples/reserve-fannie-mae", self.base / "reserve")
        self.xls = self.base / "report.xlsx"
        self.entry = dict(submitted="2026-04-01", approved_on="2026-04-03", approved="8374",
                          receipts=[dict(date="2026-04-04", amount="7874", reference="ACH-1")],
                          reason="Awaiting inspection", withheld={"1": "1000"})

    def save(self, entry, number="1"):
        (self.root / "funding.json").write_text(json.dumps({number: entry}))

    def test_01_bad_register(self):
        payment = self.entry["receipts"][0]
        for changes in [dict(receipts=[payment, dict(payment, reference="ach 1", amount=1)]),
                        dict(approved=8875), dict(approved="7873.99"), dict(approved_on="2026-03-30"),
                        dict(submitted="2099-01-01"), dict(reason=" "), dict(approved="8000.001"),
                        dict(withheld={"1": 900}), dict(withheld={"2": 1000}), dict(typo=True),
                        dict(receipts=[dict(payment, date="2026-04-02")])]:
            with self.subTest(changes=changes), self.assertRaises(DrawError):
                self.save(dict(self.entry, **changes))
                report(self.root, self.xls)
        self.assertFalse(self.xls.exists())

    def test_reserve(self):
        self.save(self.entry)
        report(self.root, self.xls)
        book = load_workbook(self.xls)
        self.assertEqual(list(book["Funding"].values)[2][6:11], (7874, 0, 500, 500, 1000))
        job = Job(self.root, 2)
        self.assertEqual(job.reserve.available, 22076610)
        self.assertEqual(job.reserve.items["R1"]["previous"], 787400)
        self.assertIn("balance-does-not-tie", {x["rule"] for x in job.findings})
        with self.assertRaises(FileExistsError):
            report(self.root, self.xls)
        with self.assertRaises(DrawError):
            report(self.root, self.root / "draws/private.xlsx")

    def test_multiple_and_direct(self):
        self.entry.pop("withheld")
        self.entry.update(approved=8874)
        self.entry["receipts"].insert(0, dict(date="2026-04-10", amount=1000, reference="=SUM(1)", direct_to="Example"))
        self.save(self.entry)
        report(self.root, self.xls)
        book = load_workbook(self.xls)
        line = list(book["Funding"].values)[2]
        self.assertEqual(line[6:11], (7874, 1000, 0, 0, 0))
        self.assertEqual(line[13:16], (3, 9, None))
        self.assertEqual(book["Receipts"]["D4"].data_type, "s")
        self.assertEqual(Job(self.root, 2).reserve.available, 21976610)

    def test_cutoff(self):
        self.entry["receipts"][0]["date"] = "2026-08-10"
        self.save(self.entry)
        with self.assertRaisesRegex(DrawError, "after 2026-06-30"):
            Job(self.root, 2)
        self.entry["receipts"][0]["date"] = "2026-06-29"
        self.save(self.entry)
        path = self.root / "draws/02/draw.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), lender_balance_date="2026-06-28")))
        with self.assertRaisesRegex(DrawError, "after 2026-06-28"):
            Job(self.root, 2)

    def test_pending(self):
        self.save(dict(submitted="2026-04-01", reason="Awaiting approval"))
        row = report(self.root, self.xls)[1]
        self.assertIsNone(row["approved"])
        with self.assertRaisesRegex(DrawError, "Allocate"):
            Job(self.root, 2)

    def test_closed_is_not_funded(self):
        for name, expected in [("construction-loan", 0), ("contractor-pay-app", 16150000)]:
            row = report(ROOT / "examples" / name, self.base / (name + ".xlsx"))[1]
            self.assertEqual(row["request"], expected)
            self.assertNotIn("received", row)

    def test_construction_short(self):
        record = freeze(build_draw(P, D2, [F1]))
        self.entry.pop("withheld")
        self.entry["receipts"][0]["amount"] = "6000.25"
        self.entry["approved"] = "6000.25"
        self.save(self.entry, "2")
        rows = read_register(self.root, "construction", [F1, record])
        self.assertEqual(rows[2]["gap"], 100000)
        with self.assertRaisesRegex(DrawError, "after 2026-03-31"):
            reconcile(rows, record, {"period_to": "2026-03-31"})
        for bad in [{}, {"loan_paid": "6000.25"}, {"loan_paid": "6000.24", "ask_again": True}]:
            with self.assertRaises(DrawError):
                reconcile(rows, record, {"last_draw_paid": bad})
        reconcile(rows, record, {"last_draw_paid": dict(loan_paid="6000.25", ask_again=True)})
        rows[3] = {}
        reconcile(rows, record, {"last_draw_paid": dict(loan_paid="6000.25", ask_again=True)})
        self.assertEqual(rows[2]["status"], "Reasked in 3")
        self.save(dict(self.entry, owner_reference="Owner check 34"), "2")
        reconcile(read_register(self.root, "construction", [F1, record]), record,
                  {"last_draw_paid": dict(loan_paid="6000.25", ask_again=False)})

    def test_panel(self):
        with self.assertRaisesRegex(DrawError, "equity_first"):
            build_draw(dict(P, loan={"amount": 80000, "equity": 20000}), D1, [])
        self.assertIn(("STOP", "before-the-loan"), run(line={"completed": "2024-12-31"})[1])
