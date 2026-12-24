import copy, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "skills/construction-draw/scripts"))
from engine import DrawError
from owner import _digest, build_draw, freeze

P = {"retainage_required": {"work": 0, "stored": 0}, "loan": {"amount": "80000", "equity": "20000", "equity_first": True, "minimum_draw": "1000"},
     "budget": [{"code": "100", "description": "Roof", "category": "hard", "original": "60000"},
                {"code": "200", "description": "Architect", "category": "soft", "original": "30000"},
                {"code": "900", "description": "Contingency", "category": "contingency", "original": "10000"}],
     "vendors": [{"name": "Example Roofing LLC", "w9": True, "coi_expires": "2027-01-01"}, {"name": "Sample Design Inc", "w9": True, "lien_rights": False}]}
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
        self.assertEqual({f["rule"] for f in d.findings}, {"equity-proof"})
    def test_second_crosses_equity(self):
        # Equity left 4,999.75, so the loan funds 7,000.25. Balance 100,000 - 27,000.25 = 72,999.75.
        d = build_draw(P, D2, [F1])
        self.assertEqual((d.equity_this_draw, d.loan_this_draw, d.balance_to_fund), (499975, 700025, 7299975))
        self.assertEqual({f["rule"] for f in d.findings}, {"equity-proof"})

    def test_paid_basis_waivers_ask_for_dollars_not_100_times_more(self):
        d = copy.deepcopy(D1); d["basis"] = "paid"
        for sent, want in ((None, 1000025), ("", 1000025), ("9000.25", 1000025)):
            for c in d["costs"]: c["payment"] = {"ref": "9", "date": "2026-01-25", "file": "p.pdf"}
            if sent is not None: d["costs"][0]["payment"]["amount"] = sent
            with self.subTest(sent): self.assertEqual([r["cents"] for r in build_draw(P, d, []).waivers_required], [want])
    def test_a_payment_must_cover_what_is_asked(self):
        def go(pays, amounts):
            d = {**D1, "basis": "paid", "waivers": [], "costs": [{**cost("Example Roofing LLC", f"R-{n}", "2026-01-20", "100", a), "payment": {"ref": "9", "date": "2026-01-25", "file": "p.pdf", **({"amount": p} if p else {})}} for n, (a, p) in enumerate(zip(amounts, pays), 1)]}; d.pop("stated_total")
            x = build_draw(P, d, []); return {f["rule"] for f in x.findings} & {"payment-short", "payment-larger"}, x.waivers_required[0]["cents"]
        two = ("10000", "5000")
        for pays, amounts, rule, waiver_for in ((["4000"], ["10000"], {"payment-short"}, 1000000), (["123456.70"], ["12345.67"], {"payment-larger"}, 1234567), (["15000", "15000"], two, set(), 1500000), (["10000", "5000"], two, set(), 1500000),
                                                (["15000", None], two, set(), 1500000), (["14000", "14000"], two, {"payment-short"}, 1500000), (["14000", None], two, {"payment-short"}, 1500000), ([None, None], two, set(), 1500000)):
            with self.subTest(pays): self.assertEqual(go(pays, amounts), (rule, waiver_for))
    def test_short_payment_after_a_starting_point_is_refused(self):
        F = {**F1, "costs": [{**c, "opening": True} for c in F1["costs"]]}; F.pop("sha256", None)
        from owner import seal
        with self.assertRaisesRegex(DrawError, "starting_point already holds"): build_draw(P, {**D2, "last_draw_paid": {"loan_paid": "0", "reason": "x"}}, [seal(F)])
    def test_money_that_never_came_is_conditional_on_a_paid_draw(self):
        A = "Example Roofing LLC"; h = [freeze(build_draw(P, {**D2, "number": 1, "waivers": [waiver("conditional", "current", "40000", "2026-02-28")], "costs": [cost(A, "R-2", "2026-02-20", "100", "40000")]}, []))]
        paid = {**cost(A, "R-3", "2026-03-15", "100", "1000"), "payment": {"ref": "9", "date": "2026-03-20", "file": "p.pdf"}}
        d = build_draw(P, {"number": 2, "period_from": "2026-03-01", "period_to": "2026-03-31", "basis": "paid", "waivers": [waiver("unconditional", "current", "1000", "2026-03-31")], "costs": [paid], "last_draw_paid": {"loan_paid": "17000", "reason": "cut", "ask_again": True, "vendor": A}}, h)
        self.assertEqual({(r["kind"], r["for"]): r["cents"] for r in d.waivers_required}, {("unconditional", "current"): 100000, ("conditional", "current"): 300000, ("unconditional", "previous"): 3700000})
        self.assertNotIn("waiver-too-early", {f["rule"] for f in d.findings})
    def test_two_companies_paid_short(self):
        P2 = {**P, "vendors": [P["vendors"][0], {"name": "Sample Design Inc", "w9": True}]}; A = "Example Roofing LLC"; B = "Sample Design Inc"
        a = {**D2, "number": 1, "waivers": [waiver("conditional", "current", "40000", "2026-02-28"), {**waiver("conditional", "current", "6500", "2026-02-28"), "vendor": B}], "costs": [cost(A, "R-2", "2026-02-20", "100", "40000"), cost(B, "A-2", "2026-02-20", "200", "6500")]}; h = [freeze(build_draw(P2, a, []))]  # 20,000 equity, 26,500 loan
        nxt = lambda **k: build_draw(P2, {"number": 2, "period_from": "2026-03-01", "period_to": "2026-03-31", "basis": "invoiced", "waivers": [], "costs": [cost(B, "A3", "2026-03-15", "200", "1000")], "last_draw_paid": {"loan_paid": "16500", "reason": "cut", "ask_again": True, **k}}, h)
        with self.assertRaisesRegex(DrawError, "only 6,500.00"): nxt(vendor=B)
        with self.assertRaisesRegex(DrawError, "must be the same"): nxt(split=[{"vendor": A, "amount": "1000"}])
        d = nxt(split=[{"vendor": A, "amount": "8000"}, {"vendor": B, "amount": "2000"}])
        self.assertEqual({(r["vendor"], r["for"]): r["cents"] for r in d.waivers_required}, {(A, "current"): 800000, (B, "current"): 300000, (A, "previous"): 3200000, (B, "previous"): 450000})
        self.assertEqual((d.requested, d.loan_previous), (1100000, 1650000))
    def third(self, history, **k):
        d = {"number": 3, "period_from": "2026-03-01", "period_to": "2026-03-31", "basis": "invoiced", "costs": [cost("Sample Design Inc", "A3", "2026-03-15", "200", "1000")], **k}; d["waivers"] = [*k.get("waivers", []), waiver("unconditional", "previous", "12000", "2026-02-28")]
        return build_draw(P, d, history)
    def test_the_lender_paid_less_and_the_borrower_covered_it(self):
        # Draw 2 asked the loan for 7,000.25. It paid 6,000.25. The borrower paid the other 1,000.00.
        F2 = freeze(build_draw(P, D2, [F1])); d = self.third([F1, F2], last_draw_paid={"loan_paid": "6000.25", "reason": "line cut"})
        self.assertEqual((d.total, d.requested, d.loan_this_draw, d.loan_previous, d.equity_previous), (100000, 100000, 100000, 600025, 2100000))
        self.assertEqual(d.above_equity, 100000); self.assertEqual(d.equity + d.loan + d.above_equity - d.equity_previous - d.loan_previous - d.requested, d.sources_left, "the sources table ties")
        F3 = freeze(d); four = {"number": 4, "period_from": "2026-04-01", "period_to": "2026-04-30", "basis": "invoiced", "costs": [cost("Sample Design Inc", "A4", "2026-04-15", "200", "1000")], "waivers": []}
        d = build_draw(P, four, [F1, F2, F3]); self.assertEqual((d.loan_previous, d.equity_previous), (700025, 2100000), "the gap is counted one time only")
    def test_the_lender_paid_less_and_the_draw_asks_again(self):
        F2 = freeze(build_draw(P, D2, [F1])); w = [waiver("conditional", "current", "1000", "2026-02-28")]
        d = self.third([F1, F2], waivers=w, last_draw_paid={"loan_paid": "6000.25", "reason": "line cut", "ask_again": True, "vendor": "Example Roofing LLC"})
        self.assertEqual((d.total, d.requested, d.loan_previous), (100000, 200000, 600025))
        for wrong in ({"loan_paid": "7000.26"}, {"loan_paid": "1", "ask_again": True, "vendor": "Nobody"}):
            with self.assertRaises(DrawError): self.third([F1, F2], last_draw_paid=wrong)
    def test_a_credit_in_the_same_draw(self):
        d2 = copy.deepcopy(D2); d2["costs"].append({**cost("Example Roofing LLC", "CR-2", "2026-02-25", "100", "-2000"), "credit_for": "R-2"}); d2["waivers"][0]["amount"] = "10000"
        d = build_draw(P, d2, [F1]); self.assertEqual(d.total, 1000000); self.assertEqual([f for f in d.findings if f["level"] == "STOP"], [])
    def test_owner_holds_retainage(self):
        p = {**P, "retainage_required": {"work": 10, "stored": 10}}; d2 = copy.deepcopy(D2); d2["costs"][0].update(amount="10800", retainage="1200"); d2["waivers"][0]["amount"] = "10800"
        d = build_draw(p, d2, [F1]); self.assertEqual((d.total, d.held), (1080000, 120000)); self.assertNotIn("retainage-not-held", {f["rule"] for f in d.findings})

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
    def test_history_gap(self):
        two = freeze(build_draw(P, D2, [F1])); two["number"] = 3; two["sha256"] = _digest(two)
        d = {**copy.deepcopy(D2), "number": 4, "period_from": "2026-03-01", "period_to": "2026-03-31"}; d["costs"][0]["invoice"] = "R-9"
        self.assertIn("history-gap", {f["rule"] for f in build_draw(P, d, [F1, two]).findings})
    def test_tampered_history(self):
        h = copy.deepcopy(F1); h["costs"][0]["cents"] += 1
        with self.assertRaises(DrawError): build_draw(P, D2, [h])
    def test_blocked_draw_cannot_freeze(self):
        d = copy.deepcopy(D2); d["waivers"] = []
        with self.assertRaises(DrawError): freeze(build_draw(P, d, [F1]))

if __name__ == "__main__":
    unittest.main()
