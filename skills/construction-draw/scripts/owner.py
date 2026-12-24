"""Owner level lender draw: budget, costs, waivers, sources and the checks.

Input is plain data (see references/data-format.md). Money is integer cents.
STOP blocks the package. REVIEW needs a person to look.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from engine import DrawError, cents, money

CATEGORIES = ("hard", "soft", "contingency", "reserve")
BASES = ("invoiced", "paid", "cleared")


def key(text) -> str:
    """Compare names and invoice numbers without case, spaces or punctuation."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def day(value, where) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise DrawError(f"{where}: {value!r} is not a YYYY-MM-DD date") from None


@dataclass
class BudgetLine:
    code: str
    description: str
    category: str
    original: int
    changes: int = 0
    previous: int = 0
    this_draw: int = 0

    @property
    def revised(self): return self.original + self.changes
    @property
    def drawn(self): return self.previous + self.this_draw
    @property
    def balance(self): return self.revised - self.drawn


@dataclass
class Draw:
    number: int
    period_from: str
    period_to: str
    basis: str
    budget: list[BudgetLine]
    costs: list[dict]
    equity: int
    equity_previous: int
    loan: int
    loan_previous: int
    equity_first: bool
    findings: list[dict] = field(default_factory=list)
    waivers_required: list[dict] = field(default_factory=list)
    waivers: list[dict] = field(default_factory=list)

    @property
    def total(self): return sum(c["cents"] for c in self.costs)
    @property
    def revised_budget(self): return sum(b.revised for b in self.budget)
    @property
    def balance_to_fund(self): return sum(b.balance for b in self.budget)
    @property
    def equity_this_draw(self):
        if not self.equity_first:
            return 0
        return max(0, min(self.total, self.equity - self.equity_previous))
    @property
    def loan_this_draw(self): return self.total - self.equity_this_draw
    @property
    def sources_left(self):
        return (self.equity + self.loan - self.equity_previous - self.loan_previous - self.total)
    @property
    def ok(self): return not any(f["level"] == "STOP" for f in self.findings)


