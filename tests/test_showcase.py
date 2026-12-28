"""Tie the downloadable examples to the source costs, including a one-cent negative test."""
import json
import unittest
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "docs/samples"


class Showcase(unittest.TestCase):
    def test_downloads(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in ("maple-draw.pdf", "maple-draw.xlsx", "bank-form.xlsx", "draw-guide.pdf",
                     "design-invoice.pdf", "pay-application.pdf", "reserve-request.pdf"):
            self.assertIn(f"(docs/samples/{name})", readme)
            self.assertTrue((SAMPLES / name).is_file())
        draw = json.loads((ROOT / "examples/construction-loan/draws/02/draw.json").read_text())
        total = sum(Decimal(c["amount"]) for c in draw["costs"])
        sources = load_workbook(SAMPLES / "maple-draw.xlsx", data_only=True)["Sources"]
        bank = load_workbook(SAMPLES / "bank-form.xlsx", data_only=True)["Request"]

        def reconcile(advance):
            self.assertEqual(total, sources["D2"].value + advance)
            self.assertEqual(advance, bank["B9"].value)
            self.assertEqual(total, bank["B7"].value)
            self.assertEqual(total, sources["D4"].value)

        with self.assertRaises(AssertionError):
            reconcile(Decimal(sources["D3"].value) + Decimal("0.01"))
        reconcile(sources["D3"].value)
        pages = PdfReader(str(SAMPLES / "maple-draw.pdf")).pages
        self.assertEqual(len(pages), 16)
        self.assertIn(f"{bank['B9'].value:,.2f}", pages[0].extract_text())
        for i, cost in enumerate(draw["costs"]):
            text = pages[7 + i].extract_text()
            self.assertIn(cost["invoice"], text)
            self.assertIn(f"{Decimal(cost['amount']):,.2f}", text)
        for name, value in (("pay-application", "177,650.00"), ("reserve-request", "50,125.00")):
            self.assertIn(value, PdfReader(str(SAMPLES / (name + ".pdf"))).pages[0].extract_text())
