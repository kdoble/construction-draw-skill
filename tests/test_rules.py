"""Every rule in the scripts has a known-bad case here. A rule with no case fails the test.

Each case starts from a clean example, where the rule is silent, and plants one fault.
"""
import ast, json, os, re, shutil, subprocess, sys, tempfile, unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from helpers import ROOT, SCRIPTS, home
from reportlab.pdfgen import canvas
from engine import DrawError
from draw import Job

CL, CP, FN, FM, HD = "construction-loan", "contractor-pay-app", "reserve-fannie-mae", "repair-escrow-freddie-mac", "reserve-hud"
soon, far = str(date.today() + timedelta(days=10)), str(date.today() + timedelta(days=400))


class Files:
    """The project as plain dicts. Changed files are written back."""
    def __init__(self, folder, n):
        self.dir, self.n = folder, n
        self.p = json.loads((folder / "project.json").read_text())
        self.d = json.loads((folder / f"draws/{n:02d}/draw.json").read_text())
        a = folder / f"draws/{n:02d}/pay_app.json"
        self.a = json.loads(a.read_text()) if a.exists() else None
        self.files = folder / f"draws/{n:02d}/files"
        self.c = self.d.get("costs", self.d.get("lines"))
    def save(self):
        put = lambda f, x: f.write_text(json.dumps(x))
        put(self.dir / "project.json", self.p); put(self.dir / f"draws/{self.n:02d}/draw.json", self.d)
        if self.a: put(self.dir / f"draws/{self.n:02d}/pay_app.json", self.a)


def up(where, i=None, **k):
    """Set values on project (p), draw (d), pay app (a), a cost or line (c), an SOV line (l) or a waiver (w)."""
    def go(f):
        x = {"p": f.p, "d": f.d, "a": f.a, "c": f.c, "l": (f.a or {}).get("lines"), "w": f.d.get("waivers"), "v": f.p.get("vendors"), "loan": f.p.get("loan"), "acct": f.p.get("reserve")}[where]
        (x if i is None else x[i]).update(k)
    return go
def pop(where, *keys):
    def go(f):
        x = {"p": f.p, "d": f.d, "a": f.a}[where]
        for k in keys[:-1]: x = x[k]
        x.pop(keys[-1])
    return go
def finish(f):
    """The last application: all work done, retainage released."""
    for x in f.a["lines"]:
        c = lambda k: Decimal(str(x.get(k) or 0).replace(",", ""))
        x.update(this_period=str(c("scheduled") - c("previous")), stored="0")
        for k in ("retainage_work", "retainage_stored"): x.pop(k, None)
    f.a.update(retainage={"work": 0, "stored": 0}, retainage_change={"approved_by": "Sample Owner", "date": "2026-02-20", "reason": "work complete"})
def new_cost(**k): return lambda f: f.d["costs"].append({"vendor": "Placeholder Title Co", "invoice": "N-1", "invoice_date": "2026-02-20", "code": "210", "amount": "100.00", "file": "T-55.pdf", **k})
def paid(**pay):
    def go(f):
        f.d["basis"] = "paid"
        for c in f.c: c["payment"] = {"ref": "9", "date": "2026-02-27", "file": "T-55.pdf", **pay}
    return go
def second(change):
    """Close HUD request 1, then ask again."""
    def go(f):
        Job(f.dir, 1).close(); old = f.dir / "draws/01"; two = f.dir / "draws/02"; two.mkdir()
        shutil.copytree(old / "files", two / "files")
        d = json.loads((old / "draw.json").read_text()); d.update(number=2, date="2026-08-30", lender_balance="126757.00"); d["lines"] = [d["lines"][1]]; change(d)
        (two / "draw.json").write_text(json.dumps(d)); f.n, f.d, f.go = 2, d, 2
    return go
def pdf(name, *lines):
    """Put a paper with these words in the files folder."""
    def go(f):
        c = canvas.Canvas(str(f.files / name))
        for i, x in enumerate(lines): c.drawString(60, 750 - 16 * i, x)
        c.save()
    return go
def old_paper(name, new): return lambda f: shutil.copy(f.dir / "draws/01/files" / name, f.files / new)
def studio(amount, *also): return new_cost(vendor="Example Design Studio", code="200", amount=amount, credit_for="D-101", invoice="CR-" + (also[0] if also else "1"))
def many(*fs): return lambda f: [g(f) for g in fs]
def write(name, text): return lambda f: (f.files / name).write_text(text)
def copy(a, b): return lambda f: shutil.copy(f.files / a, f.files / b)
def opened(*a, **k):
    """Change a draw that the example had closed."""
    return lambda f: ((f.dir / f"draws/{f.n:02d}/closed.json").unlink(), up(*a, **k)(f))

def rename(told):
    def go(f):
        v = next(v for v in f.p["vendors"] if v["name"] == "Example Design Studio"); v["name"] += " LLC"; f.c[1]["vendor"] = v["name"]
        if told: v["formerly"] = ["Example Design Studio"]
    return go
def no_rights(f):
    """Say that a paid vendor has no lien rights, and drop its waivers."""
    next(v for v in f.p["vendors"] if v["name"] == "Example Design Studio")["lien_rights"] = False
    f.d["waivers"] = [w for w in f.d["waivers"] if w["vendor"] != "Example Design Studio"]
def deleted_work(f):
    """A change order takes work out, but every first line is billed in full."""
    finish(f); f.a["change_orders"].append({"number": "9", "description": "deleted", "amount": "-40000.00", "status": "approved", "approved_by": "Sample Owner", "date": "2026-02-10"})
    f.a["lines"].append({"id": "C9", "description": "deleted", "scheduled": "-40000.00", "previous": "0", "this_period": "0", "stored": "0", "change_order": True})
def hud_again(invoice):
    """Request 1 repaid finished work. Ask for the same item again as an advance."""
    def go(f):
        done = json.loads(json.dumps(f.c[0])); second(lambda d: d["lines"][0].update(code=done["code"], **({"vendor": done["vendor"], "invoice": done["invoice"]} if invoice else {})))(f)
    return go
def tool_form(kind, scope):
    """The tool's own form of the wrong sort, signed, in place of the contractor's unconditional progress waiver."""
    def go(f):
        import documents, waivers
        v = {"name": "Sample Builders Inc"}; at = f.files / f.d["waivers"][2]["file"]
        documents.waiver_pdf(at, waivers.fill(f.p, v, {"kind": kind, "scope": scope, "cents": 16150000, "through": "2026-01-31", "for": "previous"}))
    return go
def resaved(*words): return lambda f: pdf(f.d["waivers"][2]["file"], *words)(f)
def own_paper(i, said):
    """The vendor's own waiver form for waiver i: the right name, amount and date, with these words."""
    def go(f):
        w = f.d["waivers"][i]
        pdf("own.pdf", "Waiver of lien rights", w["vendor"], f"Amount {Decimal(w['amount']):,.2f}", f"Through {w['through']}", said, "signed J. Sample")(f); w["file"] = "own.pdf"
    return go