def build_draw(project: dict, data: dict, history: list[dict], pay_app=None) -> Draw:
    """history is the list of frozen earlier draws, oldest first."""
    findings = []

    def add(level, rule, text):
        findings.append({"level": level, "rule": rule, "text": text})

    # Budget and approved moves
    lines = {}
    for b in project["budget"]:
        code = str(b["code"])
        if code in lines:
            raise DrawError(f"budget {code}: code is used twice")
        if b.get("category") not in CATEGORIES:
            raise DrawError(f"budget {code}: category must be one of {', '.join(CATEGORIES)}")
        lines[code] = BudgetLine(code, b.get("description", ""), b["category"], cents(b["original"], f"budget {code}"))
    for i, m in enumerate(project.get("budget_changes", []), 1):
        amount = cents(m["amount"], f"budget change {i}")
        if not m.get("approved_by") or not m.get("date"):
            add("STOP", "budget-change-unapproved", f"Budget change {i} for {money(amount)} has no approver or date. It is not counted.")
            continue
        for side, sign in (("from", -1), ("to", 1)):
            code = m.get(side)
            if code is None and side == "from" and m.get("new_money"):
                continue
            if str(code) not in lines:
                raise DrawError(f"budget change {i}: {side} code {code!r} is not in the budget")
            lines[str(code)].changes += sign * amount

    # Earlier draws
    seen_invoices, last = {}, None
    for h in history:
        verify_frozen(h)
        if last is not None and h["number"] != last["number"] + 1:
            add("STOP", "history-gap", f"Draw {h['number']} follows draw {last['number']} in the history.")
        last = h
        for c in h["costs"]:
            if c["code"] not in lines:
                raise DrawError(f"draw {h['number']}: code {c['code']} is not in the budget")
            lines[c["code"]].previous += c["cents"]
            if c.get("invoice"):
                seen_invoices.setdefault((key(c["vendor"]), key(c["invoice"])), []).append((h["number"], c["cents"]))
    number = int(data["number"])
    expected = last["number"] + 1 if last else 1
    if number != expected:
        add("STOP", "number-sequence", f"This is draw {number}. The history says it must be draw {expected}.")

    start, end = day(data["period_from"], "period_from"), day(data["period_to"], "period_to")
    if start > end:
        raise DrawError("period_from is after period_to")
    basis = data.get("basis")
    if basis not in BASES:
        raise DrawError(f"basis must be one of {', '.join(BASES)}")
    vendors = {key(v["name"]): v for v in project.get("vendors", [])}

    # Costs in this draw
    costs, inside, by_vendor = [], defaultdict(list), defaultdict(int)
    for i, raw in enumerate(data["costs"], 1):
        c = dict(raw)
        where = f"cost {i} ({c.get('vendor', 'no vendor')})"
        c["cents"], c["code"] = cents(c.get("amount"), where), str(c.get("code"))
        costs.append(c)
        if c["code"] not in lines:
            add("STOP", "unknown-code", f"{where} uses budget code {c['code']}, which is not in the budget.")
        else:
            lines[c["code"]].this_draw += c["cents"]
        vk = key(c.get("vendor"))
        by_vendor[vk] += c["cents"]
        vendor = vendors.get(vk)
        if vendor is None:
            add("STOP", "vendor-not-set-up", f"{where} is not in the vendor list, so its lien rights are unknown.")
        else:
            if not vendor.get("w9"):
                add("REVIEW", "w9-missing", f"No W-9 on file for {vendor['name']}.")
            if vendor.get("coi_expires") and day(vendor["coi_expires"], f"{vendor['name']} coi_expires") < end:
                add("REVIEW", "insurance-expired", f"Insurance for {vendor['name']} ended {vendor['coi_expires']}.")
            if vendor.get("related_party"):
                add("REVIEW", "related-party", f"{vendor['name']} is a related party. Tell the lender.")
        if not c.get("invoice"):
            add("STOP", "invoice-number-missing", f"{where} for {money(c['cents'])} has no invoice number.")
        if not c.get("file"):
            add("STOP", "invoice-file-missing", f"{where} for {money(c['cents'])} has no invoice file.")
        if c.get("invoice"):
            ik = (vk, key(c["invoice"]))
            for when, amount in seen_invoices.get(ik, []):
                if amount == c["cents"] and not c.get("repeat_reason"):
                    add("STOP", "invoice-drawn-before", f"{where} invoice {c['invoice']} for {money(amount)} was in draw {when}.")
                else:
                    add("REVIEW", "invoice-part-billed", f"{where} invoice {c['invoice']} also had {money(amount)} in draw {when}.")
            inside[ik + (c["code"], c["cents"])].append(i)
        d = day(c.get("invoice_date"), f"{where} invoice_date")
        if d > end:
            add("STOP", "invoice-after-period", f"{where} is dated {d}, after the period ends {end}.")
        elif (start - d).days > 90:
            add("REVIEW", "invoice-old", f"{where} is dated {d}, more than 90 days before this period. Check the year.")
        pay = c.get("payment") or {}
        if basis != "invoiced" and not (pay.get("ref") and pay.get("date")):
            add("STOP", "payment-proof-missing", f"{where} has no payment reference and date. This lender funds {basis} costs.")
        if basis == "cleared" and not pay.get("cleared"):
            add("STOP", "payment-not-cleared", f"{where} has not cleared the bank.")
    for (vk, inv, code, amount), rows in inside.items():
        if len(rows) > 1:
            add("STOP", "invoice-twice-in-draw", f"Costs {', '.join(map(str, rows))} are the same invoice, code and amount ({money(amount)}).")
    if pay_app is not None:
        gc = sum(c["cents"] for c in costs if c.get("pay_app"))
        if gc != pay_app.payment_due:
            add("STOP", "pay-app-ties", f"Pay app costs are {money(gc)}. The pay application is due {money(pay_app.payment_due)}.")
        if not pay_app.ok:
            add("STOP", "pay-app-blocked", "The contractor's pay application has open STOP items.")

    loan = project["loan"]
    equity = cents(loan.get("equity", 0), "loan.equity")
    draw = Draw(number, str(start), str(end), basis, list(lines.values()), costs, equity,
                sum(h["equity"] for h in history), cents(loan["amount"], "loan.amount"),
                sum(h["loan"] for h in history), bool(loan.get("equity_first")), findings)

    # Totals and balance
    if "stated_total" in data and cents(data["stated_total"], "stated_total") != draw.total:
        add("STOP", "stated-total", f"The stated total is {money(cents(data['stated_total']))}. The costs add to {money(draw.total)}.")
    for b in draw.budget:
        if b.balance < 0:
            add("STOP", "line-over-budget", f"Budget line {b.code} {b.description} is over by {money(-b.balance)}. Get a budget change approved.")
    need = draw.balance_to_fund
    if project.get("cost_to_complete") is not None:
        need = cents(project["cost_to_complete"], "cost_to_complete")
    if draw.sources_left < need:
        add("STOP", "loan-out-of-balance", f"Funds left are {money(draw.sources_left)}. Cost to finish is {money(need)}. Short {money(need - draw.sources_left)}.")
    if draw.loan_this_draw + draw.loan_previous > draw.loan:
        add("STOP", "loan-exceeded", "This draw takes the loan past its full amount.")
    if loan.get("minimum_draw") and draw.total < cents(loan["minimum_draw"], "loan.minimum_draw"):
        add("REVIEW", "below-minimum", f"The draw is {money(draw.total)}, under the lender minimum.")

    draw.waivers_required = required_waivers(vendors, by_vendor, basis, end, last)
    draw.waivers = data.get("waivers", [])
    check_waivers(add, draw.waivers_required, draw.waivers)
    return draw


