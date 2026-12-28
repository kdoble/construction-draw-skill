"""Check the actual files linked from the example gallery."""
import json
import unittest
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "docs/samples"


def bank_split(page, hard, soft, equity):
    costs = hard + soft
    for label, amount in (("Total requested", costs), ("Paid by borrower", equity),
                          ("Paid by loan", costs - equity)):
        if f"{label} {amount:,.2f}" not in page.splitlines():
            raise ValueError(label)


class Gallery(unittest.TestCase):
    def test_lender_files(self):
        pdf = SAMPLES / "maple-delivery.pdf"
        with ZipFile(SAMPLES / "maple-delivery.zip") as bundle:
            self.assertCountEqual(bundle.namelist(), [
                "draw_02_package.pdf", "draw_02.xlsx", "lender_bank_form.xlsx"])
            self.assertEqual(bundle.read("draw_02_package.pdf"), pdf.read_bytes())
            self.assertIsNone(bundle.testzip())
        pages = PdfReader(pdf).pages
        self.assertEqual(len(pages), 17)
        form = pages[-1].extract_text()
        with self.assertRaisesRegex(ValueError, "Paid by borrower"):
            bank_split(form, 177650, 6500 + 850, 12000.01)
        bank_split(form, 357000 - 17850 - 161500, 6500 + 850, 12000)
        blocked = PdfReader(SAMPLES / "maple-blocked.pdf")
        self.assertIn("DO NOT SEND", blocked.pages[0].extract_text())

    def test_reserve(self):
        pages = PdfReader(SAMPLES / "birch-package.pdf").pages
        self.assertEqual(len(pages), 14)
        for n in (5, 8, 11):
            self.assertTrue(len(pages[n-1].images))
        book = load_workbook(SAMPLES / "birch-reserve.xlsx", data_only=True)
        cost = sum(q * rate + labor + tax for q, rate, labor, tax in
                   book["Request"].iter_rows(min_row=2, max_row=4, min_col=5,
                                             max_col=8, values_only=True))
        self.assertEqual(cost, 50125)
        self.assertEqual(book["Request"]["I5"].value, cost)
        self.assertAlmostEqual(book["Reserve account"]["C8"].value,
                               210000 + 18000 + 640.10 - 8874 - cost, places=2)

    def test_reimbursement_and_review(self):
        book = load_workbook(SAMPLES / "juniper-reconciliation.xlsx", data_only=True)
        request = sum(book["Payments"][f"G{i}"].value for i in range(2, 5))
        self.assertEqual(request, 4000)
        cash = 8000 - request - 1500 - 150
        self.assertEqual(book.active["B4"].value, request)
        self.assertEqual(book.active["B15"].value, cash)
        email = (SAMPLES / "juniper-email.txt").read_text(encoding="utf-8")
        for amount in (request, cash):
            self.assertIn(f"${amount:,.2f}", email)
        scan = PdfReader(SAMPLES / "check-203.pdf").pages[0]
        self.assertFalse(scan.extract_text().strip())
        self.assertTrue(len(scan.images))
        guide = PdfReader(SAMPLES / "scan-review.pdf").pages[0].extract_text()
        self.assertIn("Held for review", guide)
        for name, count in (("contractor-package", 6), ("juniper-package", 7)):
            self.assertEqual(len(PdfReader(SAMPLES / (name + ".pdf")).pages), count)

    def test_funding(self):
        row = load_workbook(SAMPLES / "birch-funding.xlsx", data_only=True)["Funding"][3]
        amounts = [row[i-1].value for i in (4, 6, 7, 8, 9, 10, 11)]
        requested, approved, cash, direct, unpaid, pending, gap = amounts
        self.assertEqual(amounts[:4], [8874, 8374, 6000, 1874])
        self.assertEqual(unpaid, approved - cash - direct)
        self.assertEqual(pending, requested - approved)
        self.assertEqual(gap, pending + unpaid)

    def test_listing(self):
        def read(name):
            return json.loads((ROOT / ".claude-plugin" / name).read_text(encoding="utf-8"))
        plugin = read("plugin.json")
        self.assertEqual(plugin["description"], read("marketplace.json")["plugins"][0]["description"])
        self.assertIn(plugin["version"], (ROOT / "docs/images/beta.svg").read_text(encoding="utf-8"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for item in SAMPLES.iterdir():
            if item.suffix in (".pdf", ".xlsx", ".zip", ".txt"):
                self.assertIn(f"(docs/samples/{item.name})", readme)
