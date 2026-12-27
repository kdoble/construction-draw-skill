import copy, unittest
import helpers
from engine import DrawError
from reserve import build_reserve, freeze_reserve
from state_rules import check_retainage
from engine import build_pay_app

P = {"program": "fannie", "loan_date": "2025-01-01", "kind": "replacement_reserve", "loan_balance": "8400000", "units": 100, "reserve": {"opening_balance": "50000", "minimum_balance": "10000", "minimum_request": "1000"},
     "items": [{"code": "R1", "description": "Roof", "budget": "40000"}], "vendors": [{"name": "Example Roofing", "w9": True}]}
L = {"code": "R1", "description": "Roof", "location": "A", "quantity": 2, "unit_price": "10000", "labor": "6000", "amount": "26000", "vendor": "Example Roofing", "invoice": "1", "invoice_date": "2026-01-10",
     "completed": "2026-01-20", "file": "1.pdf", "photo": "1.png", "payment": {"ref": "9", "date": "2026-01-25", "file": "p.pdf"}}
W = {"vendor": "Example Roofing", "kind": "unconditional", "for": "current", "amount": "26000", "through": "2026-02-01", "signed": True, "file": "w.pdf"}
D = {"number": 1, "date": "2026-02-01", "deposits": "1000", "interest": "10.50", "lender_balance": "51010.50", "lender_balance_file": "s.pdf", "lines": [L], "waivers": [W]}

def run(program=None, line=None, project=None, data=None, history=()):
    p, d = copy.deepcopy(P), copy.deepcopy(D)
    if program: p["program"] = program
    p.update(project or {}); d["lines"][0].update(line or {}); d.update(data or {})
    x = build_reserve(p, d, list(history)); return x, {(f["level"], f["rule"]) for f in x.findings}

class Reserve(unittest.TestCase):
    def test_good(self):
        x, f = run(); self.assertEqual((x.total, x.available, x.closing, f), (2600000, 5101050, 2501050, set()))
    def test_threshold_is_lesser_of_25000_and_one_percent(self):
        self.assertEqual(run()[0].threshold, 2500000); self.assertEqual(run(project={"loan_balance": "900000"})[0].threshold, 900000)
    def test_bad(self):
        cases = [("line-math", dict(line={"amount": "26000.01"})), ("routine-maintenance", dict(line={"routine": True})), ("location-missing", dict(line={"location": ""})),
                 ("work-not-complete", dict(line={"completed": None})), ("work-not-complete", dict(line={"advance": True})), ("item-not-in-schedule", dict(line={"code": "ZZ"})),
                 ("invoice-file-missing", dict(line={"file": None})), ("payment-proof-missing", dict(line={"payment": None})), ("vendor-not-set-up", dict(line={"vendor": "Nobody"})),
                 ("waiver-missing", dict(data={"waivers": []})), ("stated-total", dict(data={"stated_total": "1"})), ("balance-does-not-tie", dict(data={"lender_balance": "51010.49"})),
                 ("number-sequence", dict(data={"number": 2})), ("hud-three-bids", dict(program="hud", line={"advance": True, "bids": [{"vendor": v, "amount": "26000", "file": v} for v in ("Example Roofing", "b")]}))]
        for rule, k in cases:
            with self.subTest(rule): self.assertIn(("STOP", rule), run(**k)[1])
    def test_overdraw_blocks(self):
        x, f = run(project={"reserve": {"opening_balance": "20000"}}, data={"lender_balance": "21010.50"}); self.assertEqual((x.closing, f), (-498950, {("STOP", "reserve-short")}))
    def test_freddie_needs_approval_not_only_a_reason(self):
        self.assertIn(("STOP", "item-not-in-schedule"), run(program="freddie", line={"code": "ZZ", "why": "broke"})[1])
    def test_second_request_same_invoice(self):
        h = freeze_reserve(run()[0]); f = run(data={"number": 2, "date": "2026-03-01"}, history=[h])[1]; self.assertIn(("STOP", "invoice-drawn-before"), f)
        self.assertIn(("REVIEW", "hud-quarterly"), run(program="hud", data={"number": 2, "date": "2026-03-01"}, history=[h])[1])
        h["total"] += 1
        with self.assertRaises(DrawError): run(data={"number": 2, "date": "2026-03-01"}, history=[h])

class Retainage(unittest.TestCase):
    def app(self, pct, amt="600000"):
        return build_pay_app({"number": 1, "period_to": "2026-01-31", "original_contract": amt, "previous_certificates": "0", "retainage": {"work": pct, "stored": pct},
                              "lines": [{"id": "1", "description": "x", "scheduled": amt, "previous": "0", "this_period": "100000", "stored": "0"}]}, None)
    def rules(self, st, pct, amt="600000", **c): return [f["rule"] for f in check_retainage({"property": {"state": st}, "contractor": c, "retainage_required": {"work": pct, "stored": pct}},self.app(pct, amt))[0]]
    def test_caps(self):
        self.assertIn("retainage-over-cap", self.rules("CA", 10)); self.assertEqual(self.rules("CA", 5), []); self.assertIn("retainage-cap-not-checked", self.rules("OH", 10)); self.assertIn("texas-reserved-funds", self.rules("TX", 5))
    def test_tennessee_escrow(self):
        self.assertIn("tennessee-escrow", self.rules("TN", 5)); self.assertEqual(self.rules("TN", 5, "499999.99"), [])
        self.assertIn("tennessee-escrow-short", self.rules("TN", 5, retainage_escrow={"bank": "B", "deposited": "4999.99"})); self.assertEqual(self.rules("TN", 5, retainage_escrow={"bank": "B", "deposited": "5000"}), [])

if __name__ == "__main__": unittest.main()