def scan(name):
    """A picture of the paper, with no text in it."""
    def go(f):
        from PIL import Image
        Image.new("RGB", (300, 400), "white").save(f.files / name, "PDF")
    return go
def resaved_file(name, new):
    """The old paper, saved again, so that its bytes are different."""
    def go(f):
        from pypdf import PdfWriter
        w = PdfWriter(clone_from=str(f.dir / "draws/01/files" / name)); w.add_metadata({"/Title": "again"}); w.write(str(f.files / new))
    return go
def own_waiver(**k): return lambda f: f.d.update(waivers=[{"vendor": "Sample Builders Inc", "kind": "conditional", "for": "current", "amount": "177650.00", "through": "2026-02-28", "signed": False, **k}])

def next_draw(change=lambda d: None):
    """Close loan draw 2, then ask for one more small cost in draw 3."""
    def go(f):
        Job(f.dir, 2).close(); two, three = f.dir / "draws/02", f.dir / "draws/03"; (three / "files").mkdir(parents=True)
        pdf_at(three / "files/T-60.pdf", "Placeholder Title Co invoice number T-60", "dated 2026-03-10", "Total due 100.00 for the title update")
        d = json.loads((two / "draw.json").read_text()); d.update(number=3, period_from="2026-03-01", period_to="2026-03-31", waivers=[], documents=[], previous_paid=["Example Design Studio", "Sample Builders Inc"],
            costs=[dict(d["costs"][2], invoice="T-60", invoice_date="2026-03-10", amount="100.00", file="T-60.pdf")]); d.pop("stated_total", None); change(d)
        (three / "draw.json").write_text(json.dumps(d)); f.n, f.go, f.d, f.a = 3, 3, d, None
    return go
def pdf_at(path, *lines):
    c = canvas.Canvas(str(path)); [c.drawString(60, 750 - 16 * i, x) for i, x in enumerate(lines)]; c.save()
def begin(**k):
    """Throw away draw 1, and start from the totals of the last draw that was sent."""
    def go(f):
        shutil.rmtree(f.dir / "draws/01")
        f.p["starting_point"] = {"draw": 1, "period_to": "2026-01-31", "equity": "168000.00", "loan": "0", "source": "Draw 1 as the lender approved it", "drawn": [{"code": "100", "amount": "161500.00"}, {"code": "200", "amount": "6500.00"}],
                                 "invoices": [{"vendor": "Example Design Studio", "invoice": "D-101", "amount": "6500.00"}], **k}
    return go
def spoil(what, **k):
    """Change the bank's own form, or its map."""
    def go(f):
        m = f.dir / "bank_form_map.json"; d = json.loads(m.read_text())
        if what == "form": (f.dir / "bank_form.xlsx").write_bytes((f.dir / "bank_form.xlsx").read_bytes() + b" ")
        d["cells"].update(k.get("cells", {})); m.write_text(json.dumps(d))
    return go
def long_pdf(path, words):
    c = canvas.Canvas(str(path)); [(c.drawString(60, 700, f"{words}, page {i}"), c.showPage()) for i in range(45)]; c.save()
small = dict(vendor="Example Paint Co", code="100", no_pay_app_reason="small job", amount="1000.00")

