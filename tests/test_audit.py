"""Faults that an outside audit found on 2026-12-27. Each one passed before, or was not caught."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from helpers import ROOT, SCRIPTS, FIX, home
import documents, forms, template
from draw import Job
from engine import DrawError, build_pay_app, cents, load
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject
from reportlab.pdfgen import canvas
from state_rules import check_retainage
from test_rules import CL, FN, HD, Files, begin, paid, pdf, up

APP = {"number": 1, "period_to": "2026-01-31", "original_contract": "600000", "previous_certificates": "0", "retainage": {"work": 5, "stored": 5},
       "lines": [{"id": "1", "description": "x", "scheduled": "600000", "previous": "0", "this_period": "100000", "stored": "0"}]}


class Audit(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.t); home(self.t / "home")

    def project(self, example, n, *faults):
        p = shutil.copytree(ROOT / "examples" / example, self.t / f"p{len(list(self.t.iterdir()))}", ignore=shutil.ignore_patterns("out", "out_new", "out_previous"))
        f = Files(p, n)
        for x in faults: x(f)
        f.save(); return p

    def rules(self, example, n, *faults): return {(x["rule"], x["level"]) for x in Job(self.project(example, n, *faults), n).findings}

    # The status of a package
    def test_a_lender_form_that_fails_late_makes_the_package_a_draft(self):
        p = self.project(CL, 2); job = Job(p, 2); self.assertTrue(job.ok)
        with mock.patch.object(documents, "recalculated", lambda path: Workbook()), mock.patch.object(documents, "no_errors", mock.Mock(side_effect=DrawError("Excel error #DIV/0! at Request!B9"))), mock.patch.object(documents, "write_workbook", lambda path, *a: Workbook().save(path) or "CHECKED"):
            job.build()
        names = {x.name for x in (p / "draws/02/out").iterdir()}
        self.assertIn("DRAFT_draw_02_package.pdf", names); self.assertIn("DRAFT_lender_bank_form.xlsx", names); self.assertNotIn("draw_02_package.pdf", names)
        self.assertIn("DRAFT", PdfReader(str(p / "draws/02/out/DRAFT_draw_02_package.pdf")).pages[0].extract_text())
        with self.assertRaisesRegex(DrawError, "DRAFT"): Job(p, 2).was_built()  # the inputs are the same, but that package was not clean

    def test_two_lender_forms_with_one_name(self):
        def two(f):
            (f.dir / "b").mkdir(); shutil.copy(f.dir / "bank_form.xlsx", f.dir / "b/bank_form.xlsx"); f.p["lender_forms"].append({**f.p["lender_forms"][0], "form": "b/bank_form.xlsx"})
        self.assertIn(("lender-form-not-filled", "STOP"), self.rules(CL, 2, two))

    # Money
    def test_a_deduction_cannot_be_billed_as_work(self):
        a = json.loads(json.dumps(APP)); a["lines"].append({"id": "2", "description": "deduct", "scheduled": "-10000", "previous": "0", "this_period": "5000", "stored": "0", "change_order": True})
        a["change_orders"] = [{"number": 1, "description": "deduct", "amount": "-10000", "status": "approved", "approved_by": "O", "date": "2026-01-02"}]
        self.assertIn(("STOP", "line-overbilled"), {(f["level"], f["rule"]) for f in build_pay_app(a).findings})

    def test_earlier_certificates_below_zero(self):
        a = {**json.loads(json.dumps(APP)), "number": 3, "previous_certificates": "-20000"}
        self.assertIn(("STOP", "previous-certificates"), {(f["level"], f["rule"]) for f in build_pay_app(a, None, 3).findings})

    def test_amounts_and_keys_that_can_be_read_two_ways(self):
        for x in ("1$2", "12$", "$$5"):
            with self.subTest(x), self.assertRaises(DrawError): cents(x)
        self.assertEqual([cents(x) for x in ("$12", "-$12", "($1,200.50)", "$ 5")], [1200, -1200, -120050, 500])
        f = self.t / "two.json"; f.write_text('{"amount": "1", "amount": "2"}')
        with self.assertRaisesRegex(DrawError, "twice"): load(f)

    def test_retainage_exceptions(self):
        p = {"property": {"state": "TN"}, "retainage_required": {"work": 10, "stored": 10}, "retainage_exception": "federal job", "contractor": {"retainage_escrow": {"bank": "B", "deposited": "999999"}}}
        a = json.loads(json.dumps(APP)); a["retainage"] = {"work": 10, "stored": 10}
        hit = [f for f in check_retainage(p, build_pay_app(a))[0] if f["rule"] == "retainage-over-cap"]
        self.assertEqual([f["level"] for f in hit], ["REVIEW"]); self.assertIn("federal job", hit[0]["text"])
        a["retainage"] = {"work": 0, "stored": 0}; p = {"property": {"state": "TN"}, "retainage_required": {"work": 0, "stored": 0}}
        self.assertNotIn("tennessee-escrow", {f["rule"] for f in check_retainage(p, build_pay_app(a))[0]}, "nothing is withheld, so there is nothing to put in escrow")
        a["retainage_change"] = {"approved_by": "L", "date": str(date.today() + timedelta(days=9)), "reason": "x"}; p["retainage_required"] = {"work": 5, "stored": 5}
        self.assertIn(("STOP", "retainage-too-low"), {(f["level"], f["rule"]) for f in check_retainage(p, build_pay_app(a))[0]})

    # One paper cannot prove more than it says
    def shared_check(self, *lines):
        def go(f):
            paid(file="check.pdf", ref="1042")(f); one = dict(f.c[2], amount="500.00")
            f.c[:] = [f.c[0], f.c[1], one, dict(one, invoice="T-56", invoice_date="2026-02-24")]
            for x in f.c[:2]: x["payment"] = dict(x["payment"], ref="7", file="APP-2.pdf")
            pdf("check.pdf", *lines)(f); pdf("T-55.pdf", "Placeholder Title Co invoices T-55 and T-56", "each 500.00 for title work, 1,000.00 in all")(f)
        return self.rules(CL, 2, go)
    def test_one_check_for_two_costs(self):
        self.assertIn(("payment-short", "STOP"), self.shared_check("Sample Bank cleared check number 1042", "Paid to Placeholder Title Co on 2026-02-27", "Amount 500.00"))
        self.assertNotIn(("payment-short", "STOP"), self.shared_check("Sample Bank cleared check number 1042", "Paid to Placeholder Title Co on 2026-02-27", "Amount 1,000.00"))

    def test_one_waiver_listed_twice(self):
        def twice(f):
            w = next(w for w in f.d["waivers"] if w["amount"] in ("6500.00", 6500, "6,500.00") and w["for"] == "current"); w["amount"] = "3250.00"; f.d["waivers"].append(dict(w))
        self.assertIn(("waiver-listed-twice", "STOP"), self.rules(CL, 2, twice))

    def test_three_copies_of_one_bid(self):
        self.assertNotIn(("hud-three-bids", "STOP"), self.rules(HD, 1))
        self.assertIn(("hud-three-bids", "STOP"), self.rules(HD, 1, lambda f: [shutil.copy(f.files / "bid_1.pdf", f.files / f"bid_{i}.pdf") for i in (2, 3)]))

    def test_a_second_spelling_of_a_file_name_is_still_read(self):
        def alias(f):
            f.c[1].update(file="./D-102.pdf", amount="4000.00"); f.c.append(dict(f.c[1], file="D-102.pdf", invoice="D-103", amount="7000.00"))
        self.assertIn(("more-than-the-paper", "STOP"), self.rules(CL, 2, alias))

    def test_money_that_is_only_typed_in(self):
        need = (lambda f: f.d.pop("lender_balance_file"), up("acct", opening_balance="1000.00"), up("d", deposits="900000.00"))
        def tie(f): f.d["lender_balance"] = str(900000 + 1000 + float(f.d.get("interest") or 0))
        self.assertIn(("lender-balance-no-file", "STOP"), self.rules(HD, 1, *need, tie))

    def test_a_check_that_cleared_before_it_was_written(self):
        self.assertIn(("cleared-before-paid", "STOP"), self.rules(FN, 2, lambda f: f.c[0]["payment"].update(date="2026-06-12", cleared="2026-06-02")))

    def test_a_long_paper_says_that_it_was_not_read_to_the_end(self):
        def long(f):
            c = canvas.Canvas(str(f.files / "D-102.pdf"))
            for i in range(45): c.drawString(60, 700, f"Example Design Studio invoice D-102 page {i} total 6,500.00 for design work"); c.showPage()
            c.save()
        self.assertIn(("paper-too-long", "REVIEW"), self.rules(CL, 2, long))

    # Records
    def test_loan_date_is_a_loan_term(self):
        p = self.project(FN, 2); (p / "draws/01/closed.json").unlink(); Job(p, 1).close()
        self.assertNotIn("terms-changed", {f["rule"] for f in Job(p, 2).findings})
        x = json.loads((p / "project.json").read_text()); x["loan_date"] = "2020-01-01"; (p / "project.json").write_text(json.dumps(x))
        self.assertIn(("terms-changed", "STOP"), {(f["rule"], f["level"]) for f in Job(p, 2).findings})

    def test_a_starting_point_cannot_hide_a_closed_draw(self):
        def keep(f):
            shutil.copytree(f.dir / "draws/01", self.t / "one"); begin()(f); shutil.copytree(self.t / "one", f.dir / "draws/01")
        with self.assertRaisesRegex(DrawError, "closed"): self.rules(CL, 2, keep)

    def test_a_budget_code_that_excel_reads_as_a_pattern(self):
        def star(f):
            for b in f.p["budget"]: b["code"] = "2*" if b["code"] == "200" else b["code"]
            f.c[1]["code"] = "2*"
        with self.assertRaisesRegex(DrawError, "Excel reads"): self.rules(CL, 2, star)

    # The lender's own form
    def book(self, *rows):
        f = self.t / f"form{len(list(self.t.iterdir()))}.xlsx"; wb = Workbook(); ws = wb.active; ws.title = "S"
        for a, v in rows: ws[a] = v
        wb.save(f); return f
    def test_a_row_between_the_sum_and_the_total(self):
        f = self.book(("A1", "Amount"), ("C7", "=SUM(C2:C5)"))
        with self.assertRaisesRegex(DrawError, "not count"): template.fill_book(f, {"S!C6": 100.0}, self.t / "o.xlsx")
        template.fill_book(self.book(("C7", "=SUM(C2:C5)+C6")), {"S!C6": 100.0}, self.t / "o.xlsx"); template.fill_book(f, {"S!C5": 100.0}, self.t / "o.xlsx")
    def test_an_empty_value_does_not_erase_the_form(self):
        with self.assertRaisesRegex(DrawError, "already has"): template.fill_book(self.book(("B3", "Lender keeps this")), {"S!B3": "", "S!B4": "x"}, self.t / "o.xlsx")
        template.fill_book(self.book(("B3", "sample")), {"S!B3": ""}, self.t / "o.xlsx", replace=["S!B3"]); self.assertIsNone(load_workbook(self.t / "o.xlsx")["S"]["B3"].value)
    def test_a_map_with_vendors_but_no_amounts(self):
        v = {"cost.count": 2, **{f"cost.{i}.vendor": "V" for i in (1, 2)}, **{f"cost.{i}.amount": 5 for i in (1, 2)}}
        with self.assertRaisesRegex(DrawError, "amount"): template.resolve({"cells": {"S!A1": "{cost.1.vendor}", "S!A2": "{cost.2.vendor}", "S!B1": "{cost.1.amount}"}}, v)
        template.resolve({"cells": {f"S!{c}{i}": f"{{cost.{i}.{k}}}" for i in (1, 2) for c, k in (("A", "vendor"), ("B", "amount"))}}, v)
    def test_a_person_ticks_a_certification(self):
        f = self.t / "c.pdf"; c = canvas.Canvas(str(f)); c.drawString(120, 700, "work"); c.acroForm.checkbox(name="I hereby certify the work", x=100, y=700); c.acroForm.checkbox(name="Reserve", x=100, y=600); c.save()
        with self.assertRaisesRegex(DrawError, "sign"): template.fill_pdf(f, {"I hereby certify the work": True}, self.t / "o.pdf")
        template.fill_pdf(f, {"Reserve": True}, self.t / "o.pdf")
    def test_text_that_starts_with_a_slash_must_fit(self):
        f = self.t / "s.pdf"; c = canvas.Canvas(str(f)); c.acroForm.textfield(name="work", x=100, y=700, width=40, height=14, fontSize=10); c.drawString(60, 640, "Description of work"); c.save()
        with self.assertRaisesRegex(DrawError, "too long"): template.fill_pdf(f, {"work": "/" + "long words " * 9}, self.t / "o.pdf")
    def test_a_side_file_of_the_user_is_safe(self):
        mine = self.t / "filling_o.xlsx"; mine.write_text("keep"); template.fill(self.book(("A1", "x")), {"cells": {"S!B4": "y"}}, self.t / "o.xlsx"); self.assertEqual(mine.read_text(), "keep")

    def test_a_script_in_an_invoice_does_not_travel(self):
        f = self.t / "bad.pdf"; c = canvas.Canvas(str(f)); c.drawString(60, 700, "invoice"); c.save(); w = PdfWriter(clone_from=str(f))
        act = lambda s: DictionaryObject({NameObject("/S"): NameObject(s), NameObject("/JS"): TextStringObject("app.alert(1)")})
        note = lambda s: DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Link"), NameObject("/Rect"): ArrayObject([NumberObject(n) for n in (0, 0, 9, 9)]), NameObject("/A"): act(s)})
        w.pages[0][NameObject("/Annots")] = ArrayObject([note("/JavaScript"), note("/Launch"), note("/URI")]); w.pages[0][NameObject("/AA")] = DictionaryObject({NameObject("/O"): act("/JavaScript")}); w.write(str(f))
        documents.merge(self.t / "all.pdf", [("invoice", f)]); page = PdfReader(str(self.t / "all.pdf")).pages[0]
        self.assertNotIn("/AA", page); self.assertEqual([a.get_object()["/A"]["/S"] for a in page["/Annots"] if "/A" in a.get_object()], ["/URI"])

    # Forms
    def test_a_new_version_of_the_tool_needs_a_new_check(self):
        self.assertIsNone(forms.gate("WAIVER-TX")); s = forms.read_status(); s["WAIVER-TX"]["ours"] = "an older text"; forms.write_status(s)
        self.assertEqual(forms.gate("WAIVER-TX")[0], "STOP")
    def test_a_confirmed_new_edition_asks_for_a_look_at_each_box(self):
        s = forms.read_status(); s["HUD-9250"].update(result="CHANGED", confirmed={"by": "A", "date": str(date.today()), "source_sha": s["HUD-9250"]["source_sha"]}); forms.write_status(s)
        level, text = forms.gate("HUD-9250"); self.assertEqual(level, "REVIEW"); self.assertIn("box", text)
    def test_a_file_that_only_begins_like_a_pdf(self):
        forms.check(["HUD-9250"], get=lambda u: b"%PDF-1 nonsense"); f = self.t / "x.pdf"; f.write_bytes(b"%PDF-1 nonsense")
        with self.assertRaisesRegex(DrawError, "opened"): forms.confirm("HUD-9250", "A", "https://www.hud.gov/9250.pdf", "read", str(f))
    def test_the_command_that_the_tool_prints_can_be_used(self):
        for i, f in forms.registry().items():
            for u in f.get("urls", [f.get("url")]): self.assertTrue(forms.official_host(f, u), f"{i}: {u}")
        self.assertEqual(forms.by_hand("WAIVER-CA").count("https://"), 5, "all four pages, and the source")
    def test_an_expired_check_does_not_count_as_current(self):
        s = forms.read_status(); s["WAIVER-TX"]["checked"] = "2026-01-01"; forms.write_status(s); self.assertIn("WAIVER-TX", forms.summary(forms.read_status()))

    def test_setup_does_not_empty_a_folder_that_it_did_not_make(self):
        h = self.t / "h2"; (h / "python").mkdir(parents=True); (h / "python/thesis.txt").write_text("keep")
        r = subprocess.run([sys.executable, str(SCRIPTS / "install.py")], env={**os.environ, "CONSTRUCTION_DRAW_HOME": str(h), "PATH": ""}, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2); self.assertEqual((h / "python/thesis.txt").read_text(), "keep")

    def test_equity_proof_is_silent_when_the_loan_pays_it_all(self):
        self.assertIn(("equity-proof", "REVIEW"), self.rules(CL, 2))
        self.assertNotIn(("equity-proof", "REVIEW"), self.rules(CL, 2, up("loan", equity="168000.00")))


    # Found by the second look
    def test_one_check_under_two_spellings_and_beside_a_balance(self):
        def two(f):
            paid(file="check.pdf", ref="1042")(f); one = dict(f.c[2], amount="500.00"); f.c[:] = [one, dict(one, invoice="T-56", invoice_date="2026-02-24", payment=dict(one["payment"], file="./check.pdf"))]
            pdf("check.pdf", "Sample Bank statement check number 1042", "Paid to Placeholder Title Co on 2026-02-27", "Amount 500.00 balance after it 2,000.00")(f)
        self.assertIn(("payment-short", "STOP"), self.rules(CL, 2, two))
    def test_one_bid_under_three_spellings(self):
        self.assertIn(("hud-three-bids", "STOP"), self.rules(HD, 1, lambda f: [b.update(file=n) for b, n in zip(f.c[1]["bids"], ("bid_1.pdf", "./bid_1.pdf", "../files/bid_1.pdf"))]))
    def test_a_small_fannie_bill_must_be_paid(self):
        small = lambda **k: self.rules(FN, 2, up("c", 0, quantity=1, unit_price="100.00", labor="0", amount="100.00", payment=None, **k))
        self.assertIn(("payment-proof-missing", "STOP"), small()); self.assertNotIn(("payment-proof-missing", "STOP"), small(approval="joint check, servicer email of 2026-06-01"))
    def test_opening_certificates_must_fit_the_earlier_work(self):
        def level(paid_before):
            a = {**json.loads(json.dumps(APP)), "number": 3, "previous_certificates": paid_before}; a["lines"][0].update(previous="80000", this_period="20000")
            return [f["level"] for f in build_pay_app(a, None, 3).findings if f["rule"] == "previous-certificates"]
        self.assertEqual([level("0"), level("70000"), level("76000")], [["STOP"], ["REVIEW"], []])
    def test_an_approval_in_the_future(self):
        a = json.loads(json.dumps(APP)); a["change_orders"] = [{"number": 1, "description": "x", "amount": "0", "status": "approved", "approved_by": "O", "date": str(date.today() + timedelta(days=5))}]
        self.assertIn(("STOP", "date-in-future"), {(f["level"], f["rule"]) for f in build_pay_app(a).findings})
        ok = lambda d: self.rules(FN, 2, up("acct", minimum_balance="1.00"), up("p", terms_change={"approved_by": "L", "date": str(d), "reason": "r"}))
        self.assertIn(("terms-changed", "REVIEW"), ok(date.today())); self.assertIn(("terms-changed", "STOP"), ok(date.today() + timedelta(days=5)))
    def test_a_waiver_after_payment_uses_the_state_of_the_closed_draw(self):
        p = self.project(CL, 2); (p / "draws/01/closed.json").unlink(); Job(p, 1).close(); x = json.loads((p / "project.json").read_text()); Job(p, 1).paid("Example Design Studio")
        x["property"]["state"] = "GA"; x["address"] = x["address"].replace("TN", "GA"); (p / "project.json").write_text(json.dumps(x))
        with self.assertRaisesRegex(DrawError, "closed for a property in TN"): Job(p, 1).paid("Example Design Studio")
    def test_a_changed_lender_map_needs_a_new_build(self):
        p = self.project(CL, 2); job = Job(p, 2)
        with mock.patch.object(documents, "recalculated", lambda path: None), mock.patch.object(documents, "write_workbook", lambda path, *a: Workbook().save(path) or "CHECKED"): job.build()
        Job(p, 2).was_built(); m = p / "bank_form_map.json"; m.write_text(m.read_text() + " ")
        with self.assertRaisesRegex(DrawError, "changed after the last build"): Job(p, 2).was_built()
    def test_a_final_waiver_with_retainage_from_before(self):
        def held(f):
            one = f.dir / "draws/01/draw.json"; d = json.loads(one.read_text()); d["costs"][1].update(amount="6000.00", retainage="500.00"); d["waivers"] = [dict(w, amount="6000.00", paper_reason="test") if w["vendor"] == "Example Design Studio" else w for w in d["waivers"]]; d.pop("stated_total", None)
            one.write_text(json.dumps(d)); (f.dir / "draws/01/closed.json").unlink(); Job(f.dir, 1).close(); next(v for v in f.p["vendors"] if v["name"] == "Example Design Studio").update(final=True)
        self.assertIn(("final-payment-check", "STOP"), self.rules(CL, 2, held))
        def told(f): next(v for v in f.p["vendors"] if v["name"] == "Example Design Studio").update(final_reason="500.00 paid by check 88 on 2026-02-20")
        self.assertNotIn(("final-payment-check", "STOP"), self.rules(CL, 2, held, told))
    def test_a_far_total_and_a_map_in_two_groups(self):
        with self.assertRaisesRegex(DrawError, "not count"): template.fill_book(self.book(("C12", "=SUM(C2:C5)")), {"S!C6": 100.0}, self.t / "o.xlsx")
        template.fill_book(self.book(("C20", "=SUM(C2:C5)")), {"S!C9": 100.0}, self.t / "o.xlsx")  # another part of the form
        with self.assertRaisesRegex(DrawError, "amount"): template.resolve({"cells": {"S!A1": "{cost.1.vendor}"}, "fields": {"x": "{cost.1.amount}"}}, {"cost.count": 1, "cost.1.vendor": "V", "cost.1.amount": 5})
    def test_a_box_with_a_plain_name_beside_a_promise(self):
        f = self.t / "c.pdf"; c = canvas.Canvas(str(f)); c.drawString(120, 703, "I certify that the work is complete and that every bill for it was paid in full"); c.drawString(120, 603, "Reserve for replacements")
        c.acroForm.checkbox(name="CheckBox1", x=95, y=700); c.acroForm.checkbox(name="CheckBox2", x=95, y=600); c.save()
        with self.assertRaisesRegex(DrawError, "sign"): template.fill_pdf(f, {"CheckBox1": True}, self.t / "o.pdf")
        template.fill_pdf(f, {"CheckBox2": True}, self.t / "o.pdf")
    def test_an_edition_with_other_boxes_is_not_filled(self):
        import io
        b = io.BytesIO(); w = PdfWriter(clone_from=str(FIX / "hud_9250_blank.pdf")); w.pages[0]["/Annots"][0].get_object()[NameObject("/TU")] = TextStringObject("a new meaning"); w.write(b)
        f = self.t / "new.pdf"; f.write_bytes(b.getvalue()); forms.check(["HUD-9250"], get=lambda u: b.getvalue())
        with self.assertRaisesRegex(DrawError, "other boxes"): forms.confirm("HUD-9250", "A", "https://www.hud.gov/9250.pdf", "read", str(f))
        same = self.t / "same.pdf"; raw = (FIX / "hud_9250_blank.pdf").read_bytes() + b"\n% again"; same.write_bytes(raw); forms.check(["HUD-9250"], get=lambda u: raw)
        forms.confirm("HUD-9250", "A", "https://www.hud.gov/9250.pdf", "read", str(same)); self.assertEqual(forms.gate("HUD-9250")[0], "REVIEW")
    def test_california_forms_saved_by_hand(self):
        def down(u): raise OSError("down")
        s = forms.read_status(); s.pop("WAIVER-CA"); forms.write_status(s); forms.check(["WAIVER-CA"], get=down); f = forms.registry()["WAIVER-CA"]; saved = []
        from reportlab.platypus import Paragraph, SimpleDocTemplate
        from reportlab.lib.styles import getSampleStyleSheet
        for n in f["files"]:
            at = self.t / f"{n}.pdf"; import re
            SimpleDocTemplate(str(at)).build([Paragraph(re.sub(r"\{\w+\}", " ____ ", x), getSampleStyleSheet()["Normal"]) for x in (forms.HERE / "waivers/forms" / f"{n}.txt").read_text().splitlines()]); saved.append(str(at))
        forms.confirm("WAIVER-CA", "A", f["urls"][0], "read", saved); self.assertIsNone(forms.gate("WAIVER-CA"))
        with self.assertRaises(DrawError): forms.confirm("WAIVER-CA", "A", f["urls"][0], "read", saved[:3])
    def test_every_state_limit_works(self):
        from state_rules import CAPS
        for state, (cap, _, _) in CAPS.items():
            for pct, want in ((cap, False), (cap + 1, True)):
                a = json.loads(json.dumps(APP)); a["retainage"] = {"work": pct, "stored": pct}
                with self.subTest(state=state, pct=pct): self.assertEqual(want, "retainage-over-cap" in {f["rule"] for f in check_retainage({"property": {"state": state}, "retainage_required": {"work": pct, "stored": pct}}, build_pay_app(a))[0]})
    def test_california_forms_keep_every_blank(self):
        for n in forms.registry()["WAIVER-CA"]["files"]:
            text = (forms.HERE / "waivers/forms" / f"{n}.txt").read_text()
            for k in ("{claimant}", "{customer}", "{location}", "{owner}", "{sign_name}", "{sign_title}", "{sign_date}", *(["{through}"] if "progress" in n else []), *(["{amount}", "{check_from}"] if n.startswith("CA_cond") else [])):
                with self.subTest(form=n, blank=k): self.assertIn(k, text)
    def test_a_setup_folder_of_somebody_else(self):
        h = self.t / "h3"; (h / "python").mkdir(parents=True); (h / "python/pyvenv.cfg").write_text("version = 3.8"); (h / "python/thesis.txt").write_text("keep")
        r = subprocess.run([sys.executable, str(SCRIPTS / "install.py")], env={**os.environ, "CONSTRUCTION_DRAW_HOME": str(h), "PATH": ""}, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout); self.assertTrue((h / "python/thesis.txt").exists())


    # Found by a fresh checker that ran the tool. Each fault has the honest case beside it
    def test_a_copy_of_an_invoice_adds_up_with_the_first(self):
        def copy(f):
            shutil.copy(f.files / "D-102.pdf", f.files / "D-102 (1).pdf"); f.c[1]["amount"] = "4000.00"; f.c.append(dict(f.c[1], file="D-102 (1).pdf", code="210", amount="6500.00"))
        self.assertIn(("more-than-the-paper", "STOP"), self.rules(CL, 2, copy))
    def test_an_ordinary_summary_block_can_be_filled(self):
        f = self.book(("B6", "=SUM(B2:B5)"), ("A8", "Loan amount"), ("A9", "Retainage"), ("B12", "=B10+B11"))
        template.fill_book(f, {"S!B8": 5.0, "S!B9": 1.0, "S!B11": 2.0}, self.t / "o.xlsx")
        with self.assertRaisesRegex(DrawError, "not_in_total"): template.fill_book(f, {"S!B7": 5.0}, self.t / "o.xlsx")
        template.fill_book(f, {"S!B7": 5.0}, self.t / "o.xlsx", not_in_total=["S!B7"])
    def test_a_cost_under_the_total_is_refused_also_after_an_empty_row(self):
        f = self.book(("C6", "=SUM(C2:C5)"), ("D8", "=B8-C8")); m, _ = template.resolve({"cells": {"S!C8": "{cost.1.amount}"}}, {"cost.count": 1, "cost.1.amount": 5.0})
        with self.assertRaisesRegex(DrawError, "below the total"): template.fill_book(f, m["cells"], self.t / "o.xlsx", row_amounts=m["row_amounts"])
    def payments(self, *rows):
        from owner import payment_sums
        out = []; payment_sums(lambda level, rule, text: out.append((rule, level)), [{"vendor": "V", "cents": c, "payment": {"ref": r, "date": d, "file": f, **({"amount": a} if a else {})}} for c, r, d, f, a in rows]); return out
    def test_what_is_typed_for_a_shared_check(self):
        d = "2026-02-27"
        for typed in (("6000", None), (None, "4000")): self.assertEqual(self.payments((600000, "1", d, "a.pdf", typed[0]), (400000, "1", d, "a.pdf", typed[1])), [("payment-short", "REVIEW")])
        self.assertEqual(self.payments((50000, "1", d, "a.pdf", "500.00"), (50000, "1", d, "a.pdf", "500.00")), [("payment-short", "REVIEW")])
        self.assertEqual(self.payments((600000, "1", d, "a.pdf", None), (400000, "1", d, "a.pdf", "6000")), [("payment-short", "STOP")])
        self.assertEqual(self.payments((600000, "1", d, "a.pdf", "6000"), (400000, "1", d, "a.pdf", "4000")), [])
        self.assertEqual(self.payments((650000, "ACH", d, "a.pdf", "7000"), (400000, "ACH", d, "b.pdf", None)), [("payment-larger", "REVIEW")])
    def test_a_credit_needs_no_payment(self):
        def credit(f):
            paid(file="T-55.pdf")(f); f.c.append({"vendor": "Example Design Studio", "invoice": "CR-1", "invoice_date": "2026-02-20", "code": "200", "amount": "-500.00", "credit_for": "D-101", "file": "D-102.pdf"})
        self.assertNotIn(("payment-proof-missing", "STOP"), self.rules(CL, 2, credit))
    def test_two_part_payments_keep_two_waivers(self):
        p = self.project(CL, 2); (p / "draws/01/closed.json").unlink(); Job(p, 1).close()
        Job(p, 1).paid("Sample Builders Inc", "100000.00"); Job(p, 1).paid("Sample Builders Inc", "61500.00"); self.assertEqual(len(list((p / "draws/01/after_payment").glob("*.pdf"))), 2)
    def test_a_checklist_box_is_not_a_promise(self):
        f = self.t / "k.pdf"; c = canvas.Canvas(str(f)); c.drawString(120, 703, "Lead-safe certification"); c.acroForm.checkbox(name="Lead-safe certification", x=95, y=700); c.save(); template.fill_pdf(f, {"Lead-safe certification": True}, self.t / "o.pdf")


if __name__ == "__main__": unittest.main()
