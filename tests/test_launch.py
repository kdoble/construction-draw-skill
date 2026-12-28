"""Release checks use only fictional files and isolated source responses."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from helpers import ROOT, SCRIPTS
sys.path.insert(0,str(ROOT))
from tools.privacy import check
import start
from engine import DrawError
from rehab import Rehab
from review_scans import run, interactive
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas
from openpyxl import load_workbook


class Launch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_privacy_negative_controls(self):
        for name,data in [
                ("notes.md",b"ghp_"+b"A"*36),
                ("README.md",b"routing "+b"number 000000000"),
                ("docs/file.md",b"private"+"@invalid.test".encode()),
                ("notes.md",b"Example confidential site"),
                ("docs/file.md",b"%PDF-1.7"),
                ("examples/real.json",b"{}"),
                ("projects/job/order.pdf",b"abc"),
                ("data.xlsx",b"PK"),
                (".env.local",b""),
                ("review-02-test/data.md",b"")]:
            self.assertTrue(check(name,data,{},["confidential site"]),name)
        assets = {"demo.pdf":hashlib.sha256(b"approved").hexdigest()}
        self.assertTrue(check("demo.pdf",b"changed",assets))
        self.assertIsNone(check("demo.pdf",b"approved",assets))
        self.assertIsNone(check("docs/test.md",b"Fictional example",{}))

    def test_dependency_diagnostic(self):
        with patch("start.missing_packages",return_value="openpyxl"):
            self.assertFalse(start.diagnose())
        with patch("start.works",return_value=False):
            self.assertFalse(start.diagnose())

    def test_demo(self):
        with patch.dict(os.environ,{"CONSTRUCTION_DRAW_HOME":str(self.root/"home")}):
            self.assertEqual(start.demo(self.root),0)
        folder = next(self.root.glob("Maple-Demo-*/construction-loan/draws/02"))
        out = folder/"out"
        self.assertIn("173,000.00",(out/"READ_FIRST.txt").read_text(encoding="utf-8"))
        self.assertEqual(len(PdfReader(out/"draw_02_package.pdf").pages),16)
        self.assertTrue(next(folder.glob("delivery_*/Lender.zip")).is_file())
        self.assertTrue((out/"lender_bank_form.xlsx").is_file())

    def test_three_fictional_downloads(self):
        cfg = self.root/"connections.local.json"
        cfg.write_text(json.dumps(dict(drive="Sample",dropbox="/Example",gmail="label:example")))
        def replies(data):
            return [{"files":[{"mimeType":"application/pdf","id":"one","name":"test.pdf"}]},data,
                    {"entries":[{".tag":"file","name":"test.pdf","id":"id:abc"}],"has_more":False},data,
                    {"messages":[{"id":"one"}]},
                    {"payload":{"filename":"test.pdf","body":{"attachmentId":"abc"}}},
                    {"data":base64.urlsafe_b64encode(data).decode()}]
        for data,code in [(b"wrong file",1),(start.SAMPLE.read_bytes(),0)]:
            with patch("sources.request",side_effect=replies(data)) as http:
                self.assertEqual(start.connections(cfg),code)
                self.assertEqual(http.call_count,7)

    def project(self, extra=False):
        folder = shutil.copytree(ROOT/"examples/internal-rehab",self.root/"case",
                                 ignore=shutil.ignore_patterns("review-*"))
        scan = folder/"files/payments/203.pdf"
        c = Canvas(str(scan))
        c.drawString(20,720,"Fictional check for manual review")
        c.showPage()
        c.showPage()
        c.save()
        (self.root/"empty").mkdir()
        cfg = self.root/"cfg"
        cfg.write_text(json.dumps([{"local":str(self.root/"empty")}]))
        if extra:
            p = folder/"rehab.json"
            p.write_text(json.dumps(dict(json.loads(p.read_text()),requested=4000.01)))
        with patch("scan_ocr.engine",return_value=None):
            job = Rehab(folder,2,cfg)
        self.assertFalse(job.ok)
        self.assertIn("Scan needs visual verification",str(job.issues))
        self.case, self.scan = folder,scan
        return job

    def approve(self, job):
        def human(prompt):
            if "name" in prompt:
                return "Fictional Reviewer"
            path = next(job.discovery.folder.glob("Inspect-*"))
            pages = PdfReader(path).pages
            self.assertEqual(len(pages),2)
            return "CONFIRM "+re.search(r"Review code (\d{6})",pages[-1].extract_text())[1]
        run(job,human)

    def test_wrong_code_and_no_pipe(self):
        job = self.project()
        with patch("sys.stdin.isatty",return_value=False), self.assertRaises(DrawError):
            interactive(job)
        with self.assertRaises(DrawError):
            run(job,lambda _: "no")
        self.assertFalse(job.ok)

    def test_rejection(self):
        job = self.project()
        run(job,lambda _: "REJECT")
        self.assertFalse(job.ok)
        self.assertEqual(len(job.attachments),4)
        self.assertEqual(json.loads(job.review_log.read_text())["decision"],"rejected")

    def test_approval_and_rebuild(self):
        job = self.project()
        self.approve(job)
        self.assertTrue(job.ok,job.issues)
        output = job.build()
        self.assertTrue(job.ok,job.issues)
        record = json.loads((output/"Scan decisions.jsonl").read_text())
        self.assertEqual(record["decision"],"confirmed")
        self.assertEqual(record["sha256"],hashlib.sha256(self.scan.read_bytes()).hexdigest())
        self.assertEqual(record["cents"],50000)
        self.assertEqual(len(job.attachments),5)
        sheet = load_workbook(next(output.glob("FOR REVIEW*.xlsx")))["Evidence"]
        self.assertIn("Visually confirmed",[x[1] for x in sheet.values])
        pdf = PdfReader(next(output.glob("*Package.pdf")))
        self.assertIn("Fictional check",pdf.pages[-2].extract_text())
        self.scan.write_bytes(b"changed")
        with self.assertRaises(DrawError):
            job.build()

    def test_hold_survives_confirmation(self):
        job = self.project(extra=True)
        self.approve(job)
        self.assertFalse(job.ok)
        self.assertIn("Requested amount",str(job.issues))
        (self.case/"payments.csv").write_bytes(b"changed")
        with self.assertRaises(DrawError):
            job.build()
