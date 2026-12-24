"""Runs the command line on the example projects, as a user would."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from openpyxl import load_workbook
from pypdf import PdfReader
from helpers import FIX, ROOT, SCRIPTS, home
from engine import DrawError
import documents, template

EX = ROOT / "examples"
def text(p): return "\n".join(x.extract_text() for x in PdfReader(str(p)).pages)

class Case(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.t); home(self.t / "home")
    def copy(self, name): return shutil.copytree(EX / name, self.t / name)
    def draw(self, cmd, p, n):
        r = subprocess.run([sys.executable, str(SCRIPTS / "draw.py"), cmd, str(p), str(n)], capture_output=True, text=True, env=os.environ); return r.returncode, r.stdout + r.stderr
    def edit(self, f, fn):
        d = json.loads(f.read_text()); fn(d); f.write_text(json.dumps(d))

class Packages(Case):
    def test_construction(self):
        p = self.copy("construction-loan"); code, out = self.draw("build", p, 2); self.assertEqual(code, 0, out); o = p / "draws/02/out"
        t = text(o / "draw_02_package.pdf")
        for want in ("185,000.00", "177,650.00", "173,000.00", "547,000.00", "Inspection report", "APP-2"): self.assertIn(want, t)
        self.assertNotIn("DRAFT", t); self.assertEqual(len(list((o / "waivers_to_sign").glob("*.pdf"))), 4); self.assertIn("CHECKED", out)
    def test_broken_shows_every_planted_fault_in_the_pdf(self):
        p = self.copy("broken-draw"); code, out = self.draw("build", p, 2); self.assertEqual(code, 1)
        for r in ("invoice-drawn-before", "pay-app-ties", "stated-total", "waiver-amount", "waiver-missing", "document-missing", "file-not-found", "sov-ties-to-contract", "previous-work", "tennessee-escrow-short", "invoice-old"): self.assertIn(r, out)
        t = text(p / "draws/02/out/DRAFT_draw_02_package.pdf"); self.assertIn("DRAFT", t); self.assertIn("Schedule of values is 762,000.00", t); self.assertIn("WRONG AMOUNT", t)
        self.assertEqual(self.draw("close", p, 2)[0], 2)
    def test_reserves(self):
        for name, n, total in (("reserve-fannie-mae", 2, "50,125.00"), ("repair-escrow-freddie-mac", 1, "22,500.00")):
            p = self.copy(name); code, out = self.draw("build", p, n); self.assertEqual(code, 0, out); self.assertIn(total, text(p / f"draws/0{n}/out/1_request.pdf"))
    def test_official_hud_form_is_filled_inside_the_package(self):
        p = self.copy("reserve-hud"); code, out = self.draw("build", p, 1); self.assertEqual(code, 0, out)
        t = "\n".join(x.extract_text() for x in PdfReader(str(p / "draws/01/out/draw_01_package.pdf")).pages if "Funds Authorizations" in x.extract_text())
        for want in ("OMB Approval No. 2502-0555", "Oak Example Senior Homes", "EX-4004", "18,400.00", "3,048.00", "21,448.00", "148,205.00"): self.assertIn(want, t)
        f = PdfReader(str(p / "draws/01/out/HUD-9250_to_sign.pdf")).get_fields()
        for k in ("SIGNATURE0", "Date", "Print Name", "NAME", "Name", "Name-0", "Date-0", "Signature1"): self.assertFalse(f[k].get("/V"), k)
        self.assertEqual(f["Residual Receipts"].get("/V", "/Off"), "/Off"); self.assertEqual(f["Reserve for Replacements"]["/V"], "/On")
    def test_unchecked_or_changed_form_blocks(self):
        p = self.copy("reserve-hud"); home(self.t / "home", HUD_9250={"result": "CHANGED"}); code, out = self.draw("check", p, 1); self.assertEqual(code, 1); self.assertIn("form-version", out)
        g = self.copy("repair-escrow-freddie-mac"); home(self.t / "home", WAIVER_GA={"result": "CANNOT TELL"}); code, out = self.draw("build", g, 1); self.assertEqual(code, 1); self.assertTrue((g / "draws/01/out/DRAFT_draw_01_package.pdf").exists())
    def test_history_cannot_be_edited(self):
        p = self.copy("construction-loan"); self.edit(p / "draws/01/closed.json", lambda d: d.update(total=d["total"] - 100)); self.assertEqual(self.draw("check", p, 2)[0], 2)
        p2 = self.copy("reserve-fannie-mae"); (p2 / "draws/01/closed.json").unlink(); self.assertEqual(self.draw("check", p2, 2)[0], 2)
    def test_unpaid_vendor_gets_no_unconditional_waiver(self):
        p = self.copy("construction-loan"); self.edit(p / "draws/02/draw.json", lambda d: d.update(previous_paid=["Example Design Studio"])); _, out = self.draw("build", p, 2)
        self.assertIn("NOT WRITTEN", out); self.assertFalse((p / "draws/02/out/waivers_to_sign/Sample_Builders_Inc_previous_unconditional.pdf").exists())
    def test_files_stay_in_the_folder(self):
        p = self.copy("construction-loan"); self.edit(p / "draws/02/draw.json", lambda d: d["costs"][1].update(file="../../../project.json")); self.assertEqual(self.draw("check", p, 2)[0], 2)
    def test_contractor_only(self):
        p = self.copy("construction-loan"); self.edit(p / "project.json", lambda d: d.update(type="contractor")); code, out = self.draw("build", p, 2); self.assertEqual(code, 0, out)
        self.assertIn("177,650.00", out); self.assertIn("161,500.00", out); self.assertTrue((p / "draws/02/out/2_pay_application.pdf").exists())

class Forms(Case):
    def test_lender_excel(self):
        L, out = EX / "lender-form", self.t / "o.xlsx"; n = template.fill(L / "blank_form.xlsx", json.loads((L / "map.json").read_text()), out)
        ws = load_workbook(out)["Request"]; self.assertEqual((n, ws["B5"].value, ws["B7"].value), (5, 177650, "=B5+B6"))
        for bad in ({"Request!B7": 1}, {"Nope!A1": 1}, {}):
            with self.assertRaises(DrawError): template.fill(L / "blank_form.xlsx", {"cells": bad}, out)
    def test_pdf_refuses_signature_and_unknown_fields(self):
        for bad in ({"SIGNATURE0": "Someone"}, {"No such field": "x"}):
            with self.assertRaises(DrawError): template.fill(FIX / "hud_9250_blank.pdf", {"fields": bad}, self.t / "o.pdf")
    def test_recalc_catches_a_wrong_total(self):
        if not shutil.which("soffice"): self.skipTest("LibreOffice is not installed")
        p = self.copy("reserve-hud"); self.draw("build", p, 1); x = p / "draws/01/out/draw_01.xlsx"
        self.assertIn("CHECKED", documents.recalc_check(x, {("Reserve account", "C6"): 14820500}))
        try: r = documents.recalc_check(x, {("Reserve account", "C6"): 14820501})
        except DrawError: return
        self.assertNotIn("CHECKED:", r)

if __name__ == "__main__": unittest.main()