def required_waivers(vendors, by_vendor, basis, end, last) -> list[dict]:
    """Current costs: conditional if unpaid, unconditional if paid.
    The last draw: unconditional for what it paid, when it was only invoiced."""
    out = []

    def need(vk, kind, amount, through, label):
        v = vendors.get(vk)
        if v and v.get("lien_rights") is not False and amount > 0:
            out.append({"vendor": v["name"], "kind": kind, "for": label, "cents": amount, "through": str(through)})

    for vk, amount in by_vendor.items():
        need(vk, "conditional" if basis == "invoiced" else "unconditional", amount, end, "current")
    if last and last["basis"] == "invoiced":
        earlier = defaultdict(int)
        for c in last["costs"]:
            earlier[key(c["vendor"])] += c["cents"]
        for vk, amount in earlier.items():
            need(vk, "unconditional", amount, last["period_to"], "previous")
    return out


def check_waivers(add, required, waivers):
    for r in required:
        name = f"{r['vendor']}, {r['kind']} waiver, {r['for']} draw"
        match = [w for w in waivers if key(w["vendor"]) == key(r["vendor"])
                 and w.get("kind") == r["kind"] and w.get("for") == r["for"]]
        if not match:
            add("STOP", "waiver-missing", f"{name}: missing. Amount {money(r['cents'])}.")
            continue
        got = sum(cents(w["amount"], name) for w in match)
        if got != r["cents"]:
            add("STOP", "waiver-amount", f"{name}: says {money(got)}. It must say {money(r['cents'])}.")
        for w in match:
            if day(w.get("through"), f"{name} through") < day(r["through"], name):
                add("STOP", "waiver-date", f"{name}: runs through {w['through']}. The period ends {r['through']}.")
            if not w.get("signed"):
                add("STOP", "waiver-unsigned", f"{name}: not signed yet.")
            elif not w.get("file"):
                add("STOP", "waiver-file-missing", f"{name}: marked signed, but no signed file is listed.")


def _digest(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != "sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def freeze(draw: Draw) -> dict:
    """The record of a submitted draw. Later fixes go in the next draw."""
    if not draw.ok:
        raise DrawError("This draw has open STOP items. It cannot be frozen.")
    record = {"number": draw.number, "period_from": draw.period_from, "period_to": draw.period_to,
              "basis": draw.basis, "total": draw.total, "equity": draw.equity_this_draw, "loan": draw.loan_this_draw,
              "costs": [{k: c.get(k) for k in ("vendor", "invoice", "invoice_date", "code", "cents")} for c in draw.costs]}
    record["sha256"] = _digest(record)
    return record


def verify_frozen(record: dict) -> None:
    if record.get("sha256") != _digest(record):
        raise DrawError(f"draw {record.get('number')}: the frozen record was changed after it was submitted")
    if sum(c["cents"] for c in record["costs"]) != record["total"]:
        raise DrawError(f"draw {record.get('number')}: costs do not add to its total")
