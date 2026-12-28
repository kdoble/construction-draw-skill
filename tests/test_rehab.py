"""Fictional reimbursement regressions. All file mutations are on disposable copies."""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import ROOT, SCRIPTS
from engine import DrawError
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas
from rehab import Rehab


class Reimbursement(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = shutil.copytree(ROOT/"examples/internal-rehab", Path(tmp.name)/"case")
        self.log = self.p/"purchases.csv"
        self.register = self.p/"payments.csv"

    def configure(self, **changes):
        path = self.p/"rehab.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), **changes)))

    def read(self):
        return Rehab(self.p, 2)

    def test_controls(self):
        for key, val in [("requested",4000.01), ("paid_total",5499.99), ("ordered_total",7001),
                         ("advance",0), ("cash_before",7999), ("budget_total",9999)]:
            with self.subTest(key=key):
                original = (self.p/"rehab.json").read_text()
                self.configure(**{key:val})
                self.assertFalse(self.read().ok)
                (self.p/"rehab.json").write_text(original)
        self.assertTrue(self.read().ok)

    def test_installments(self):
        self.log.write_text(self.log.read_text().replace("100,A-15","100,"))
        self.assertTrue(any("missing invoice" in x for x in self.read().issues))
        self.log.write_text(self.log.read_text().replace("100,,","100,A-15,"))
        self.configure(allocations={"4":{"total":"4999.99"},"6":{"total":500}})
        self.assertTrue(any("exceed face" in x for x in self.read().issues))

    def test_offset(self):
        self.log.write_text(self.log.read_text().replace(",,5000,",",,4000,"))
        self.configure(ordered_total=6000,uncommitted_fees=3000)
        j = self.read()
        self.assertFalse(j.ok)
        self.assertEqual((j.net,j.pending,j.left),(50000,150000,-50000))

    def test_same_split_in_both(self):
        self.log.write_text(self.log.read_text().replace("L-24,,500","L-24,,250")+
                            "\n7,2025-03-18,2,Example Lights,Lighting,203,L-24,,250\n")
        self.register.write_text(self.register.read_text().replace("203,500","203,250")+
                                 "\n2025-03-18,Example Lights,Lighting,203,250,Yes\n")
        self.assertTrue(any("repeated allocation" in x for x in self.read().issues))

    def test_bank_extract(self):
        raw = (self.p/"bank.csv").read_text()
        for change in [raw.replace("201","203").replace("203,500","201,500"),
                       raw.replace("203,500","203,501"),raw.replace("Example Lights","Wrong Vendor"),
                       raw.replace("2025-03-20","2025-03-26"),raw.split("2025-03-20")[0]]:
            (self.p/"bank.csv").write_text(change)
            self.assertFalse(self.read().ok)
        (self.p/"bank.csv").write_text(raw)
        self.assertTrue(self.read().ok)

    def test_register(self):
        raw = self.register.read_text()
        for bad in [raw.replace("Yes","No"),raw.replace("Lighting","Flooring"),raw.replace("203","201"),
                    raw.replace("500,Yes","499,Yes")]:
            self.register.write_text(bad)
            self.assertFalse(self.read().ok)
        self.register.write_text(raw)
        self.assertTrue(self.read().ok)

    def test_invoice_and_payment_evidence(self):
        path = self.p/"files/payments/203.pdf"
        for bad in ["Example Lights check 9203 invoice 203 $500.00","Fictional Floors check 203 $500.00",
                    "Example Lights check 203 $499.00","Example Lights check 203 item $500.00 Total $900.00"]:
            pdf = Canvas(str(path))
            pdf.drawString(50,500,bad)
            pdf.save()
            j = self.read()
            self.assertFalse(j.ok)
            self.assertEqual(len(j.attachments),4)
        path.write_bytes(b"unreadable")
        self.assertFalse(self.read().ok)

    def test_xlsx_mapping(self):
        book = Workbook()
        with self.log.open(newline="") as f:
            for row in csv.reader(f):
                book.active.append(row)
        book.active["A1"]="Custom ID"
        book.active["I5"]="=100+1150"
        book.save(self.p/"orders.xlsx")
        self.configure(log={"file":"orders.xlsx","columns":{"id":"Custom ID"}})
        with self.assertRaises(DrawError):
            self.read()
        book.active["I5"]=1250
        book.save(self.p/"orders.xlsx")
        self.assertTrue(self.read().ok)

    def test_no_recalculation_is_not_a_pass(self):
        with patch("rehab_output.recalc_check",return_value="NOT CHECKED: test"):
            out = self.read().build()
        self.assertEqual((out/"Review.txt").read_text().count("NOT CHECKED"),1)
        self.assertIn("HOLD",(out/"Approval email draft.txt").read_text())
        self.assertIn("NOT CHECKED",load_workbook(next(out.glob("DRAFT*.xlsx")))["Review"]["A2"].value)

    def test_complete_package(self):
        run = subprocess.run([sys.executable,str(SCRIPTS/"draw.py"),"rehab",str(self.p),"2"],
                             capture_output=True,text=True)
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        out = next(self.p.glob("review-02-*"))
        self.assertIn("CHECKED: 19",(out/"Review.txt").read_text())
        wb = load_workbook(next(out.glob("FOR REVIEW*.xlsx")),data_only=True)
        self.assertEqual([wb.active[k].value for k in ("B4","B7","B8","B11","B19")],
                         [4000,6000,4000,1500,2350])
        self.assertEqual(wb["Installments"]["F2"].value,0)
        pdf = PdfReader(next(out.glob("*Package.pdf")))
        self.assertIn("4,000.00",pdf.pages[0].extract_text())
        self.assertTrue(all("FICTIONAL" in p.extract_text() for p in pdf.pages[-5:]))
        self.assertIn("$2,350.00",(out/"Approval email draft.txt").read_text())
