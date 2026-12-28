import copy, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "skills/construction-draw/scripts"))
from engine import DrawError, build_pay_app, cents, money, rate

A1 = {"number": 1, "period_to": "2026-01-31", "original_contract": "100000.00", "previous_certificates": 0,
      "retainage": {"work": 10, "stored": 5}, "lines": [
      {"id": "1", "scheduled": "60000", "previous": 0, "this_period": "20000", "stored": "4000"},
      {"id": "2", "scheduled": "40000", "previous": 0, "this_period": "10000.05", "stored": 0}]}
# By hand: G = 34,000.05. Retainage = 2,000 + 200 + 1,000.01 (1000.005 rounds up) = 3,200.01. Due = 30,800.04.
A2 = {"number": 2, "period_to": "2026-02-28", "original_contract": "100000.00", "previous_certificates": "30800.04",
      "retainage": {"work": 10, "stored": 5},
      "change_orders": [{"number": 1, "amount": "5000", "status": "approved", "approved_by": "Owner", "date": "2026-02-01"},
                        {"number": 2, "amount": "9999", "status": "pending"}], "lines": [
      {"id": "1", "scheduled": "60000", "previous": "20000", "this_period": "14000", "stored": 0},
      {"id": "2", "scheduled": "40000", "previous": "10000.05", "this_period": "5000", "stored": 0},
      {"id": "CO1", "change_order": True, "scheduled": "5000", "previous": 0, "this_period": "5000", "stored": 0}]}
# By hand: G = 54,000.05. Retainage = 3,400 + 1,500.01 + 500 = 5,400.01. Earned 48,600.04. Due 17,800.00. Balance 56,399.96.

A1["lines"][0]["materials"] = dict(purchased=4000, installed=0, evidence="Receipt 1", verified_by="Inspector")
A2["lines"][0]["materials"] = dict(purchased=0, installed=4000, evidence="Site log 2", verified_by="Inspector")
A2["lines"][2]["description"] = A2["change_orders"][0]["description"] = "Roof deck"

def rules(app, level="STOP"):
    return {f["rule"] for f in app.findings if f["level"] == level}

class Golden(unittest.TestCase):
    def setUp(self):
        self.a1 = build_pay_app(A1)
    def test_first(self):
        a = self.a1
        self.assertEqual((a.completed_and_stored, a.retainage, a.payment_due), (3400005, 320001, 3080004))
        self.assertEqual(a.findings, [])
    def test_second(self):
        a = build_pay_app(A2, self.a1)
        self.assertEqual((a.contract_to_date, a.completed_and_stored, a.retainage, a.payment_due, a.balance_to_finish),
                         (10500000, 5400005, 540001, 1780000, 5639996))
        self.assertEqual(a.findings, [])

class Breaks(unittest.TestCase):
    """Each known-bad input must be caught by its own rule."""
    def bad(self, change, rule, level="STOP"):
        d = copy.deepcopy(A2); change(d)
        self.assertIn(rule, rules(build_pay_app(d, build_pay_app(A1)), level))
    def test_sov(self): self.bad(lambda d: d["lines"][0].update(scheduled="60001"), "sov-ties-to-contract")
    def test_pending_co(self): self.bad(lambda d: d["change_orders"][0].update(status="pending"), "sov-ties-to-contract")
    def test_co_flag(self): self.bad(lambda d: d["lines"][2].pop("change_order"), "original-lines-tie")
    def test_over(self): self.bad(lambda d: d["lines"][2].update(this_period="5000.01"), "line-overbilled")
    def test_prev_cert(self): self.bad(lambda d: d.update(previous_certificates="30800.03"), "previous-certificates")
    def test_prev_work(self): self.bad(lambda d: d["lines"][0].update(previous="19999"), "previous-work")
    def test_dropped(self): self.bad(lambda d: d["lines"].pop(1), "line-dropped")
    def test_sequence(self): self.bad(lambda d: d.update(number=3), "number-sequence")
    def test_period(self): self.bad(lambda d: d.update(period_to="2026-01-31"), "period-sequence")
    def test_new_history(self): self.bad(lambda d: d["lines"][2].update(previous="1"), "new-line-history")
    def test_stored(self): self.bad(lambda d: d["lines"][0].update(this_period="100"), "stored-vanished", "REVIEW")
    def test_no_prior(self): self.assertIn("prior-app-missing", rules(build_pay_app(A2)))

class Parsing(unittest.TestCase):
    def test_money(self):
        self.assertEqual(cents("$1,234.50"), 123450); self.assertEqual(cents("(5.00)"), -500)
        self.assertEqual(money(-123450), "(1,234.50)")
    def test_refuse(self):
        for v in (None, "", "NaN", "Infinity", "1.005", "abc", True):
            with self.subTest(v=v), self.assertRaises(DrawError): cents(v)
        for v in ("0.10", 101, -1, None):
            with self.subTest(v=v), self.assertRaises(DrawError): rate(v)

if __name__ == "__main__":
    unittest.main()
