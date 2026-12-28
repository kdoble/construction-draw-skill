"""Runs the command line on the example projects, as a user would."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from decimal import Decimal
from pathlib import Path
from openpyxl import load_workbook
from pypdf import PdfReader, PdfWriter
from helpers import FIX, ROOT, SCRIPTS, home
from engine import DrawError
from draw import Job
import documents, forms, template

EX = ROOT / "examples"
def text(p): return "\n".join(x.extract_text() for x in PdfReader(str(p)).pages)

class Case(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.t); home(self.t / "home")
    def copy(self, name): return shutil.copytree(EX / name, self.t / name, ignore=shutil.ignore_patterns("out", "out_new", "out_previous"))
    def draw(self, cmd, p, n, *more):
        r = subprocess.run([sys.executable, str(SCRIPTS / "draw.py"), cmd, str(p), str(n), *more], capture_output=True, text=True, env=os.environ); return r.returncode, r.stdout + r.stderr
    def sign(self, p, n):
        """Build with no waivers, put a picture on each form that the tool wrote, and use those."""
        import io
        from PIL import Image as Pic
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas
        f = p / f"draws/{n:02d}/draw.json"; good = json.loads(f.read_text())["waivers"]; self.edit(f, lambda d: d.update(waivers=[])); self.draw("build", p, n)
        for w in good:
            r = PdfWriter(clone_from=str(p / f"draws/{n:02d}/out/waivers_to_sign" / f"{w['vendor'].replace(' ', '_')}_{w['for']}_{w['kind']}.pdf"))
            buf = io.BytesIO(); c = canvas.Canvas(buf); c.drawImage(ImageReader(Pic.new("RGB", (60, 20), "navy")), 200, 200); c.save()
            r.pages[0].merge_page(PdfReader(buf).pages[0]); r.write(str(p / f"draws/{n:02d}/files" / w["file"]))
        self.edit(f, lambda d: d.update(waivers=good))
    def edit(self, f, fn):
        d = json.loads(f.read_text()); fn(d); f.write_text(json.dumps(d))

class Packages(Case):
    def test_construction(self):
        p = self.copy("construction-loan"); code, out = self.draw("build", p, 2); self.assertEqual(code, 0, out); o = p / "draws/02/out"
        t = text(o / "draw_02_package.pdf")
        for want in ("185,000.00", "177,650.00", "173,000.00", "547,000.00", "Inspection report", "APP-2"): self.assertIn(want, t)
        self.assertNotIn("DRAFT", t); self.assertEqual(list((o / "waivers_to_sign").glob("*.pdf")), [], "all of them came back signed")
        ws = load_workbook(o / "lender_bank_form.xlsx")["Request"]; self.assertEqual([ws[f"B{r}"].value for r in (2, 3, 4, 5, 6, 8, 9)], ["Maple Example Owner LLC", "EX-1001", 2, 177650, 7350, 12000, 173000]); self.assertEqual(ws["B7"].value, "=B5+B6"); self.assertIsNone(ws["B10"].value)
        self.assertIn("Excel: CHECKED" if shutil.which("soffice") else "Excel: NOT CHECKED", out)
    def test_broken_shows_every_planted_fault_in_the_pdf(self):
        p = self.copy("broken-draw"); code, out = self.draw("build", p, 2); self.assertEqual(code, 1)
        for r in ("invoice-drawn-before", "pay-app-ties", "stated-total", "waiver-amount", "waiver-missing", "document-missing", "file-not-found", "sov-ties-to-contract", "previous-work", "tennessee-escrow-short", "change-order-no-approver", "invoice-old", "file-not-used"): self.assertIn(r, out)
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
        p = self.copy("construction-loan"); self.edit(p / "draws/02/draw.json", lambda d: d.update(previous_paid=["Example Design Studio"], waivers=[])); _, out = self.draw("build", p, 2)
        self.assertIn("NOT WRITTEN", out); self.assertFalse((p / "draws/02/out/waivers_to_sign/Sample_Builders_Inc_previous_unconditional.pdf").exists())
    def test_files_stay_in_the_folder(self):
        p = self.copy("construction-loan"); self.edit(p / "draws/02/draw.json", lambda d: d["costs"][1].update(file="../../../project.json")); self.assertEqual(self.draw("check", p, 2)[0], 2)
    def test_a_bad_line_still_gives_a_draft_package(self):
        p = self.copy("reserve-fannie-mae"); self.edit(p / "draws/02/draw.json", lambda d: d["lines"][0].update(amount="41300.01")); code, out = self.draw("build", p, 2); o = p / "draws/02/out"
        self.assertEqual(code, 1, out); self.assertIn("line-math", (o / "READ_FIRST.txt").read_text()); self.assertIn("50,125.01", text(o / "DRAFT_draw_02_package.pdf")); self.assertNotIn("excel-does-not-match", out)
    def test_a_failed_build_leaves_the_last_package_alone(self):
        p = self.copy("construction-loan"); o = p / "draws/02/out"; o.mkdir(); (o / "mine.txt").write_text("x"); self.edit(p / "draws/02/draw.json", lambda d: d["costs"][0].update(amount="NaN"))
        self.assertEqual(self.draw("build", p, 2)[0], 2); self.assertEqual([x.name for x in o.iterdir()], ["mine.txt"])
    def test_a_wrong_workbook_blocks(self):
        p = self.copy("reserve-fannie-mae"); keep = documents.recalc_check
        def wrong(path, want): raise DrawError("Excel shows 1. The engine says 2.")
        for fake, level, rule in ((wrong, "STOP", "excel-does-not-match"), (lambda *a: "NOT CHECKED: no LibreOffice", "REVIEW", "excel-not-checked")):
            documents.recalc_check = fake
            try: job = Job(p, 2); job.build()
            finally: documents.recalc_check = keep
            self.assertIn((level, rule), {(f["level"], f["rule"]) for f in job.findings}); self.assertEqual((p / "draws/02/out/DRAFT_draw_02_package.pdf").exists(), level == "STOP")
    def test_read_first_names_signers_forms_and_what_was_left_out(self):
        p = self.copy("reserve-hud"); o = p / "draws/01/out"; shutil.copy(p / "draws/01/files/AP-355.pdf", p / "draws/01/files/copy.pdf")
        self.edit(p / "draws/01/draw.json", lambda d: d.update(excluded=[{"file": "copy.pdf", "invoice": "AP-355", "reason": "second copy"}])); code, out = self.draw("build", p, 1); self.assertEqual(code, 0, out)
        t, pk = (o / "READ_FIRST.txt").read_text(), text(o / "draw_01_package.pdf")
        for want in ("Oak Example Housing Corp, borrower", "HUD-9250_to_sign.pdf", "CURRENT, checked", "copy.pdf", "second copy"): self.assertIn(want, t)
        self.assertIn("Left out of this request", pk); self.assertIn("second copy", pk); self.assertIn("Example Mechanical Inc", pk)
        names = [b.title for b in PdfReader(str(o / "draw_01_package.pdf")).outline]
        self.assertEqual(len([n for n in names if n.startswith("Bid, ")]), 3); self.assertNotIn("None", " ".join(names))
    def test_paid_basis_waiver_prints_the_true_amount(self):
        p = self.copy("construction-loan")
        def paid(d):
            d["basis"] = "paid"; d["waivers"] = []
            for c in d["costs"]: c["payment"] = {"ref": "9", "date": "2026-02-27", "file": "title.pdf"}
        self.edit(p / "draws/02/draw.json", paid); self.draw("build", p, 2); w = [text(f) for f in (p / "draws/02/out/waivers_to_sign").glob("*Design*current*.pdf")]
        self.assertTrue(w); self.assertIn("$6,500.00", w[0]); self.assertNotIn("650,000", w[0])
    def test_the_sources_table_adds_up_after_a_short_payment(self):
        # Equity 10,000. Draw 1: 5,000. Draw 2: 20,000 (5,000 equity, 15,000 loan). The lender pays 12,000, the borrower the other 3,000. Draw 3: 4,000, all loan.
        import owner
        P = {"name": "Sample", "borrower": "Sample LLC", "lender": "Example Bank", "retainage_required": {"work": 0, "stored": 0}, "loan": {"amount": "90000", "equity": "10000", "equity_first": True}, "budget": [{"code": "2", "description": "Design", "category": "soft", "original": "100000"}], "vendors": [{"name": "V Inc", "w9": True, "lien_rights": False}]}
        d, h = None, []
        for n, amt in ((1, "5000"), (2, "20000"), (3, "4000")):
            x = {"number": n, "period_from": f"2026-0{n}-01", "period_to": f"2026-0{n}-28", "basis": "invoiced", "costs": [{"vendor": "V Inc", "invoice": f"N{n}", "invoice_date": f"2026-0{n}-10", "code": "2", "amount": amt, "file": "x.pdf"}], "waivers": []}
            if n == 3: x["last_draw_paid"] = {"loan_paid": "12000", "reason": "cut"}
            d = owner.build_draw(P, x, h); h = [*h, owner.freeze(d)]
        documents.draw_pdf(self.t / "d.pdf", P, d, False, [], d.findings); t = " ".join(text(self.t / "d.pdf").split())
        self.assertIn("Borrower equity 10,000.00 10,000.00 0.00 0.00 Loan 90,000.00 12,000.00 4,000.00 74,000.00 Borrower, past its equity 3,000.00 3,000.00 0.00 0.00 Total 103,000.00 25,000.00 4,000.00 74,000.00", t)
    def test_a_file_saved_by_a_windows_editor(self):
        import engine
        f = self.t / "p.json"; f.write_bytes(b"\xef\xbb\xbf{\"a\": 1}"); self.assertEqual(engine.load(f), {"a": 1})
        f.write_bytes('{"a": "Pe\u00f1a"}'.encode("cp1252"))
        with self.assertRaisesRegex(DrawError, "UTF-8"): engine.load(f)
    def test_uncounted_budget_change_is_printed(self):
        p = self.copy("construction-loan"); self.edit(p / "project.json", lambda d: d["budget_changes"].append({"from": "900", "to": "200", "amount": "5000.00", "reason": "more design"}))
        self.assertEqual(self.draw("build", p, 2)[0], 1); t = text(p / "draws/02/out/1_request.pdf"); self.assertIn("Not counted in this budget", t); self.assertIn("more design", t)
    def test_item_schedule_adds_to_the_request(self):
        p = self.copy("reserve-fannie-mae"); self.assertEqual(self.draw("build", p, 2)[0], 0); t = text(p / "draws/02/out/1_request.pdf"); at = t.index("Item schedule")
        self.assertIn("Not on the list", t[at:]); self.assertIn("50,125.00", t[at:]); self.assertIn("CHK-RF-88", t)
    def test_loan_share_is_in_the_workbook(self):
        p = self.copy("construction-loan"); self.assertEqual(self.draw("build", p, 2)[0], 0); ws = load_workbook(p / "draws/02/out/draw_02.xlsx")["Sources"]
        self.assertIn("MIN(", ws["D2"].value); self.assertIn("-D2", ws["D3"].value)
    def test_forms_and_waivers_say_draft_while_the_amounts_are_open(self):
        p = self.copy("reserve-hud"); o = p / "draws/01/out"; self.draw("build", p, 1); self.assertNotIn("DRAFT", text(o / "HUD-9250_to_sign.pdf")); self.assertNotIn("DRAFT", text(o / "draw_01_package.pdf"))
        self.edit(p / "draws/01/draw.json", lambda d: d.update(stated_total="1.00")); self.assertEqual(self.draw("build", p, 1)[0], 1); r = PdfReader(str(o / "HUD-9250_to_sign.pdf"))
        self.assertTrue(all("DO NOT SIGN" in x.extract_text() for x in r.pages)); self.assertEqual(r.get_fields()["DOLLAR AMOUNT"]["/V"], "21,448.00")
        self.assertTrue(all("DRAFT" in x.extract_text() for x in PdfReader(str(o / "DRAFT_draw_01_package.pdf")).pages[:6]))
    def test_waivers_are_clean_while_only_papers_are_missing(self):
        p = self.copy("construction-loan"); w = p / "draws/02/out/waivers_to_sign/Sample_Builders_Inc_current_conditional.pdf"; self.edit(p / "draws/02/draw.json", lambda d: d.update(waivers=[]))
        self.assertEqual(self.draw("build", p, 2)[0], 1); self.assertNotIn("DRAFT", text(w))
        self.edit(p / "draws/02/draw.json", lambda d: d.update(stated_total="1.00")); self.draw("build", p, 2); self.assertIn("DO NOT SIGN", text(w)); self.assertIn("Do not get it signed", (p / "draws/02/out/READ_FIRST.txt").read_text())
    def test_a_waiver_on_an_unchecked_state_form_is_not_written(self):
        p = self.copy("repair-escrow-freddie-mac"); self.edit(p / "draws/01/draw.json", lambda d: d.update(waivers=[])); home(self.t / "h2", WAIVER_GA={"result": "CANNOT TELL"}); _, out = self.draw("build", p, 1)
        self.assertIn("NOT WRITTEN", out); self.assertEqual(list((p / "draws/01/out/waivers_to_sign").iterdir()), [])
    def test_our_own_unsigned_waiver_is_never_a_signed_one(self):
        p = self.copy("construction-loan"); w = p / "draws/02/out/waivers_to_sign/Example_Design_Studio_current_conditional.pdf"; to = p / "draws/02/files/signed_current_Example.pdf"
        f = p / "draws/02/draw.json"; good = f.read_text(); self.edit(f, lambda d: d.update(waivers=[])); self.draw("build", p, 2); keep = shutil.copy(w, self.t / "w.pdf"); f.write_text(good)
        for _ in range(3): shutil.rmtree(p / "draws/02/out"); shutil.copy(keep, to); self.assertIn("waiver-is-blank-form", self.draw("build", p, 2)[1])
        r = PdfWriter(clone_from=str(keep)); r.write(str(to)); self.assertIn("waiver-is-blank-form", self.draw("check", p, 2)[1])
    def test_a_waiver_that_was_really_signed_is_accepted(self):
        import io
        from PIL import Image as Pic
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas
        p = self.copy("construction-loan"); w = p / "draws/02/out/waivers_to_sign/Example_Design_Studio_current_conditional.pdf"; to = p / "draws/02/files/signed_current_Example.pdf"; f = p / "draws/02/draw.json"; good = f.read_text(); self.edit(f, lambda d: d.update(waivers=[])); self.draw("build", p, 2); f.write_text(good)
        for kind in ("picture", "typed"):
            buf = io.BytesIO(); c = canvas.Canvas(buf); r = PdfWriter(clone_from=str(w))
            c.drawImage(ImageReader(Pic.new("RGB", (60, 20), "navy")), 200, 200) if kind == "picture" else c.drawString(200, 200, "/s/ Jane Sample"); c.save()
            r.pages[0].merge_page(PdfReader(buf).pages[0]); r.write(str(to)); code, out = self.draw("check", p, 2)
            with self.subTest(kind): self.assertEqual(code, 0, out); self.assertNotIn("waiver-is-blank-form", out); (self.assertNotIn if kind == "picture" else self.assertIn)("waiver-looks-unsigned", out)
    def test_the_waiver_after_a_final_payment_is_a_final_one(self):
        p = self.copy("construction-loan"); self.edit(p / "project.json", lambda d: d["vendors"][1].update(final=True)); self.sign(p, 2); self.draw("build", p, 2); code, out = self.draw("close", p, 2); self.assertEqual(code, 0, out); two, three = p / "draws/02", p / "draws/03"; three.mkdir()
        d = json.loads((two / "draw.json").read_text()); d.update(number=3, period_from="2026-03-01", period_to="2026-03-31", waivers=[], documents=[], costs=[dict(d["costs"][2], invoice="T-60", invoice_date="2026-03-10", amount="100.00")], previous_paid=["Example Design Studio", "Sample Builders Inc"])
        (three / "draw.json").write_text(json.dumps({k: v for k, v in d.items() if k != "stated_total"})); self.assertIn("Example Design Studio, unconditional, previous draw", self.draw("build", p, 3)[1])
        o = three / "out/waivers_to_sign"; self.assertIn("final payment", text(o / "Example_Design_Studio_previous_unconditional.pdf")); self.assertNotIn("final payment", text(o / "Sample_Builders_Inc_previous_unconditional.pdf"))
    def test_long_words_are_not_cut_off_on_the_hud_form(self):
        p = self.copy("reserve-hud"); long = "Commercial grade stacked washer and dryer set with ventless condenser and extended labor warranty for the third floor laundry"
        self.edit(p / "draws/01/draw.json", lambda d: d["lines"][0].update(description=long, energy_efficient=False, energy_reason="No efficient model fits the closet. " * 20)); self.assertEqual(self.draw("build", p, 1)[0], 0)
        o = p / "draws/01/out"; f = PdfReader(str(o / "HUD-9250_to_sign.pdf")).get_fields(); self.assertIn("see line 1", f["Purpose"]["/V"]); self.assertLess(len(f["Purpose"]["/V"]), 90); self.assertLess(len(f["Textfield-1"]["/V"]), 300)
        t = text(o / "1_request.pdf"); self.assertIn("extended labor warranty", t); self.assertIn("No efficient model fits", t)
    def test_tax_is_shown_and_the_line_adds(self):
        p = self.copy("reserve-fannie-mae"); self.edit(p / "draws/02/draw.json", lambda d: d["lines"][0].update(labor="8800.00", tax="1000.00")); self.assertEqual(self.draw("build", p, 2)[0], 0)
        t = text(p / "draws/02/out/1_request.pdf"); self.assertIn("Tax", t); self.assertIn("1,000.00", t)
    def test_places_to_sign_are_refused(self):
        from openpyxl import Workbook
        wb = Workbook(); ws = wb.active; ws.title = "R"; ws["A1"], ws["A2"], ws["A3"], ws["D5"], ws["A9"] = "Borrower signature", "Date signed", "Amount", "Signed by", "Designated account"; wb.save(self.t / "f.xlsx")
        for ref in ("R!B1", "R!C1", "R!B2", "R!D6", "R!D4"):
            with self.subTest(ref), self.assertRaisesRegex(DrawError, "place to sign"): template.fill(self.t / "f.xlsx", {"cells": {ref: "Jane Sample"}}, self.t / "o.xlsx")
        self.assertEqual(template.fill(self.t / "f.xlsx", {"cells": {"R!B3": 5, "R!B9": "x"}}, self.t / "o.xlsx"), 2)
    def test_a_bank_signature_block_is_refused_and_costs_are_not(self):
        from openpyxl import Workbook
        wb = Workbook(); ws = wb.active; ws.title = "R"; stop = ["Authorized signatory:", "By:", "Its:", "Approved by", "Lender approval", "Sworn to before me this", "Inspector's initials", "Notary Public", "Certified by:", "Executed by:", "Reviewed by", "Accepted by"]
        more = ["Borrower Certification:", "Certification", "Attest:", "Acknowledged:", "Agreed and accepted:", "Affiant", "I hereby certify", "X____"]
        for n, x in enumerate(more): ws.cell(50 + n * 2, 1, x)
        ws["A70"] = "Certification number"
        go = ["Notary fees", "Initial draw amount", "Monument sign", "Approval number", "Title insurance", "Name of project", "Date", "By owner"]
        for n, x in enumerate(go + stop, 1): ws.cell(n * 2, 1, x)
        ws["A41"], ws["A42"], ws["A43"], ws["A44"] = "Borrower Signature", "Printed name", "Title", "Date"; wb.save(self.t / "f.xlsx")
        for n in [*range(18, 42, 2), 41, 42, 43, 44, *range(50, 66, 2)]:
            with self.subTest(ws.cell(n, 1).value), self.assertRaisesRegex(DrawError, "place to sign"): template.fill(self.t / "f.xlsx", {"cells": {f"R!B{n}": "x"}}, self.t / "o.xlsx")
        self.assertEqual(template.fill(self.t / "f.xlsx", {"cells": {f"R!B{n}": "x" for n in [*range(2, 18, 2), 70]}}, self.t / "o.xlsx"), 9)
    def test_a_contractor_checklist_names_its_waivers(self):
        p = self.copy("contractor-pay-app"); self.draw("build", p, 2); t = text(p / "draws/02/out/2_pay_application.pdf")
        self.assertIn("Signed", t); self.assertNotIn("To sign", t)
        self.edit(p / "draws/02/draw.json", lambda d: (d.pop("previous_paid", None), d.pop("waivers"))); self.draw("build", p, 2); t = text(p / "draws/02/out/2_pay_application.pdf")
        self.assertIn("Conditional waiver", t); self.assertIn("To sign", t); self.assertIn("Not written", t); self.assertNotIn("lists no other papers", t)
    def test_a_crash_is_not_open_items(self):
        import draw as tool; keep, tool.Job = tool.Job, lambda *a: 1 / 0
        try: self.assertEqual(tool.main(["check", "x", "1"]), 2)
        finally: tool.Job = keep
    def test_contractor_only(self):
        p = self.copy("contractor-pay-app"); code, out = self.draw("build", p, 2); self.assertEqual(code, 0, out)
        self.assertIn("the owner requires its own form", out)
        self.assertIn("application 2: 177,650.00", out); self.assertNotIn("lender", out.lower()); self.assertTrue((p / "draws/02/out/2_pay_application.pdf").exists())

    def test_only_what_was_built_can_be_closed(self):
        p = self.copy("construction-loan"); code, out = self.draw("close", p, 2); self.assertEqual(code, 2); self.assertIn("No package was built", out)
        self.draw("build", p, 2); self.edit(p / "draws/02/draw.json", lambda d: d.update(note="changed")); code, out = self.draw("close", p, 2); self.assertEqual(code, 2); self.assertIn("changed after the last build", out)
        self.draw("build", p, 2); self.edit(p / "project.json", lambda d: d.update(note="changed")); self.assertEqual(self.draw("close", p, 2)[0], 2); self.assertFalse((p / "draws/02/closed.json").exists())
        self.draw("build", p, 2); code, out = self.draw("close", p, 2); self.assertEqual(code, 0, out); self.assertIn("173,000.00", out)
    def test_the_attorney_note_is_with_the_waivers_and_not_on_them(self):
        from waivers import DISCLAIMER
        self.assertTrue(DISCLAIMER.startswith("WARNING"))
        for phrase in ("lender requires", "state law", "payment has cleared", "No attorney"):
            self.assertIn(phrase, DISCLAIMER)
        flat = lambda s: " ".join(s.split())
        for f in ("README.md", "skills/construction-draw/SKILL.md", "skills/construction-draw/references/lien-waivers.md"): self.assertIn(DISCLAIMER, flat((ROOT / f).read_text()), f)
        self.assertLess((ROOT / "README.md").read_text().index(DISCLAIMER), 1500, "it must stand near the top")
        p = self.copy("construction-loan"); o = p / "draws/02/out"; self.draw("build", p, 2); self.assertIn(DISCLAIMER, (o / "READ_FIRST.txt").read_text(), "the waivers came back signed")
        self.draw("close", p, 2); _, out = self.draw("paid", p, 2, "Sample Builders Inc"); a = p / "draws/02/after_payment"; self.assertIn(DISCLAIMER, out); self.assertIn(DISCLAIMER, (a / "READ_BEFORE_SIGNING.txt").read_text())
        q = self.copy("reserve-fannie-mae"); o = q / "draws/02/out"; self.edit(q / "draws/02/draw.json", lambda d: d.update(waivers=[])); self.draw("build", q, 2)
        self.assertIn(DISCLAIMER, (o / "READ_FIRST.txt").read_text()); self.assertEqual((o / "waivers_to_sign/READ_BEFORE_SIGNING.txt").read_text().strip(), DISCLAIMER)
        made = [*a.glob("*.pdf"), *(o / "waivers_to_sign").glob("*.pdf")]; self.assertEqual(len(made), 2)
        self.assertTrue((o / "READ_FIRST.txt").read_text().startswith(DISCLAIMER))
        self.assertTrue(out.startswith(DISCLAIMER))
        for w in made:
            self.assertNotIn("your own attorney", flat(text(w)))
            self.assertNotIn(DISCLAIMER, flat(text(w)))
    def test_close_says_what_is_open(self):
        p = self.copy("construction-loan"); self.edit(p / "draws/02/draw.json", lambda d: d.update(stated_total="1.00")); self.draw("build", p, 2); code, out = self.draw("close", p, 2); self.assertEqual(code, 2); self.assertIn("stated-total", out)
    def test_paid_writes_the_last_waiver(self):
        p = self.copy("construction-loan"); self.assertIn("not closed", self.draw("paid", p, 2, "Example Design Studio")[1]); self.edit(p / "project.json", lambda d: d["vendors"][1].update(final=True))
        self.sign(p, 2); self.draw("build", p, 2); self.draw("close", p, 2); w = p / "draws/02/after_payment"
        code, out = self.draw("paid", p, 2, "Sample Builders Inc"); self.assertEqual(code, 0, out); t = text(w / "Sample_Builders_Inc_unconditional.pdf"); self.assertIn("177,650.00", t); self.assertNotIn("final payment", t)
        code, out = self.draw("paid", p, 2, "Example Design Studio"); self.assertEqual(code, 0, out); self.assertIn("final payment", text(next(w.glob("Example*final.pdf"))))
        for a, says in ((("Nobody",), "was not paid"), (("Sample Builders Inc", "177650.01"), "not more than"), (("Sample Builders Inc", "0"), "more than zero")):
            code, out = self.draw("paid", p, 2, *a); self.assertEqual(code, 2); self.assertIn(says, out)
        code, out = self.draw("paid", p, 2, "Example Design Studio", "1.00"); self.assertEqual(code, 0, out); self.assertIn("6,499.00 of it is still owed", out); t = text(w / "Example_Design_Studio_unconditional.pdf"); self.assertIn("1.00", t); self.assertNotIn("final payment", t)
        self.edit(p / "project.json", lambda d: None); r = PdfReader(str(w / "Sample_Builders_Inc_unconditional.pdf")); self.assertIn("/UnsignedForm", r.metadata)
    def test_paid_is_blocked_by_an_unchecked_form(self):
        p = self.copy("repair-escrow-freddie-mac"); self.draw("build", p, 1); code, out = self.draw("close", p, 1); self.assertEqual(code, 0, out); v = json.loads((p / "draws/01/closed.json").read_text())["costs"][0]["vendor"]
        home(self.t / "h2", WAIVER_GA={"result": "CHANGED"}); code, out = self.draw("paid", p, 1, v); self.assertEqual(code, 2, out); self.assertIn("CHANGED", out); self.assertEqual(list((p / "draws/01").glob("after_payment/*")), [])
    def test_the_job_was_already_going(self):
        from test_rules import begin
        class F: pass
        p = self.copy("contractor-pay-app"); shutil.rmtree(p / "draws/01"); code, out = self.draw("check", p, 2); self.assertEqual(code, 2); self.assertIn("starting_point", out)
        p = self.copy("construction-loan"); f = F(); f.dir = p; f.p = json.loads((p / "project.json").read_text()); begin()(f); (p / "project.json").write_text(json.dumps(f.p))
        code, out = self.draw("build", p, 2); self.assertEqual(code, 0, out); self.assertIn("draw 2: 185,000.00", out); self.assertIn("starting-point", out); self.assertIn("173,000.00", text(p / "draws/02/out/1_request.pdf"))
    def test_words_for_a_contractor(self):
        p = self.copy("contractor-pay-app"); self.edit(p / "draws/02/pay_app.json", lambda d: d.update(previous_certificates="1.00")); _, out = self.draw("check", p, 2); self.assertNotRegex(out, r"(?i)\bdraw\b|lender|loan")
    def test_a_draw_number_that_is_not_a_number(self):
        for bad in ("two", "0", "-1", "1.5"):
            code, out = self.draw("check", self.t / "x", bad); self.assertEqual(code, 2); self.assertIn("is not a draw number", out)
    def test_a_clean_package_shows_only_the_reasons_given(self):
        p = self.copy("construction-loan"); self.draw("build", p, 2); t = text(p / "draws/02/out/draw_02_package.pdf"); self.assertNotIn("Have it ready", t); self.assertIn("Have it ready", (p / "draws/02/out/READ_FIRST.txt").read_text())
        p = self.copy("reserve-fannie-mae"); self.draw("build", p, 2); self.assertIn("serves 40 units", text(p / "draws/02/out/draw_02_package.pdf"))
    def test_very_long_text_is_a_plain_message(self):
        p = self.copy("construction-loan"); self.edit(p / "draws/02/draw.json", lambda d: d["costs"][1].update(description="long words here " * 60)); code, out = self.draw("build", p, 2); self.assertNotIn("Traceback", out); self.assertNotIn("LayoutError", out); self.assertEqual(code, 0, out)
    def test_a_form_that_cannot_be_worked_out_is_said(self):
        p = self.copy("construction-loan"); keep = documents.recalculated
        def no(*a): raise OSError("x")
        documents.recalculated = no
        try: job = Job(p, 2); job.build()
        finally: documents.recalculated = keep
        self.assertLessEqual({("REVIEW", "lender-form-not-checked"), ("REVIEW", "excel-not-checked")}, {(f["level"], f["rule"]) for f in job.findings})

class Forms(Case):
    def book(self, rows, **k):
        from openpyxl import Workbook
        wb = Workbook(); ws = wb.active; ws.title = "R"
        for ref, v in rows.items(): ws[ref] = v
        wb.save(self.t / "bank.xlsx"); return self.t / "bank.xlsx"
    def test_the_same_map_gives_new_figures_each_draw(self):
        p = self.copy("construction-loan"); v2 = Job(p, 2).values(); m = json.loads((p / "bank_form_map.json").read_text()); keep = json.dumps(m)
        for v, want in ((v2, 177650), ({**v2, "budget_hard.this_draw": 5}, 5)):
            filled, typed = template.resolve(m, v); template.fill(p / "bank_form.xlsx", filled, self.t / "o.xlsx", locked=True); self.assertEqual(typed, []); self.assertEqual(load_workbook(self.t / "o.xlsx")["Request"]["B5"].value, want)
        self.assertEqual(json.dumps(m), keep)
    def test_a_new_edition_of_the_bank_form_is_refused(self):
        f = self.book({"A1": "Amount"}); m = {"cells": {"R!B1": 5}}
        with self.assertRaisesRegex(DrawError, "form_sha256"): template.fill(f, m, self.t / "o.xlsx", locked=True)
        m["form_sha256"] = template.fingerprint(f); self.assertEqual(template.fill(f, m, self.t / "o.xlsx", locked=True), 1); self.book({"A1": "Amount due"})
        with self.assertRaises(DrawError): template.fill(f, m, self.t / "o2.xlsx", locked=True)
        self.assertFalse((self.t / "o2.xlsx").exists())
    def test_bad_places_are_refused(self):
        f = self.book({"A1": "Amount", "A2": "Fee", "A3": "Total", "B3": "=SUM(B1:B2)"})
        for bad in ({"R!B3": 1}, {"Nope!A1": 1}, {}, {"R!A1": 5}, {"R!B4": 5}):
            with self.subTest(bad), self.assertRaises(DrawError): template.fill(f, {"cells": bad}, self.t / "o.xlsx")
        self.assertFalse((self.t / "o.xlsx").exists(), "a refused form leaves no file")
    def test_text_amounts_become_numbers(self):
        f = self.book({"A1": "Amount", "A2": "Fee", "B3": "=B1+B2"}); template.fill(f, {"cells": {"R!B1": "12,000.50", "R!B2": "3.00"}}, self.t / "o.xlsx"); self.assertEqual(load_workbook(self.t / "o.xlsx")["R"]["B1"].value, 12000.5)
    def test_more_rows_than_the_map_is_refused(self):
        with self.assertRaisesRegex(DrawError, "(?i)row|line"): template.resolve({"cells": {"R!B1": "{cost.1.amount}"}}, {"cost.count": 2, "cost.1.amount": Decimal("1"), "cost.2.amount": Decimal("2")})
        with self.assertRaises(DrawError): template.resolve({"cells": {"R!B1": "{no.name}"}}, {"total": Decimal("1")})
    def test_files_that_cannot_be_opened(self):
        w = PdfWriter(); w.add_blank_page(72, 72); w.encrypt("x"); w.write(str(self.t / "locked.pdf")); (self.t / "bad.xlsx").write_bytes(b"x"); (self.t / "old.xls").write_bytes(b"x")
        for n, m in (("locked.pdf", {"fields": {"a": "b"}}), ("bad.xlsx", {"cells": {"R!B1": 1}}), ("old.xls", {"cells": {"R!B1": 1}})):
            with self.subTest(n), self.assertRaises(DrawError): template.fill(self.t / n, m, self.t / "o.pdf")
    def test_check_boxes_and_room_on_a_pdf(self):
        blank = FIX / "hud_9250_blank.pdf"; o = self.t / "o.pdf"; template.fill(blank, {"fields": {"Reserve for Replacements": True, "PROJECT NAME": "Oak"}}, o); self.assertEqual(PdfReader(str(o)).get_fields()["Reserve for Replacements"]["/V"], "/On"); o.unlink()
        with self.assertRaises(DrawError): template.fill(blank, {"fields": {"PROJECT NAME": "A very long project name that has no room " * 6}}, o)
        self.assertFalse(o.exists())
    def test_inspect_writes_a_map_to_start_from(self):
        f = self.book({"A1": "Amount", "A2": "Borrower signature"}); run = lambda: subprocess.run([sys.executable, str(SCRIPTS / "template.py"), "inspect", str(f), str(self.t / "m.json")], capture_output=True, text=True)
        self.assertIn("B1", run().stdout); self.assertIn("exists", run().stderr); m = json.loads((self.t / "m.json").read_text()); self.assertEqual(m["form_sha256"], template.fingerprint(f))
    def test_the_totals_can_be_read_without_excel(self):
        if not shutil.which("soffice"): self.skipTest("LibreOffice is not installed")
        p = self.copy("construction-loan"); self.draw("build", p, 2); o = p / "draws/02/out"
        self.assertEqual(load_workbook(o / "lender_bank_form.xlsx", data_only=True)["Request"]["B7"].value, 185000)
        self.assertFalse([c.coordinate for ws in load_workbook(o / "draw_02.xlsx", data_only=True) for r in ws for c in r if c.value is None and load_workbook(o / "draw_02.xlsx")[ws.title][c.coordinate].value is not None][:3])
    def test_boxes_that_a_person_fills_are_refused(self):
        from reportlab.pdfgen import canvas
        f = self.t / "bank.pdf"; c = canvas.Canvas(str(f)); a = c.acroForm
        for name, x, y in (("Request date", 50, 700), ("Project Name", 50, 660), ("Amount", 50, 620), ("Architect sig", 200, 300), ("Architect date", 50, 300), ("sig_borrower", 50, 200), ("SigDate", 300, 200), ("authorized_signer", 50, 150), ("Sign.Printed", 300, 150), ("Name", 300, 100), ("Design", 50, 500), ("Assigned to", 50, 460)):
            a.textfield(name=name, tooltip=name, x=x, y=y, width=120, height=18)
        c.drawString(50, 104, "Signature"); c.save()
        for k in ("Request date", "Project Name", "Amount", "Design", "Assigned to"):
            with self.subTest(k): self.assertEqual(template.fill(f, {"fields": {k: "5"}}, self.t / "o.pdf"), 1)
        for k in ("Architect sig", "Architect date", "sig_borrower", "SigDate", "authorized_signer", "Sign.Printed", "Name"):
            with self.subTest(k):
                with self.assertRaisesRegex(DrawError, "a person must sign"): template.fill(f, {"fields": {k: "Jane"}}, self.t / "o.pdf")
        self.assertIn("Architect date\tSIGN BY HAND", "\n".join(template.inspect(f)))
        for words, hand in (("Elevator certification", False), ("Witness testing", False), ("Sworn statement fee", False), ("Requested by", True), ("Received by:", True), ("Borrower's certification", True), ("Certification", True)):
            with self.subTest(words): self.assertEqual(bool(template.SIGN.search(words)), hand)
    def test_labels_on_the_page_show_where_a_person_signs(self):
        from reportlab.pdfgen import canvas
        f = self.t / "bank.pdf"; c = canvas.Canvas(str(f)); a = c.acroForm
        for name, words, y in (("a1", "Request date:", 700), ("a2", "Project name:", 660), ("a3", "Amount:", 620), ("a4", "Design:", 580), ("a5", "Date:", 540), ("s1", "Signature:", 300), ("n1", "Printed Name:", 264), ("t1", "Title:", 228), ("d1", "Date:", 192)):
            c.drawString(50, y + 4, words); a.textfield(name=name, x=160, y=y, width=150, height=18)
        c.save(); self.assertEqual(template.boxes_to_sign(f, template.open_pdf(f)), {"s1", "n1", "t1", "d1"})
    def test_signer_boxes_on_hud_forms_are_refused(self):
        import official
        for form, box in (("HUD-92448", "x"), ("HUD-92448", "Text13"), ("HUD-2328", "Date2"), ("HUD-2328", "FHA Chief Underwriter"), ("HUD-92403", "162"), ("HUD-9746-A", "the completed work")):
            forms.blank(form).parent.mkdir(parents=True, exist_ok=True); forms.blank(form).write_bytes(b"blank"); import hashlib
            st = forms.read_status(); st[form] = {"result": "CURRENT", "why": "", "checked": "2026-01-01", "source_sha": hashlib.sha256(b"blank").hexdigest()}; forms.write_status(st)
            with self.subTest(box):
                with self.assertRaisesRegex(DrawError, "a person must sign"): official.write(form, {box: "Jane"}, self.t / "o.pdf")
    def test_a_draft_lender_workbook_says_do_not_send(self):
        p = self.copy("broken-draw"); _, out = self.draw("build", p, 2); self.assertIn("This draft must not be sent", out); self.assertNotIn("Send this file", out)
        wb = load_workbook(next((p / "draws/02/out").glob("DRAFT_lender*.xlsx"))); self.assertTrue(all("DO NOT" in w.oddHeader.center.text for w in wb.worksheets))
    def test_a_renamed_vendor_gets_its_waiver_after_payment(self):
        p = self.copy("construction-loan"); self.sign(p, 2); self.draw("build", p, 2); self.assertEqual(self.draw("close", p, 2)[0], 0)
        def rename(d):
            v = next(x for x in d["vendors"] if x["name"] == "Example Design Studio"); v.update(name="Example Design Group", formerly=["Example Design Studio"])
        self.edit(p / "project.json", rename)
        for n in ("Example Design Group", "Example Design Studio"):
            code, out = self.draw("paid", p, 2, n); self.assertEqual(code, 0, out); self.assertIn("6,500.00", out)
    def test_a_draw_that_only_asks_again(self):
        p = self.copy("construction-loan"); v = "Example Design Studio"; self.sign(p, 2); self.draw("build", p, 2); self.draw("close", p, 2)
        loan = json.loads((p / "draws/02/closed.json").read_text())["loan"]; d3 = p / "draws/03"; (d3 / "files").mkdir(parents=True)
        (d3 / "draw.json").write_text(json.dumps({"number": 3, "period_from": "2026-03-01", "period_to": "2026-03-31", "basis": "invoiced", "costs": [], "waivers": [], "previous_paid": [v], "last_draw_paid": {"loan_paid": f"{(loan - 100000) / 100:.2f}", "reason": "cut", "ask_again": True, "vendor": v}}))
        code, out = self.draw("build", p, 3); self.assertNotIn("nothing-requested", out); self.assertIn("draw 3: 1,000.00", out); self.assertIn("Written to", out)
    def test_a_comma_in_the_wrong_place_is_refused(self):
        from engine import cents
        for good, want in (("1,234.50", 123450), ("$18,000.00", 1800000), ("(1,000.00)", -100000)): self.assertEqual(cents(good), want)
        for bad in ("18.000,00", "1,50", "12,34.00"):
            with self.assertRaisesRegex(DrawError, "comma"): cents(bad)
    def test_who_signs_each_official_form(self):
        j = Job(self.copy("construction-loan"), 2); j.filled = {"HUD-92448": b"", "HUD-92403": b"", "HUD-9250": b""}; out = "\n".join(j.signers())
        for want in ("Sample Builders Inc, contractor, then the architect and the HUD inspector: HUD-92448", "borrower, then the lender and HUD: HUD-92403"): self.assertIn(want, out)
    def test_a_final_payment_that_came_short_gets_no_final_waiver(self):
        p = self.copy("construction-loan"); v = "Example Design Studio"; self.edit(p / "project.json", lambda d: d["vendors"][[x["name"] for x in d["vendors"]].index(v)].update(final=True))
        self.sign(p, 2); self.draw("build", p, 2); code, out = self.draw("close", p, 2); self.assertEqual(code, 0, out)
        loan = json.loads((p / "draws/02/closed.json").read_text())["loan"]; d3 = p / "draws/03"; (d3 / "files").mkdir(parents=True)
        (d3 / "draw.json").write_text(json.dumps({"number": 3, "period_from": "2026-03-01", "period_to": "2026-03-31", "basis": "invoiced", "costs": [], "waivers": [], "previous_paid": [v], "last_draw_paid": {"loan_paid": f"{(loan - 100000) / 100:.2f}", "reason": "cut", "ask_again": True, "vendor": v}}))
        j = Job(p, 3); need = {r["for"]: r for r in j.main.waivers_required if r["vendor"] == v}
        self.assertEqual({k: (j.scope(r), r["cents"], r["kind"]) for k, r in need.items()}, {"previous": ("progress", 550000, "unconditional"), "current": ("final", 100000, "conditional")})
        code, out = self.draw("paid", p, 2, v); self.assertEqual(code, 2, out); self.assertIn("less than 6,500.00", out)
    def test_the_waiver_names_the_application_that_it_is_for(self):
        import waivers
        p = self.copy("construction-loan"); self.edit(p / "draws/02/draw.json", lambda d: d.update(waivers=[])); real, seen = waivers.fill, {}
        def spy(project, v, need): seen[need["for"]] = need["app_no"]; return real(project, v, need)
        j = Job(p, 2)
        from pathlib import Path as P
        out = self.t / "w"; out.mkdir(); j.waivers(documents, spy, out); self.assertEqual(seen, {"current": "2", "previous": "1"})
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