S, R = "STOP", "REVIEW"
hud2 = lambda **k: second(lambda d: d["lines"][0].update(k))
CASES = [
    ("contract-budget", R, CL, 2, up("p", budget_changes=[])),
    ("pending-shortfall", R, CL, 2, lambda f: f.a["change_orders"][1].update(amount="38000.01")),
    ("shared-unit-photo", R, FM, 1, up("c", 0, location="Units 20, 21", quantity=2, installations=[dict(unit=str(i), equipment_id=str(i)) for i in (20,21)])),
    ("materials-roll", S, CL, 2, up("l", 2, stored="20000.00")),
    ("order-match", S, CL, 2, up("l", 6, id="CO2", description="Dog park")),
    ("unit-register", S, FN, 2, up("c", 1, location="Units 204, 204, 311")),
    # money engine
    ("sov-ties-to-contract", S, CL, 2, up("l", 0, scheduled="60001.00")),
    ("original-lines-tie", S, CL, 2, up("l", 6, change_order=False)),
    ("line-overbilled", S, CL, 2, up("l", 0, this_period="1.00")),
    ("negative-stored", S, CL, 2, up("l", 0, stored="-1.00")),
    ("negative-period", R, CL, 2, up("l", 1, this_period="-1.00")),
    ("negative-payment", S, CP, 1, opened("a", previous_certificates="999999.00")),
    ("prior-app-missing", S, CP, 1, opened("a", number=2)),
    ("first-app-has-history", S, CP, 1, opened("a", previous_certificates="1.00")),
    ("number-sequence", S, CP, 2, up("a", number=3)),
    ("period-sequence", S, CP, 2, up("a", period_to="2026-01-31")),
    ("previous-certificates", S, CL, 2, up("a", previous_certificates="161499.99")),
    ("line-dropped", S, CL, 2, lambda f: f.a["lines"].pop(5)),
    ("previous-work", S, CL, 2, up("l", 1, previous="89999.00")),
    ("scheduled-changed", R, CL, 2, many(up("l", 4, scheduled="199000.00"), up("l", 5, scheduled="41000.00"))),
    ("stored-vanished", R, CL, 2, up("l", 2, this_period="0.00")),
    ("new-line-history", S, CL, 2, up("l", 6, previous="1.00")),
    ("approval-after-period", R, CL, 2, lambda f: f.a["change_orders"][0].update(date="2026-03-01")),
    ("change-order-no-approver", S, CL, 2, lambda f: f.a["change_orders"][0].update(approved_by="   ")),
    ("change-order-no-approver", S, CL, 2, lambda f: f.a["change_orders"][0].pop("approved_by")),
    ("original-contract-changed", S, CL, 2, many(up("a", original_contract="760000.00"), up("l", 4, scheduled="210000.00"))),
    ("change-order-changed", S, CP, 2, lambda f: third(f, amount="22000.00")),
    ("period-in-future", S, CL, 2, up("d", period_to=far)),
    ("period-in-future", S, FN, 2, up("d", date=far)),
    ("period-not-over", R, CP, 2, up("a", period_to=soon)),
    # found by the money checker
    ("invoice-looks-repeated", S, CL, 2, new_cost(vendor="Example Design Studio", invoice="102", code="200", amount="6500.00")),
    ("invoice-looks-repeated", R, CL, 2, new_cost(vendor="Example Design Studio", invoice="102", code="200", amount="6500.00", repeat_reason="second building")),
    ("invoice-looks-repeated", S, FN, 2, lambda f: f.c.append(dict(f.c[2], invoice="41"))),
    ("invoice-number-close", R, CL, 2, up("c", 1, invoice="D-101R")),
    ("invoice-number-close", R, FN, 2, lambda f: f.c.append(dict(f.c[2], invoice="HV-44-A", amount="1.00", unit_price="1.00", labor="0", quantity=1))),
    ("invoice-other-vendor", R, CL, 2, up("c", 1, invoice="D-101", invoice_date="2026-01-20", vendor="Placeholder Title Co")),
    ("invoice-other-vendor", R, FN, 2, lambda f: f.c.append(dict(f.c[2], vendor="Example Appliance Supply"))),
    ("vendor-gone", S, CL, 2, lambda f: f.p["vendors"].__delitem__(slice(1, 2))),
    ("vendor-gone", S, FN, 2, lambda f: f.p.update(vendors=[v for v in f.p["vendors"] if "Appliance" not in v["name"]])),
    ("vendor-gone", S, CL, 2, rename(False)),
    ("invoice-drawn-before", S, CL, 2, many(rename(True), up("c", 1, invoice="D-101"))),
    ("terms-changed", S, CL, 2, no_rights),
    ("terms-changed", S, CL, 2, lambda f: f.p["contractor"].update(name="Another Builder Inc")),
    ("no-lien-rights", R, FN, 2, lambda f: ([v.update(lien_rights=False) for v in f.p["vendors"]], f.c[0].update(labor="100.00"))),
    ("contract-overbilled", S, CP, 2, deleted_work),
    ("credit-not-taken", R, CP, 2, deleted_work),
    ("advance-and-payment", S, HD, 1, lambda f: f.c.append(dict(f.c[0], code=f.c[1]["code"], invoice="Z-1"))),
    ("advance-and-payment", R, HD, 1, lambda f: f.c.append(dict(f.c[0], code=f.c[1]["code"], invoice="Z-1", repeat_reason="other building"))),
    ("advance-already-paid", S, HD, 1, hud_again(invoice=True)),
    ("advance-already-paid", R, HD, 1, hud_again(invoice=False)),
    ("final-not-complete", S, CL, 2, many(up("v", 1, final=True), up("c", 1, amount="6000.00", retainage="500.00"))),
    ("payment-short", S, CL, 2, paid(amount="1.00")), ("payment-larger", R, CL, 2, paid(amount="999999.00")),
    ("payment-short", S, FN, 2, lambda f: f.c[0]["payment"].update(amount="5000.00")),
    ("text-cannot-print", S, CL, 2, up("p", borrower="\u0412\u043b\u0430\u0434 LLC")),
    ("text-cannot-print", S, FN, 2, up("c", 0, description="Roof \U0001F3E0")),
    ("nothing-requested", S, CL, 2, lambda f: f.c.clear()),
    ("nothing-requested", S, FN, 2, lambda f: f.c.clear()),
    ("waiver-kind-differs", S, CL, 2, resaved("Sample Builders Inc", "conditional, previous draw", "Amount 161,500.00", "Through 2026-01-31")),
    ("waiver-scope-differs", S, CL, 2, resaved("FINAL WAIVER AND RELEASE OF LIEN", "Sample Builders Inc unconditional", "Amount 161,500.00", "Through 2026-01-31")),
    ("waiver-scope-differs", R, CL, 2, resaved("Sample Builders Inc unconditional", "Amount 161,500.00", "Through 2026-01-31", "The claimant has work on this job for the owner named above and at the address named in the contract.", "It has received the full price and more words are here to pass the first forty words.", "This is a final release.")),
    ("waiver-scope-differs", S, CL, 2, tool_form("unconditional", "final")),
    ("waiver-kind-differs", S, CL, 2, tool_form("conditional", "progress")),
    ("paper-used-before", R, CL, 2, resaved_file("signed_current_Sample.pdf", "signed_previous_Sample.pdf")),
    ("cost-not-positive", S, CL, 2, new_cost(credit_for="D-101")),
    ("credit-on-paper", R, CL, 2, pdf("D-102.pdf", "Example Design Studio credit memo number D-102", "dated 2026-02-20 credit of 6,500.00 for work")),
    ("terms-changed", S, CL, 2, lambda f: (f.p["required_documents"][0].update(draws=[1]), f.d["documents"].pop(0))),
    ("terms-changed", S, CL, 2, up("loan", days_between_draws=5)),
    ("advance-drawn-before", R, HD, 1, hud2(code="R2", amount="100.00", labor="0", unit_price="100.00", quantity=1)),
    ("waiver-form-unknown", R, CL, 2, resaved("Sample Builders Inc", "unconditional, for the payment before this one", "Amount 161,500.00", "Through 2026-01-31")),
    *[(rule, S, CL, 2, resaved("Sample Builders Inc", said, "Amount 161,500.00", "Through 2026-01-31")) for rule, said in (
        ("waiver-scope-differs", "FULL WAIVER AND RELEASE OF LIEN, all work furnished"), ("waiver-scope-differs", "PAID IN FULL, releases the property"),
        ("waiver-scope-differs", "any and all liens, past and future"), ("waiver-scope-differs", "nothing further is owed on this contract"))],
    *[("waiver-scope-differs", S, CL, 2, resaved("Sample Builders Inc", "unconditional", "Amount 161,500.00", "Through 2026-01-31", said)) for said in (
        "Claimant hereby waives and releases any and all lien rights on the property.", "Claimant waives all rights to file a mechanics lien, now and in the future.",
        "Claimant releases any and all claims for work furnished to date or at any time hereafter.")],
    ("waiver-kind-differs", S, CL, 1, many(opened("d", note="x"), own_paper(0, "waives all lien rights whether or not payment is received"))),
    ("paper-not-read", R, CL, 2, scan("D-102.pdf")),
    ("invoice-drawn-before", S, CL, 2, new_cost(vendor="Example Design Studio", invoice="INV D-101", code="200", amount="6500.00", invoice_date="2026-02-03")),
    ("invoice-number-close", R, CL, 2, new_cost(vendor="Example Design Studio", invoice="Inv# 101", code="200", amount="6500.00", invoice_date="2026-02-03")),
    ("waiver-kind-differs", R, CL, 2, many(resaved("Sample Builders Inc", "conditional, previous draw", "Amount 161,500.00", "Through 2026-01-31"), up("w", 2, paper_reason="title line is wrong"))),
    ("waiver-through-differs", S, CL, 2, resaved("Sample Builders Inc", "unconditional, previous draw", "Amount 161,500.00", "Through December 31, 2025")),
    ("paper-used-before", S, CL, 2, resaved_file("signed_current_Sample.pdf", "signed_current_Sample.pdf")),
    ("file-drawn-before", S, CL, 2, resaved_file("D-101.pdf", "D-102.pdf")),
    ("waiver-looks-unsigned", R, CL, 2, resaved("Sample Builders Inc", "unconditional, previous draw", "Amount 161,500.00", "____________________")),
    ("waiver-not-asked", R, CL, 2, lambda f: f.d["waivers"].append(dict(f.d["waivers"][0], vendor="Placeholder Title Co"))),
    ("waiver-missing", R, CP, 2, lambda f: f.d.pop("waivers", None)),
    ("waiver-amount", S, CP, 2, own_waiver(amount="1.00")),
    ("waiver-date", S, CP, 2, own_waiver(through="2025-01-01")),
    ("waiver-too-early", S, CP, 2, own_waiver(kind="unconditional")),
    ("waiver-too-early", S, CL, 2, up("w", 0, kind="unconditional")),
    ("waiver-unsigned", R, CP, 2, own_waiver(signed=False)),
    ("invoice-file-differs", R, CL, 2, pdf("D-102.pdf", "Example Design Studio invoice number D-102", "dated 2026-02-20 Total due 6500 for work on 1,200 sq ft")),
    # retainage and state
    ("retainage-rate-missing", S, CL, 2, pop("p", "retainage_required")),
    ("retainage-too-low", S, CL, 2, up("a", retainage={"work": 0, "stored": 0})),
    ("retainage-too-low", S, CP, 2, up("l", 1, retainage_work=2)),
    ("retainage-too-low", R, CL, 2, up("a", retainage={"work": 2, "stored": 2}, retainage_change={"approved_by": "Example Bank", "date": "2026-02-20", "reason": "half done"})),
    ("retainage-too-high", R, CL, 2, up("a", retainage={"work": 6, "stored": 6})),
    ("retainage-over-cap", S, CL, 2, up("a", retainage={"work": 10, "stored": 10})),
    ("retainage-cap-not-checked", R, CP, 2, lambda f: (f.p["property"].update(state="OH"), f.p.update(address="1 Example Way, Sampleville, OH 00000"))),
    ("retainage-old-contract", R, CP, 2, lambda f: (f.p["property"].update(state="CA"), f.p.update(address="1 Example Way, Sampleville, CA 00000"), f.a["retainage"].update(work=10))),
    ("retainage-over-cap", S, CP, 2, lambda f: (f.p["property"].update(state="CA"), f.p.update(address="1 Example Way, Sampleville, CA 00000"), f.p["contractor"].update(contract_date="2026-01-01"), f.a["retainage"].update(work=10))),
    ("texas-reserved-funds", R, CP, 2, lambda f: (f.p["property"].update(state="TX"), f.p.update(address="1 Example Way, Sampleville, TX 00000"))),
    ("tennessee-escrow", S, CL, 2, lambda f: f.p["contractor"].pop("retainage_escrow")),
    ("tennessee-escrow-short", S, CL, 2, lambda f: f.p["contractor"]["retainage_escrow"].update(deposited="17849.99")),
    ("state-does-not-match", S, HD, 1, lambda f: f.p["property"].update(state="KY")),
    # owner's draw
    ("budget-change-unapproved", S, CL, 2, lambda f: f.p["budget_changes"].append({"from": "900", "to": "200", "amount": "5.00"})),
    ("draw-too-soon", R, CL, 2, up("loan", days_between_draws=45)),
    ("draw-too-soon", R, FN, 2, up("acct", days_between_requests=120)),
    ("period-sequence", S, CL, 2, up("d", period_from="2026-01-31")),
    ("unknown-code", S, CL, 2, up("c", 1, code="999")),
    ("vendor-not-set-up", S, CL, 2, up("c", 1, vendor="Nobody Example")),
    ("w9-missing", R, CL, 2, up("v", 0, w9=False)),
    ("insurance-expired", R, CL, 2, up("v", 0, coi_expires="2026-02-01")),
    ("related-party", R, CL, 2, up("v", 1, related_party=True)),
    ("no-lien-rights", R, CL, 2, up("v", 0, lien_rights=False)),
    ("cost-not-positive", S, CL, 2, new_cost(amount="-50000.00")),
    ("cost-not-positive", S, CL, 2, new_cost(vendor="Example Design Studio", code="200", amount="-6500.01", credit_for="D-101")),
    ("cost-not-positive", S, CL, 2, many(studio("-6500.00"), studio("-0.01", "2"))),
    ("cost-not-positive", S, CL, 2, new_cost(vendor="Example Design Studio", code="210", amount="-350.00", credit_for="D-101")),
    ("invoice-drawn-before", S, CL, 2, many(up("c", 1, invoice="D-101", amount="-1.00", credit_for="D-101"))),
    ("pay-app-vendor", S, CL, 2, up("c", 0, vendor="Example Design Studio")),
    ("final-not-complete", S, CP, 2, lambda f: f.p["contractor"].update(final=True)),
    ("final-not-complete", S, CL, 2, up("v", 0, final=True)),
    ("final-not-complete", S, CL, 2, lambda f: f.p["contractor"].update(final=True)),
    ("final-payment-check", R, CL, 2, up("v", 1, final=True)),
    ("final-not-marked", R, CP, 2, finish),
    ("cost-after-final", R, CL, 2, lambda f: edit_record(f, finals=["exampledesignstudio"])),
    ("cost-to-complete-low", S, CL, 2, up("p", cost_to_complete="0.00")),
    ("cost-to-complete-low", R, CL, 2, up("p", cost_to_complete="500000.00", cost_to_complete_reason="roof bid came in low")),
    ("credit", R, CL, 2, new_cost(vendor="Example Design Studio", code="200", amount="-500.00", credit_for="D-101")),
    ("pay-app-missing", S, CL, 2, lambda f: ((f.dir / "draws/02/pay_app.json").unlink(), setattr(f, "a", None))),
    ("contractor-without-pay-app", S, CL, 2, new_cost(vendor="Sample Builders Inc", code="100")),
    ("contractor-without-pay-app", R, CL, 2, new_cost(vendor="Sample Builders Inc", code="100", no_pay_app_reason="permit fee")),
    ("pay-app-ties", S, CL, 2, up("c", 0, amount="177650.01")),
    ("pay-app-period", S, CL, 2, up("a", period_to="2026-03-01")),
    ("pay-app-blocked", S, CL, 2, up("l", 0, this_period="1.00")),
    ("invoice-number-missing", S, CL, 2, up("c", 1, invoice="")),
    ("invoice-file-missing", S, CL, 2, up("c", 1, file=None)),
    ("invoice-drawn-before", S, CL, 2, up("c", 1, invoice="d 101")),
    ("invoice-drawn-before", S, CL, 2, up("c", 1, invoice="D-0101")),
    ("invoice-drawn-before", S, CL, 2, up("c", 1, invoice="D-101", amount="6499.99")),
    ("invoice-drawn-before", R, CL, 2, up("c", 1, invoice="D-101", repeat_reason="second half")),
    ("invoice-looks-repeated", S, CL, 2, up("c", 1, invoice="D-101A", invoice_date="2026-01-20")),
    ("invoice-twice-in-draw", S, CL, 2, lambda f: f.c.append(dict(f.c[1], amount="6499.99"))),
    ("invoice-split", S, CL, 2, lambda f: f.c.append(dict(f.c[1], code="210"))),
    ("invoice-split", R, CL, 2, lambda f: f.c.append(dict(f.c[1], code="210", amount="1.00"))),
    ("invoice-split", S, FN, 2, lambda f: f.c.append(dict(f.c[0], location="Building D"))),
    ("invoice-split", S, FN, 2, lambda f: f.c.append(dict(f.c[0], code="R3"))),
    ("invoice-split", R, FN, 2, lambda f: f.c.append(dict(f.c[0], location="Building D", repeat_reason="two equal roofs"))),
    ("more-than-the-paper", S, CL, 2, up("c", 1, amount="6500.01")),
    ("more-than-the-paper", R, CL, 2, up("c", 1, amount="6500.01", paper_reason="page 2 has the tax")),
    ("more-than-the-paper", S, FN, 2, lambda f: f.c.append(dict(f.c[0], location="Building D"))),
    ("invoice-file-differs", R, CL, 2, pdf("D-102.pdf", "Example Design Studio invoice number D-102", "dated 2026-02-20 total due 16,500.00 for work")),
    ("invoice-file-differs", R, CL, 2, pdf("D-102.pdf", "Example Design Studio invoice number D-1021", "dated 2026-02-20 total due 6,500.00 for work")),
    ("invoice-after-period", S, CL, 2, up("c", 1, invoice_date="2026-03-01")),
    ("invoice-old", R, CL, 2, up("c", 1, invoice_date="2025-02-20")),
    ("date-in-future", S, CL, 2, up("c", 1, invoice_date=far)),
    ("date-in-future", S, CL, 2, paid(date=far)),
    ("payment-proof-missing", S, CL, 2, paid(ref="")),
    ("payment-file-missing", S, CL, 2, paid(file="")),
    ("payment-not-cleared", S, CL, 2, many(paid(), up("d", basis="cleared"))),
    ("photo-missing", R, CL, 2, paid()),
    ("photo-missing", S, CL, 2, up("p", photos_required=True)),
    ("stated-total", S, CL, 2, up("d", stated_total="184150.00")),
    ("line-over-budget", S, CL, 2, up("c", 1, amount="50000.00")),
    ("loan-out-of-balance", S, CL, 2, up("p", cost_to_complete="547000.01")),
    ("loan-exceeded", S, CL, 2, up("loan", amount="100.00")),
    ("below-minimum", R, CL, 2, up("loan", minimum_draw="185000.01")),
    ("terms-changed", S, CL, 2, up("loan", amount="750000.00")),
    ("terms-changed", R, CL, 2, up("p", loan={"amount": "750000.00", "equity": "180000.00", "equity_first": True}, terms_change={"approved_by": "Example Bank", "date": "2026-02-20", "reason": "loan modification 1"})),
    ("terms-changed", S, CL, 2, up("p", retainage_required={"work": 0, "stored": 0})),
    ("terms-changed", S, CP, 2, up("p", retainage_required={"work": 0, "stored": 0})),
    ("terms-changed", S, CL, 2, many(lambda f: f.p["required_documents"].pop(), lambda f: f.d["documents"].pop())),
    ("terms-changed", S, CL, 2, many(up("loan", amount="750000.00"), up("p", terms_change={"approved_by": "Example Bank", "date": "2025-12-20", "reason": "an older change"}))),
    ("terms-changed", S, FN, 2, up("acct", lien_waivers=False)),
    ("waiver-missing", S, CL, 2, lambda f: f.d["waivers"].pop(2)),
    ("waiver-amount", S, CL, 2, up("w", 0, amount="161500.00")),
    ("waiver-date", S, CL, 2, up("w", 0, through="2026-02-27")),
    ("waiver-date-late", S, CL, 2, up("w", 0, through="2029-12-31")),
    ("waiver-date-late", R, CL, 2, up("w", 0, through="2026-03-05")),
    ("waiver-unsigned", S, CL, 2, up("w", 0, signed=False)),
    ("waiver-file-missing", S, CL, 2, up("w", 0, file=None)),
    # files
    ("waiver-file-wrong", S, CL, 2, up("w", 0, file="APP-2.pdf")),
    ("waiver-file-wrong", S, CL, 2, many(copy("APP-2.pdf", "copy.pdf"), up("w", 0, file="copy.pdf"))),
    ("waiver-is-blank-form", S, CL, 2, lambda f: ((f.dir / "draws/02/out/waivers_to_sign").mkdir(parents=True), shutil.copy(f.files / "signed_current_Sample.pdf", f.dir / "draws/02/out/waivers_to_sign/x.pdf"))),
    ("paper-used-before", S, CL, 2, old_paper("signed_current_Sample.pdf", "signed_current_Sample.pdf")),
    ("paper-used-before", R, CL, 2, old_paper("inspection.pdf", "inspection.pdf")),
    ("paper-used-before", R, FN, 2, old_paper("paid_AP-310.pdf", "paid_RF-88.pdf")),
    ("paper-used-before", R, FN, 2, old_paper("photo_AP-310.png", "photo_RF-88.png")),
    ("waiver-looks-unsigned", R, CL, 2, pdf("signed_current_Example.pdf", "Conditional Lien Waiver Example Design Studio 6,500.00", "Signature: ____________________", "For signature by Example Design Studio.")),
    ("file-used-twice", R, FN, 2, up("c", 1, photo="photo_RF-88.png")),
    ("waiver-file-differs", R, CL, 2, up("w", 0, file="signed_previous_Sample.pdf")),
    ("file-used-twice", R, CL, 2, up("c", 1, file="T-55.pdf")),
    ("file-drawn-before", S, CL, 2, lambda f: shutil.copy(f.dir / "draws/01/files/D-101.pdf", f.files / "D-102.pdf")),
    ("invoice-file-differs", R, CL, 2, many(up("c", 1, amount="6400.00"), up("w", 1, amount="6400.00"))),
    ("invoice-file-differs", R, CL, 2, up("c", 1, invoice="D-103")),
    ("file-not-found", S, CL, 2, up("c", 1, file="no.pdf")),
    ("file-unreadable", S, CL, 2, write("D-102.pdf", "not a pdf")),
    ("file-unreadable", S, CL, 2, many(write("x.docx", "x"), up("c", 1, file="x.docx"))),
    ("file-not-used", R, CL, 2, write("extra.txt", "x")),
    ("excluded-no-reason", S, CL, 2, up("d", excluded=[{"file": "x.pdf"}])),
    ("excluded-but-used", S, CL, 2, up("d", excluded=[{"file": "D-102.pdf", "reason": "duplicate"}])),
    ("document-missing", S, CL, 2, lambda f: f.d["documents"].pop()),
    ("document-sent-by-others", R, CL, 2, lambda f: f.d["documents"][0].update(file=None, sent_by="x")),
    # forms
    ("form-version", S, HD, 1, lambda f: home(os.environ["CONSTRUCTION_DRAW_HOME"], HUD_9250={"result": "CHANGED"})),
    ("form-version", S, CL, 2, up("d", forms={"HUD-404": {"fields": {"a": "b"}}})),
    ("official-form-empty", S, CL, 2, up("p", official_forms=["HUD-2328"])),
    ("official-form-override", S, HD, 1, up("d", forms={"HUD-9250": {"fields": {"DOLLAR AMOUNT": "999,999.00"}}})),
    ("official-form-override", S, CL, 2, up("d", forms={"HUD-9250": {"fields": {"DOLLAR AMOUNT": "999,999.00"}}})),
    ("official-form-typed", R, CL, 2, up("d", forms={"HUD-2328": {"fields": {"x": "1"}}})),
    ("official-form-not-filled", S, CL, 2, up("d", forms={"HUD-2328": {"fields": {"x": "1"}}})),
    ("energy-note", R, HD, 1, lambda f: f.c[0].pop("energy_efficient")),
    ("energy-note", R, HD, 1, up("c", 0, energy_efficient=False)),
    ("official-form-not-filled", S, HD, 1, up("p", name="A Very Long Example Name For A Senior Housing Property In Sampleville")),
    # reserve
    ("number-sequence", S, HD, 1, many(second(lambda d: None), lambda f: edit_record(f))),
    ("number-sequence", S, CL, 2, lambda f: edit_record(f)),
    ("period-sequence", S, FN, 2, up("d", date="2026-03-31")),
    ("hud-quarterly", R, HD, 1, second(lambda d: d.update(date="2026-05-30"))),
    ("line-math", S, FN, 2, up("c", 0, amount="41300.01")),
    ("line-not-positive", S, FN, 2, up("c", 2, unit_price="0.00", amount="0.00")),
    ("advance-drawn-before", S, HD, 1, second(lambda d: None)),
    ("advance-drawn-before", S, HD, 1, hud2(code="R2")),
    ("advance-drawn-before", S, HD, 1, hud2(vendor="Sample Cooling Co")),
    ("advance-drawn-before", R, HD, 1, hud2(repeat_reason="six more, building 3")),
    ("repair-late", R, FM, 1, lambda f: f.p["items"][1].update(deadline="2026-04-01")),
    ("item-not-in-schedule", S, FN, 2, lambda f: f.c[2].pop("why")),
    ("item-not-in-schedule", S, FM, 1, up("c", 0, code="ZZ", why="it broke")),
    ("item-needs-lender-ok", R, FM, 1, up("c", 0, code="ZZ", approval="servicer email")),
    ("routine-maintenance", S, FN, 2, up("c", 0, routine=True)),
    ("location-missing", S, FN, 2, up("c", 0, location="")),
    ("vendor-not-set-up", S, HD, 1, up("c", 1, vendor="Nobody Example")),
    ("work-not-complete", S, FN, 2, up("c", 0, advance=True)),
    ("work-not-complete", S, FN, 2, up("c", 0, completed=None)),
    ("work-not-complete", S, FN, 2, up("c", 0, completed="2026-07-01")),
    ("hud-three-bids", S, HD, 1, lambda f: f.c[1]["bids"].pop()),
    ("hud-three-bids", S, HD, 1, lambda f: [b.update(file="bid_1.pdf") for b in f.c[1]["bids"]]),
    ("hud-three-bids", S, HD, 1, lambda f: [b.update(vendor="Placeholder Heating and Air") for b in f.c[1]["bids"]]),
    ("file-not-found", S, HD, 1, lambda f: f.c[1]["bids"][2].update(file="nope.pdf")),
    ("advance-not-the-bid", S, HD, 1, up("c", 1, labor="2600.00", amount="18500.00")),
    ("not-the-lowest-bid", S, HD, 1, lambda f: f.c[1]["bids"][1].update(amount="18000.00")),
    ("not-the-lowest-bid", R, HD, 1, many(lambda f: f.c[1]["bids"][1].update(amount="18000.00"), up("c", 1, bid_reason="longer warranty"))),
    ("photo-missing", R, FN, 2, up("c", 0, photo=None)),
    ("invoice-number-missing", S, FN, 2, up("c", 0, invoice="")),
    ("invoice-drawn-before", S, FN, 2, up("c", 2, vendor="Example Appliance Supply", invoice="AP-0310")),
    ("invoice-looks-repeated", S, FN, 2, up("c", 2, vendor="Example Appliance Supply", invoice="AP-999", invoice_date="2026-03-10", quantity=1, unit_price="8874.00", amount="8874.00")),
    ("invoice-twice-in-draw", S, FN, 2, lambda f: f.c.append(dict(f.c[1]))),
    ("invoice-twice-in-draw", S, HD, 1, lambda f: f.c.append(dict(f.c[1]))),
    ("invoice-after-period", S, FN, 2, up("c", 0, invoice_date="2026-07-02")),
    ("invoice-old", R, FN, 2, up("c", 0, invoice_date="2025-06-12")),
    ("date-in-future", S, FN, 2, up("c", 0, invoice_date=far)),
    ("invoice-file-missing", S, FN, 2, up("c", 0, file=None)),
    ("payment-proof-missing", S, FN, 2, up("c", 0, payment=None)),
    ("payment-file-missing", S, FN, 2, up("c", 0, payment={"ref": "1", "date": "2026-06-12"})),
    ("stated-total", S, FN, 2, up("d", stated_total="50125.01")),
    ("deposits-went-down", S, FN, 2, up("d", deposits="8999.99")),
    ("lender-balance-missing", R, FN, 2, pop("d", "lender_balance")),
    ("lender-balance-missing", S, HD, 1, many(pop("d", "lender_balance"), up("acct", opening_balance="1000.00"), up("d", deposits="900000.00"))),
    ("lender-balance-no-file", R, FN, 2, pop("d", "lender_balance_file")),
    ("balance-does-not-tie", S, FN, 2, up("d", deposits="900000.00")),
    ("item-over-budget", S, FN, 2, up("c", 2, code="R3", quantity=1, unit_price="82051.00", amount="82051.00")),
    ("reserve-short", S, HD, 1, up("acct", opening_balance="1000.00")),
    ("below-minimum-balance", S, FN, 2, up("acct", opening_balance="210000.00", minimum_balance="169641.11")),
    ("hud-target-balance", R, HD, 1, up("p", units=127)),
    ("hud-target-balance", R, HD, 1, up("p", initial_monthly_deposit="881.00")),
    ("hud-target-unknown", R, HD, 1, pop("p", "initial_monthly_deposit")),
    ("hud-inspection", R, HD, 1, up("acct", opening_balance="100000.00")),
    ("hud-bids", R, HD, 1, up("c", 0, quantity=40, amount="28680.00")),
    ("below-minimum", R, FN, 2, up("acct", minimum_request="50125.01")),
    # found by the beta testers
    ("budget-stated-total", S, CL, 2, up("p", budget_stated_total="900100.00")),
    ("retainage-not-held", S, CL, 2, new_cost(**small)),
    ("retainage-not-held", S, CL, 2, new_cost(**small, retainage="10.00")),
    ("retainage-not-held", R, CL, 2, new_cost(**small, no_retainage_reason="material only")),
    ("retainage-rate-missing", S, CL, 2, many(next_draw(lambda d: d["costs"].append(dict(d["costs"][0], **small, invoice="P-1"))), pop("p", "retainage_required"))),
    ("insurance-date-missing", R, CL, 2, lambda f: f.p["contractor"].pop("coi_expires", None) or [v.pop("coi_expires", None) for v in f.p["vendors"]] or new_cost(vendor="Example Design Studio", code="100", amount="5.00")(f)),
    ("short-funded", R, CL, 2, next_draw(lambda d: d.update(last_draw_paid={"loan_paid": "170000.00", "reason": "inspector cut the roof line"}))),
    ("equity-proof", R, CL, 2, lambda f: None),
    ("before-the-loan", S, FN, 2, up("p", loan_date="2026-06-20")),
    ("before-the-loan", R, FN, 2, many(up("p", loan_date="2026-06-20"), lambda f: [x.update(approval="servicer email of 2026-07-01") for x in f.c])),
    ("loan-date-missing", R, FN, 2, pop("p", "loan_date")),
    ("maybe-routine", R, FN, 2, up("c", 0, description="Gutter cleaning and landscape work")),
    ("narrative-missing", R, HD, 1, pop("p", "narrative")),
    ("paper-is-estimate", R, CL, 2, pdf("D-102.pdf", "Example Design Studio ESTIMATE number D-102", "dated 2026-02-20 total 6,500.00 for design work")),
    ("other-property", R, CL, 2, pdf("D-102.pdf", "Example Design Studio invoice number D-102", "Job site: 4410 Other Street, Elsewhere", "dated 2026-02-20 total due 6,500.00 for work")),
    ("payment-file-differs", S, FN, 2, pdf("paid_RF-88.pdf", "Sample Bank payment record", "Paid to Somebody Else Inc on 2026-06-25", "Amount 12.34 cleared")),
    ("payment-file-differs", R, FN, 2, pdf("paid_RF-88.pdf", "Sample Bank payment record", "Paid to Example Roofing Co invoice RF-88 on 2026-06-25", "Amount 12.34 cleared")),
    ("balance-not-on-statement", S, FN, 2, lambda f: pdf(f.d["lender_balance_file"], "Sample Bank reserve account statement", "Balance on 2026-06-30 is 1.00 dollars")(f)),
    ("starting-point", R, CL, 2, begin()),
    ("starting-point-ties", S, CL, 2, begin(equity="167999.00")),
    ("invoice-drawn-before", S, CL, 2, many(begin(), up("c", 1, invoice="D-101"))),
    ("invoice-drawn-before", S, CL, 2, many(begin(), up("c", 1, invoice="INV D101", amount="6400.00"))),
    ("lender-form-not-filled", S, CL, 2, spoil("form")),
    ("lender-form-not-filled", S, CL, 2, spoil("map", cells={"Request!B8": "{no.such.name}"})),
    ("lender-form-not-filled", S, CL, 2, spoil("map", cells={"Request!B10": "Jane Sample"})),
    # found by the outside audit. More of them are in test_audit.py
    ("negative-retainage", S, CL, 2, lambda f: ([x.update(retainage_work=0, retainage_stored=0) for x in f.a["lines"]], f.a["lines"].append({"id": "CO3", "description": "deduct", "scheduled": "-10000.00", "previous": "0", "this_period": "-10000.00", "stored": "0", "change_order": True, "retainage_work": 5}), f.a["change_orders"].append({"number": 3, "description": "deduct", "amount": "-10000.00", "status": "approved", "approved_by": "O", "date": "2026-02-11"}))),
    ("cleared-before-paid", S, FN, 2, lambda f: f.c[0]["payment"].update(date="2026-06-12", cleared="2026-06-02")),
    ("waiver-listed-twice", S, CL, 2, lambda f: f.d["waivers"].append(dict(f.d["waivers"][0]))),
    ("paper-too-long", R, CL, 2, lambda f: long_pdf(f.files / "D-102.pdf", "Example Design Studio invoice D-102 total 6,500.00 for design work")),
    ("lender-form-typed", R, CL, 2, spoil("map", cells={"Request!B8": "12000.00"})),
]


