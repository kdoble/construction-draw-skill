"""Fictional provider responses and local end-to-end collection."""
import base64
from email.message import EmailMessage
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from helpers import ROOT
from engine import DrawError
from rehab import Rehab, matched
import sources


class Sources(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        example = ROOT/"examples/internal-rehab"
        self.case = shutil.copytree(example, root/"case", ignore=shutil.ignore_patterns("files"))
        self.folder = shutil.copytree(example/"files", root/"inbox")
        self.config = root/"sources.json"
        self.pdf = (self.folder/"payments/201.pdf").read_bytes()

    def run_case(self, *extra):
        self.config.write_text(json.dumps([{"local":str(self.folder)}, *extra]))
        return Rehab(self.case, 2, self.config)

    def test_local_and_duplicates(self):
        (self.folder/"duplicate.pdf").write_bytes(self.pdf)
        job = self.run_case()
        self.assertTrue(job.ok, job.issues)
        self.assertEqual(len(job.attachments), 5)
        self.assertEqual(len(job.discovery.catalog), 6)
        self.assertTrue((job.discovery.folder/"inventory.json").is_file())
        (self.folder/"changed.pdf").write_bytes(self.pdf+b"\n")
        self.assertFalse(self.run_case().ok)

    def test_draw_conflict(self):
        for title in ("Draw_3_final.pdf","Draw No. 3.pdf","Draw Request 3.pdf"):
            with self.subTest(title=title):
                target = self.folder/title
                target.write_bytes(self.pdf)
                self.assertFalse(self.run_case().ok)
                target.rename(self.case/title)
        (self.folder/"payments").rename(self.folder/"Draw 3")
        self.assertFalse(self.run_case().ok)

    def test_unsafe_matches(self):
        for text in ("Acme Invoice 123 Total ($500.00)", "Acme Invoice 123 Total $500.01",
                     "Acme Invoice 456 Order 123 Total $500.00",
                     "Vendor Other Bill To Acme Invoice 123 Total $500.00"):
            self.assertFalse(matched(text,"invoice","Acme","123",50000))
        self.assertTrue(matched("Acme Invoice 123 Total $500.00","invoice","Acme","123",50000))

    def test_invoice_prose_and_estimate(self):
        def valid(text):
            return matched(text, "invoice", "Acme", "123", 50000)
        self.assertFalse(valid("Acme Invoice 123\nInvoice\n456\nTotal $500.00"))
        self.assertFalse(valid("Estimate 123\nAcme Total $500.00"))
        self.assertTrue(valid("Acme Invoice no.: 123\nbalance on another invoice\n1 $500.00\nTotal $500.00"))

    def test_email_and_bad_sibling(self):
        (self.folder/"payments/201.pdf").rename(self.case/"original.pdf")
        msg = EmailMessage()
        msg.set_content("Example")
        for data in (b"broken", self.pdf):
            msg.add_attachment(data,maintype="application",subtype="pdf",filename="../../201.pdf")
        (self.folder/"mail.eml").write_bytes(msg.as_bytes())
        job = self.run_case()
        self.assertFalse(job.ok)
        self.assertEqual(len(job.attachments),5)
        self.assertFalse((self.case.parent/"201.pdf").exists())

    def test_malformed_mime(self):
        (self.folder/"mail.eml").write_bytes(
            b"Content-Type: multipart/mixed; boundary=ABC\r\n\r\n--ABX\r\ninvalid")
        self.assertFalse(self.run_case().ok)

    def test_inventory_only(self):
        (self.folder/"payments/201.pdf").rename(self.case/"original.pdf")
        listing = self.case/"listing.json"
        listing.write_text(json.dumps([{"name":"201 Draw 3.pdf","reference":"one"}]))
        job = self.run_case({"listing":str(listing)})
        self.assertFalse(job.ok)
        self.assertTrue(job.discovery.decisions["Payment 201"]["leads"][0]["wrong_draw"])

    def test_git_and_source_failures(self):
        with patch("sources.request",side_effect=RuntimeError("private details")):
            job = self.run_case({"drive":"Example"})
            self.assertFalse(job.ok)
            self.assertNotIn("private details", str(job.issues))
        (self.case/".git").mkdir()
        with self.assertRaises(DrawError):
            self.run_case()

    def test_drive(self):
        with patch("sources.request", side_effect=[
                {"files":[{"mimeType":"application/vnd.google-apps.folder","id":"sub","name":"Draw 2"}],
                 "nextPageToken":"next"}, {"files":[]},
                {"files":[{"mimeType":"application/pdf","id":"one","name":"file.pdf"}]},self.pdf]):
            self.assertEqual(list(sources.drive("example")),[("Draw 2/file.pdf","one",self.pdf)])
        with patch("sources.request",return_value={"incompleteSearch":True}):
            self.assertFalse(self.run_case({"drive":"example"}).ok)

    def test_dropbox(self):
        with patch("sources.request",side_effect=[
                {"entries":[],"cursor":"next","has_more":True},
                {"entries":[{".tag":"file","name":"copy.PDF","id":"id:abc"}],"has_more":False},self.pdf]):
            self.assertEqual(list(sources.dropbox("/Example")),[("copy.PDF","id:abc",self.pdf)])

    def test_gmail(self):
        with patch("sources.request",side_effect=[
                {"messages":[{"id":"one"}]},
                {"payload":{"parts":[{"parts":[{"filename":"copy.pdf","body":{"attachmentId":"id"}}]}]}},
                {"data":base64.urlsafe_b64encode(self.pdf).decode()}]):
            self.assertEqual(list(sources.gmail("label:Example")),[("copy.pdf","one/0",self.pdf)])

    def test_redirect_fails_closed(self):
        with patch.dict("os.environ",{"DRAW_DRIVE_TOKEN":"fictional"}), patch("sources.HTTPSConnection") as http:
            http.return_value.getresponse.return_value.status = 302
            self.assertFalse(self.run_case({"drive":"Example"}).ok)
            self.assertEqual(http.call_count,1)
