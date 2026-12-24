import copy, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "skills/construction-draw/scripts"))
from engine import DrawError
from owner import build_draw, freeze

P = {"loan": {"amount": "80000", "equity": "20000", "equity_first": True, "minimum_draw": "1000"},
     "budget": [{"code": "100", "description": "Roof", "category": "hard", "original": "60000"},
                {"code": "200", "description": "Architect", "category": "soft", "original": "30000"},
                {"code": "900", "description": "Contingency", "category": "contingency", "original": "10000"}],
     "vendors": [{"name": "Example Roofing LLC", "w9": True}, {"name": "Sample Design Inc", "w9": True, "lien_rights": False}]}
def cost(v, inv, d, code, amt): return {"vendor": v, "invoice": inv, "invoice_date": d, "code": code, "amount": amt, "file": inv + ".pdf"}
def waiver(kind, which, amt, through): return {"vendor": "Example Roofing LLC", "kind": kind, "for": which, "amount": amt, "through": through, "signed": True, "file": "w.pdf"}
D1 = {"number": 1, "period_from": "2026-01-01", "period_to": "2026-01-31", "basis": "invoiced", "stated_total": "15000.25",
      "costs": [cost("Example Roofing LLC", "R-1", "2026-01-20", "100", "10000.25"), cost("Sample Design Inc", "A1", "2026-01-15", "200", "5000")],
      "waivers": [waiver("conditional", "current", "10000.25", "2026-01-31")]}
D2 = {"number": 2, "period_from": "2026-02-01", "period_to": "2026-02-28", "basis": "invoiced",
      "costs": [cost("Example Roofing LLC", "R-2", "2026-02-20", "100", "12000")],
      "waivers": [waiver("conditional", "current", "12000", "2026-02-28"), waiver("unconditional", "previous", "10000.25", "2026-01-31")]}
F1 = freeze(build_draw(P, D1, []))

class Golden(unittest.TestCase):
    def test_first(self):
        d = build_draw(P, D1, [])
        self.assertEqual((d.total, d.equity_this_draw, d.loan_this_draw, d.balance_to_fund, d.sources_left), (1500025, 1500025, 0, 8499975, 8499975))
        self.assertEqual(d.findings, [])
    def test_second_crosses_equity(self):
        # Equity left 4,999.75, so the loan funds 7,000.25. Balance 100,000 - 27,000.25 = 72,999.75.
        d = build_draw(P, D2, [F1])
        self.assertEqual((d.equity_this_draw, d.loan_this_draw, d.balance_to_fund), (499975, 700025, 7299975))
        self.assertEqual(d.findings, [])

class Breaks(unittest.TestCase):
    def bad(self, rule, draw=lambda d: None, project=lambda p: None, level="STOP"):
        p, d = copy.deepcopy(P), copy.deepcopy(D2); project(p); draw(d)
        self.assertIn((level, rule), {(f["level"], f["rule"]) for f in build_draw(p, d, [F1]).findings})
    def test_short_sum(self): self.bad("stated-total", lambda d: d.update(stated_total="11000"))
    def test_repeat_invoice(self): self.bad("invoice-drawn-before", lambda d: d["costs"].append(cost("EXAMPLE ROOFING, LLC", "r 1", "2026-02-02", "100", "10000.25")))
    def test_twice(self): self.bad("invoice-twice-in-draw", lambda d: d["costs"].append(dict(d["costs"][0])))
    def test_no_invoice(self): self.bad("invoice-number-missing", lambda d: d["costs"][0].update(invoice=""))
    def test_no_file(self): self.bad("invoice-file-missing", lambda d: d["costs"][0].update(file=None))
    def test_code(self): self.bad("unknown-code", lambda d: d["costs"][0].update(code="101"))
    def test_vendor(self): self.bad("vendor-not-set-up", lambda d: d["costs"][0].update(vendor="Nobody"))
    def test_future(self): self.bad("invoice-after-period", lambda d: d["costs"][0].update(invoice_date="2026-03-01"))
    def test_wrong_year(self): self.bad("invoice-old", lambda d: d["costs"][0].update(invoice_date="2025-02-20"), level="REVIEW")
    def test_over(self): self.bad("line-over-budget", lambda d: d["costs"][0].update(amount="50000"))
    def test_balance(self): self.bad("loan-out-of-balance", project=lambda p: p.update(cost_to_complete="73000"))
    def test_unapproved(self): self.bad("budget-change-unapproved", project=lambda p: p.update(budget_changes=[{"from": "900", "to": "100", "amount": "5"}]))
    def test_sequence(self): self.bad("number-sequence", lambda d: d.update(number=4))
    def test_paid(self): self.bad("payment-proof-missing", lambda d: d.update(basis="paid"))
    def test_cleared(self): self.bad("payment-not-cleared", lambda d: (d.update(basis="cleared"), d["costs"][0].update(payment={"ref": "101", "date": "2026-02-25"})))
    def test_waiver_missing(self): self.bad("waiver-missing", lambda d: d["waivers"].pop(1))
    def test_waiver_wrong_kind(self): self.bad("waiver-missing", lambda d: d["waivers"][0].update(kind="unconditional"))
    def test_waiver_amount(self): self.bad("waiver-amount", lambda d: d["waivers"][0].update(amount="11999.99"))
    def test_waiver_date(self): self.bad("waiver-date", lambda d: d["waivers"][0].update(through="2026-02-27"))
    def test_waiver_unsigned(self): self.bad("waiver-unsigned", lambda d: d["waivers"][0].update(signed=False))
    def test_waiver_no_file(self): self.bad("waiver-file-missing", lambda d: d["waivers"][0].update(file=None))
    def test_tampered_history(self):
        h = copy.deepcopy(F1); h["costs"][0]["cents"] += 1
        with self.assertRaises(DrawError): build_draw(P, D2, [h])
    def test_blocked_draw_cannot_freeze(self):
        d = copy.deepcopy(D2); d["waivers"] = []
        with self.assertRaises(DrawError): freeze(build_draw(P, d, [F1]))

if __name__ == "__main__":
    unittest.main()