def third(f, amount):
    """Close application 2, then change its approved change order on application 3."""
    Job(f.dir, 2).close(); three = f.dir / "draws/03"; three.mkdir(); a = json.loads(json.dumps(f.a))
    a.update(number=3, period_to="2026-03-31", previous_certificates="339150.00"); a["change_orders"][0]["amount"] = amount
    for x in a["lines"]: x["previous"], x["this_period"] = f"{float(x['previous']) + float(x['this_period']):.2f}", "0.00"
    (three / "draw.json").write_text('{"number": 3}'); f.n, f.go, f.a, f.d = 3, 3, a, {"number": 3}


def edit_record(f, **k):
    """A history that skips a number. The record is sealed again, as a careless hand edit would not be."""
    from owner import _digest
    p = f.dir / "draws/01/closed.json"; r = json.loads(p.read_text()); r.update(k or {"number": 5}); r["sha256"] = _digest(r); p.write_text(json.dumps(r))


# These rules need a machine without LibreOffice, a wrong workbook, or a history that Job will not load. Each is tested where named.
ELSEWHERE = {"excel-not-checked": "test_package", "excel-does-not-match": "test_package", "history-gap": "test_owner", "lender-form-not-checked": "test_package"}


class Rules(unittest.TestCase):
    clean = {}

    def job(self, example, n, fault=None):
        t = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, t); home(t / "home")
        p = shutil.copytree(ROOT / "examples" / example, t / "p", ignore=shutil.ignore_patterns("out", "out_new", "out_previous")); f = Files(p, n); f.go = n
        if fault:
            fault(f); f.save()
        return {(x["rule"], x["level"]) for x in Job(p, f.go).findings}

    def test_each_rule_catches_its_fault(self):
        for rule, level, example, n, fault in CASES:
            with self.subTest(rule=rule, level=level, example=example):
                if (example, n) not in self.clean:
                    self.clean[example, n] = self.job(example, n)
                if (rule, example) not in {("item-needs-lender-ok", FN), ("equity-proof", CL)}:
                    self.assertNotIn((rule, level), self.clean[example, n], "the clean example already shows it")
                self.assertIn((rule, level), self.job(example, n, fault))

    def test_no_rule_is_without_a_case(self):
        found = set()
        for f in SCRIPTS.glob("*.py"):
            for node in ast.walk(ast.parse(f.read_text())):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "add" and len(node.args) == 3:
                    self.assertIsInstance(node.args[1], ast.Constant, f"{f.name}:{node.lineno}: write the rule name in the call")
                    found.add(node.args[1].value)
                if isinstance(node, ast.Dict):
                    found |= {v.value for k, v in zip(node.keys, node.values) if getattr(k, "value", "") == "rule" and isinstance(v, ast.Constant) and v.value}
        self.assertGreater(len(found), 90)
        self.assertEqual(found - {c[0] for c in CASES} - set(ELSEWHERE), set(), "these rules have no known-bad case")
        self.assertEqual({c[0] for c in CASES} - found, set(), "these cases name a rule that does not exist")
        for rule, where in ELSEWHERE.items():
            tested = [x for x in (ROOT / f"tests/{where}.py").read_text().splitlines() if rule in x and not x.strip().startswith("#") and re.search(r"assert(?!NotIn)|for fake, level, rule", x)]
            self.assertTrue(tested, f"no assertion in {where} names {rule}")


