import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from helpers import ROOT, home
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas
from openpyxl import Workbook

import custom_forms
import handoff
import inventory
import private_drive
import template
from draw import Job
from engine import DrawError
from evidence import sha


class Trial(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict("os.environ", {})
        env.start()
        self.addCleanup(env.stop)
        home(self.root / "cache")

    def job(self, example="construction-loan"):
        project = shutil.copytree(ROOT / "examples" / example, self.root / example,
                                  ignore=shutil.ignore_patterns("out*", "delivery_*"))
        return Job(project, 2)

    def test_inventory(self):
        (self.root / "unrecognized.pdf").touch()
        report = inventory.inventory(self.root, "reserve")
        self.assertIn("LOCATE OR CONFIRM NOT REQUIRED | Reserve balance", report)
        self.assertIn("UNCLASSIFIED | unrecognized.pdf", report)
        for file in ("paid_AP-310.pdf", "photo_AP-310.png", "AP-310.pdf"):
            (self.root / file).touch()
        row = next(s for s in inventory.inventory(self.root, "reserve").splitlines() if "Itemized bills" in s)
        self.assertEqual(row, "VERIFY | Itemized bills | AP-310.pdf")
        (self.root / "statement.pdf").touch()
        self.assertIn("VERIFY | Reserve balance", inventory.inventory(self.root, "reserve"))

    def test_intake(self):
        self.assertIn("waiver-missing", handoff.intake(self.job("broken-draw")))
        report = handoff.intake(self.job())
        for text in ("D-102", "Prior request", "173,000.00", "RECEIVED | invoice"):
            self.assertIn(text, report)

    def test_suggest(self):
        form = self.root / "bank.xlsx"
        wb = Workbook()
        for label in ["Example Bank | SAMPLE", "Project", "Loan number", "Odd total", "Signature"]:
            wb.active.append([label])
        wb.save(form)
        m = custom_forms.suggest(form)
        job = self.job()
        with self.assertRaises(DrawError):
            template.resolve(m, job.values())
        self.assertEqual(m["unresolved"], ["Sheet!B4"])
        self.assertIn("Sheet!B5", m["by_hand"])
        m.update(review_required=False, unresolved=[])
        filled, _ = template.resolve(m, job.values())
        self.assertEqual(filled["cells"]["Sheet!B2"], "Maple Example Apartments")
        self.assertNotIn("Sheet!B5", filled["cells"])

    def test_static(self):
        form, out = self.root / "form.pdf", self.root / "out.pdf"
        c = Canvas(str(form))
        c.drawString(30, 730, "Project")
        c.save()
        m = custom_forms.suggest(form)
        m.update(fields={"project": "Maple"}, positions={"project":[1, 120, 730, 4, 10]}, review_required=False)
        with self.assertRaisesRegex(DrawError, "too wide"):
            template.fill(form, m, out, locked=True)
        m["positions"]["project"][3] = 110
        m["positions"]["signature"] = [1, 120, 680, 110, 10]
        m["fields"]["signature"] = "Someone"
        with self.assertRaisesRegex(DrawError, "signature"):
            template.fill(form, m, out, locked=True)
        m["fields"].pop("signature")
        m["positions"].pop("signature")
        template.fill(form, m, out, locked=True)
        self.assertIn("Maple", PdfReader(str(out)).pages[0].extract_text())

    def test_draft(self):
        with self.assertRaisesRegex(DrawError, "draft"):
            handoff.delivery(self.job("broken-draw"))

    def test_actual_print(self):
        if not handoff.D.office_app():
            self.skipTest("Requires LibreOffice. CI runs this on Linux.")
        job = self.job()
        job.build()
        with patch.object(handoff.D, "office_app", return_value=None):
            with self.assertRaisesRegex(DrawError, "LibreOffice"):
                handoff.delivery(job)
        handoff.delivery(job)
        d = next(job.dir.glob("delivery_*"))
        with ZipFile(d / "Lender.zip") as z:
            self.assertEqual(set(z.namelist()), {"draw_02.xlsx", "lender_bank_form.xlsx", "draw_02_package.pdf"})
        pages = PdfReader(str(d / "Lender/draw_02_package.pdf")).pages
        self.assertGreater(len(pages), len(PdfReader(str(job.dir / "out/draw_02_package.pdf")).pages))
        self.assertIn("EX-1001", pages[-1].extract_text())

    def test_private(self):
        job = self.job("contractor-pay-app")
        job.build()
        handoff.delivery(job)
        d = next(job.dir.glob("delivery_*"))
        extra = d / "Lender/PRIVATE_INTAKE.txt"
        extra.write_text("not for lender")
        with self.assertRaisesRegex(DrawError, "unexpected"):
            private_drive.verify_local(job, d)
        extra.rename(self.root / "extra.txt")
        api = Drive()
        with self.assertRaisesRegex(DrawError, "owner-only"):
            private_drive.upload(job, d, api, Path)
        self.assertEqual(api.uploads, 0)
        api.shared = False
        with self.assertRaisesRegex(DrawError, "already"):
            private_drive.upload(job, d, api, Path)
        handoff.delivery(job)
        d2 = next(x for x in job.dir.glob("delivery_*") if x != d)
        self.assertEqual(private_drive.upload(job, d2, api, Path), api.url)
        self.assertEqual(api.uploads, 2)
        self.assertTrue(json.loads((d2 / "drive-receipt.json").read_text())["complete"])
        (d2 / "Lender/draw_02.xlsx").write_bytes(b"wrong")
        with self.assertRaisesRegex(DrawError, "changed"):
            private_drive.verify_local(job, d2)


class Drive:
    shared = True
    uploads = 0
    url = "https://drive.google.com/drive/folders/test"

    def create(self, body, fields, media_body=None):
        self.digest = None
        if media_body:
            self.uploads += 1
            self.digest = sha(media_body)
        self.response = {"id": body["name"] if media_body else "folder"}
        return self

    def get(self, fileId, fields):
        self.response = {"ownedByMe": True, "shared": self.shared, "trashed": False,
                         "permissions":[{"type":"user", "role":"owner"}],
                         "parents":["folder"], "sha256Checksum":self.digest, "webViewLink":self.url}
        return self

    def execute(self, num_retries):
        return self.response


class FormMatch(unittest.TestCase):
    def test_one_invoice(self):
        with tempfile.TemporaryDirectory() as temp:
            form = Path(temp) / "blank.pdf"
            c = Canvas(str(form))
            for i, field in enumerate(["project", "invoice", "amount", "date", "signature"]):
                c.acroForm.textfield(name=field, x=80, y=600-i*45)
            c.showPage()
            c.save()
            draft = custom_forms.suggest(form)
            self.assertIn("invoice", draft["unresolved"])
            draft = custom_forms.suggest(form, single_reserve=True)
            self.assertIn("signature", draft["by_hand"])
            self.assertEqual(draft["fields"]["project"], "{project}")
            self.assertEqual(draft["fields"]["amount"], "{line.1.amount}")
            self.assertEqual(draft["fields"]["invoice"], "{line.1.invoice}")
