"""Fictional scan tests. No remote data or fonts required."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from helpers import ROOT
import pypdfium2 as pdfium
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from rehab import Rehab
from scan_ocr import engine


class ScanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.case = shutil.copytree(ROOT/"examples/internal-rehab", root/"case")
        self.folder = root/"inbox"
        self.folder.mkdir()
        self.cfg = root/"sources.json"
        self.cfg.write_text(json.dumps([{"local":str(self.folder)}]))

    def image(self, filename, label, header=False):
        raw = BytesIO()
        c = Canvas(raw, pagesize=(600,300))
        c.setFont("Helvetica", 28)
        for i, line in enumerate(["Example Lights",label,"Total $500.00"]):
            c.drawString(30,250-65*i,line)
        c.save()
        with pdfium.PdfDocument(raw.getvalue()) as doc:
            image = doc[0].render(scale=2).to_pil().copy()
        c = Canvas(str(filename), pagesize=(612,792))
        if header:
            c.drawString(15,770,"Example Lights Invoice L-24 Total $500.00")
            c.drawImage(ImageReader(image),15,250,260,130)
        else:
            c.drawImage(ImageReader(image),6,280,600,300)
        c.save()

    def test_mixed_native_and_raster(self):
        target = self.case/"files/invoices/Example Lights L-24.pdf"
        self.image(target,"Draw 9",True)
        self.assertFalse(Rehab(self.case,2).ok)
        with patch("scan_ocr.engine",return_value="fake"), patch("scan_ocr.recognize",return_value="Draw 9"):
            job = Rehab(self.case,2,self.cfg)
        self.assertFalse(job.ok)
        self.assertIn("Check draw number",str(job.issues))

    def test_missing_engine(self):
        (self.case/"files/payments/203.pdf").rename(self.case/"backup.pdf")
        self.image(self.folder/"Check 203.pdf","Check 203")
        with patch("scan_ocr.engine",return_value=None):
            job = Rehab(self.case,2,self.cfg)
        self.assertFalse(job.ok)
        self.assertIn("Tesseract unavailable",str(job.discovery.catalog))

    def test_addresses_do_not_supply_references(self):
        self.image(self.folder/"document.pdf","Example Street")
        with patch("scan_ocr.engine",return_value="fake"), patch("scan_ocr.recognize",
                return_value="Example Lights 203 Main Street Total $500.00"):
            job = Rehab(self.case,2,self.cfg)
        self.assertEqual(job.discovery.decisions["Payment 203"]["ocr"],[])

    def test_receipt_needs_both_number_and_amount(self):
        from discovery import Discovery
        self.image(self.folder/"document.pdf","Example")
        with patch("scan_ocr.engine",return_value="fake"), patch("scan_ocr.recognize",
                return_value="Transaction ID: 55512387654 Total $500.00"):
            data = Discovery(self.case,self.cfg,2)
        for ident, amount, expected in [("Card-87654",50001,False),("Card-87655",50000,False), ("Card-55512",50000,False),
                                        ("Card-87654",50000,True)]:
            self.assertEqual(data.find("receipt","invoice","Acme",ident,amount,[],False),[])
            self.assertEqual(bool(data.decisions["receipt"]["ocr"]),expected)

    def test_real_engine(self):
        if not engine():
            self.skipTest("Install Tesseract with English for the OCR integration test")
        (self.case/"files/payments/203.pdf").rename(self.case/"backup.pdf")
        (self.case/"files/invoices/Example Lights L-24.pdf").rename(self.case/"invoice.pdf")
        self.image(self.folder/"a.pdf","Check 203")
        self.image(self.folder/"b.pdf","Invoice L-24")
        job = Rehab(self.case,2,self.cfg)
        self.assertFalse(job.ok)
        for title in ["Payment 203","Invoice Example Lights L-24"]:
            decision = job.discovery.decisions[title]
            self.assertEqual(decision["status"],"Scan needs visual verification")
            signal, = decision["ocr"]
            self.assertTrue(all(signal[k] for k in ("identifier","vendor","amount")),signal)
        self.assertEqual(len(job.attachments),3)