class Refused(unittest.TestCase):
    """Input that cannot be used stops the tool. Nothing is written."""
    def test_refused(self):
        old = lambda name, fn: lambda f: (f.dir / "draws/01" / name).write_text(json.dumps(fn(json.loads((f.dir / "draws/01" / name).read_text()))))
        cases = [("not a", CL, up("p", property={"state": "ZZ"}), "state"), ("words", HD, up("p", property={"state": "Ohio??"}), "state"), ("small letters", CL, up("p", property={"state": "tn"}), "state"),
                 ("closed pay app edited", CL, old("pay_app.json", lambda d: {**d, "previous_certificates": "1"}), "pay_app.json"), ("closed draw edited", CL, old("draw.json", lambda d: {**d, "note": "x"}), "draw.json"),
                 ("closed file replaced", CL, lambda f: shutil.copy(f.files / "D-102.pdf", f.dir / "draws/01/files/D-101.pdf"), "D-101.pdf"),
                 ("closed pay app removed", CL, lambda f: (f.dir / "draws/01/pay_app.json").unlink(), "pay_app.json"),
                 ("text for yes", CL, up("w", 0, signed="no"), "true or false"), ("text for equity first", CL, up("loan", equity_first="false"), "true or false"),
                 ("bids as names", HD, up("c", 1, bids=["nope", "nope", "nope"]), "curly brackets"), ("negative equity", CL, up("loan", equity="-1"), "less than zero"),
                 ("negative deposits", FN, up("d", deposits="-1"), "less than zero"), ("NaN", CL, up("c", 0, amount="NaN"), "finite"), ("bad date", CL, up("a", period_to="2026-2-28"), "date"),
                 ("field that is not read", CL, up("l", 0, retainage=0), "retainage_work or retainage_stored"), ("misspelled field", CL, up("loan", minimum_drew="1"), "minimum_draw"), ("reserve field on a cost", CL, up("c", 0, location="x"), "does not know"),
                 ("reserve field on a loan", CL, up("p", loan_balance="1"), "type of job"), ("loan field on a reserve", HD, up("p", budget=[]), "type of job"), ("quoted final", CL, up("v", 0, final="false"), "true or false"), ("quoted new money", CL, lambda f: f.p["budget_changes"][0].update(new_money="false"), "true or false"),
                 ("comma quantity", FN, up("c", 0, quantity="1,000"), "number"), ("word quantity", FN, up("c", 0, quantity="two"), "number"), ("bare retainage", CL, up("a", retainage=5), "curly"),
                 ("bare property", CL, up("p", property="TN"), "curly"), ("bare contractor", CL, up("p", contractor="name"), "curly"), ("bare form", CL, up("d", forms={"HUD-92403": "x"}), "curly"), ("bare list", CL, up("d", costs={}), "square"),
                 ("control character", CL, up("c", 1, invoice="D\x0b102"), "printed"), ("old name still in use", CL, lambda f: f.p["vendors"][0].update(formerly=[f.p["vendors"][1]["name"]]), "name in use"), ("very long name", CL, up("p", name="x" * 5000), "characters"), ("half a character", CL, up("p", borrower="a\ud800"), "printed"), ("endless amount", CL, up("c", 0, amount="1e999990"), "too large"),
                 ("half a unit", HD, up("p", units="60.5"), "whole number"),
                 ("outside the folder", CL, up("c", 1, file="../../../project.json"), "inside")]
        for name, example, fault, says in cases:
            with self.subTest(name):
                with self.assertRaisesRegex(DrawError, says): Rules.job(self, example, 1 if example == HD else 2, fault)
    def test_a_number_with_no_end_does_not_hang(self):
        from schema import leaf
        with self.assertRaisesRegex(DrawError, "whole number"): leaf("i", Decimal("1e999999999"), "number")
    def test_right_paper_is_not_stopped(self):
        """Dot leaders, plain totals, invoice numbers made of dates, and a renamed vendor that is declared."""
        from evidence import dates, largest
        from owner import invoice_key
        from waivers import FORMS, form_text
        self.assertEqual(largest("Total due................6,500.00 and $500.00"), 650000)
        for a, b in (("2026-01-11", "2026-11-01"), ("1-012", "11-02")): self.assertNotEqual(invoice_key(a), invoice_key(b))
        self.assertEqual({invoice_key(x) for x in ("D-101", "d 101", "D-0101", "D101")}, {"d-101"})
        self.assertEqual(dates("2026-02-28 then 2/8/26 then February 3rd, 2026"), ["2026-02-28", "2026-02-08", "2026-02-03"])
        for name, fault in (("dots", pdf("D-102.pdf", "Example Design Studio invoice number D-102", "Total due................6,500.00 late fee $500.00")), ("plain", pdf("D-102.pdf", "Example Design Studio invoice number D-102", "Total due 6500 for work on 1,200 sq ft")), ("renamed", many(rename(True), lambda f: [w.update(vendor="Example Design Studio LLC") for w in f.d["waivers"] if w["vendor"] == "Example Design Studio"]))):
            with self.subTest(name): self.assertEqual([x for x in Rules.job(self, CL, 2, fault) if x[1] == "STOP"], [])
        import re
        for f in FORMS.glob("*.txt"):
            said = re.search(r"(?i)\b(?:un)?conditional", form_text(f.stem)); kind = "unconditional" if "unconditional" in f.stem else "conditional" if "conditional" in f.stem else None
            with self.subTest(form=f.stem):
                if said and kind: self.assertEqual(said[0].lower(), kind, "a signed copy of this form would be stopped")
    def test_notes_are_allowed(self):
        Rules.job(self, CL, 2, many(up("p", note="x", _mine={"a": 1}), up("c", 0, notes=["any"])))
    def test_a_replaced_record_breaks_the_chain(self):
        def swap(f):
            two = Job(f.dir, 2); two.close(); one = f.dir / "draws/01"
            d = json.loads((one / "draw.json").read_text()); d["costs"][1]["amount"] = "6000.00"; d["waivers"][1]["amount"] = "6000.00"
            (one / "closed.json").unlink(); (one / "draw.json").write_text(json.dumps(d)); Job(f.dir, 1).close()
        with self.assertRaisesRegex(DrawError, "replaced later"): Rules.job(self, CL, 2, swap)


if __name__ == "__main__": unittest.main()
