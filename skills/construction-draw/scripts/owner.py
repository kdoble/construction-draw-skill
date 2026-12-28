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
from posixpath import normpath
from decimal import Decimal

from engine import DrawError, cents, day, flag, money, pct_of, period_end, rate, today

CATEGORIES = ("hard", "soft", "contingency", "reserve")
BASES = ("invoiced", "paid", "cleared")


def key(text) -> str:
    """Compare names and invoice numbers without case, spaces or punctuation."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def invoice_key(text) -> str:
    """D-101, d 101, D-0101 and Invoice No. D-101 are the same invoice. 1-012 and 11-02 are not."""
    parts = [g.lstrip("0") or "0" if g.isdigit() else g for g in re.findall(r"[0-9]+|[a-z]+", str(text or "").lower())]
    while len(parts) > 1 and parts[0] in ("inv", "invoice", "bill", "no", "num", "number", "nbr"):
        parts.pop(0)
    return "-".join(parts)


def last_number(k) -> str:
    """355 for ap-355. A part such as the 1 in 44-1 is too short to compare."""
    found = re.findall(r"[0-9]+", k)
    return found[-1] if found and len(found[-1]) > 2 else ""


def renamed(project) -> dict:
    """Old vendor names that the project file gives in formerly, each with the name used now."""
    people = [*(project.get("vendors") or []), project.get("contractor") or {}]
    out, active = {}, {key(v.get("name")): v.get("name") for v in people}
    for v in people:
        for old in v.get("formerly") or []:
            if key(old) in active:
                raise DrawError(f"{v.get('name')}: {old!r} is in formerly and is also a name in use. Remove the old entry, so that one vendor has one name")
            if out.setdefault(key(old), key(v.get("name"))) != key(v.get("name")):
                raise DrawError(f"{old!r} is in formerly for two vendors")
    return out


def vendor_gone(add, vendors, history, who):
    """A vendor that was paid stays in the list, or its waivers and repeat checks would stop."""
    gone = {who(c["vendor"]): (c["vendor"], h["number"]) for h in history for c in h["costs"] if not c.get("opening") and who(c.get("vendor")) not in vendors}
    for name, n in gone.values():
        add("STOP", "vendor-gone", f"{name} was paid in draw {n} and is no longer in the vendor list. Put it back. If the name changed, write the old name in formerly.")


def close_number(add, where, x, vk, seen):
    """A-101 and A-101R are often one bill that was sent twice. So are AP-355 and 355 for the same amount."""
    mine = invoice_key(x["invoice"])
    for (name, number), uses in list(seen.items()):
        if name == vk and number and mine and number != mine and (mine.startswith(number + "-") or number.startswith(mine + "-")
                or (last_number(mine) and last_number(mine) == last_number(number) and any(cents_ == x["cents"] for _, cents_ in uses))):
            add("REVIEW", "invoice-number-close", f"{where} invoice {x['invoice']} has almost the same number as an invoice from this vendor for {money(uses[0][1])} in {'this request' if uses[0][0] is None else f'draw {uses[0][0]}'}. Make sure that it is not the same bill, sent again.")
    seen.setdefault((vk, mine), []).append((None, x["cents"]))


def other_vendor(add, where, x, vk, seen):
    """The same number, date and amount under another vendor name is most often one invoice."""
    for name, when in seen.get((invoice_key(x["invoice"]), str(x.get("invoice_date")), x["cents"]), []):
        if name != vk:
            add("REVIEW", "invoice-other-vendor", f"{where} invoice {x['invoice']} has the same number, date and amount as an invoice from another vendor in {when}. Make sure that it is not the same invoice.")


def not_negative(value, where) -> int:
    amount = cents(value, where)
    if amount < 0:
        raise DrawError(f"{where}: {value!r} is less than zero")
    return amount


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
    uncounted: list[str] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)  # approved budget changes, for the lender to read
    short: int = 0       # what the lender did not pay of its part of the last draw
    carried: int = 0     # the part of that which this draw asks for again
    carry_vendor: str = ""
    carry_parts: list = field(default_factory=list)  # [vendor, cents], who was paid short
    still_owed: dict = field(default_factory=dict)  # vendor key: cents of that which the vendor never got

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
    def loan_this_draw(self): return self.total - self.equity_this_draw + self.carried
    @property
    def requested(self): return self.total + self.carried
    @property
    def held(self): return sum(c.get("held", 0) for c in self.costs)
    @property
    def above_equity(self):
        """Money that the borrower paid past its equity, for example when the lender paid a draw short."""
        return max(0, self.equity_previous - self.equity)
    @property
    def equity_left(self): return max(0, self.equity - self.equity_previous - self.equity_this_draw)
    @property
    def sources_left(self):
        return self.equity_left + self.loan - self.loan_previous - self.loan_this_draw
    @property
    def ok(self): return not any(f["level"] == "STOP" for f in self.findings)


def build_draw(project: dict, data: dict, history: list[dict], pay_app=None) -> Draw:
    """history is the list of frozen earlier draws, oldest first."""
    findings, uncounted, approved = [], [], []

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
        lines[code] = BudgetLine(code, b.get("description", ""), b["category"], not_negative(b["original"], f"budget {code}"))
    for i, m in enumerate(project.get("budget_changes", []), 1):
        amount = not_negative(m["amount"], f"budget change {i}")
        approval = day(m["date"], f"budget change {i} date") if m.get("date") else None
        if not str(m.get("approved_by") or "").strip() or not approval or approval > today():
            add("STOP", "budget-change-unapproved", f"Budget change {i} for {money(amount)} needs a named approver and an approval date no later than today. It is not counted.")
            uncounted.append(f"Budget change {i}, {m.get('from') or 'new money'} to {m.get('to')}, {money(amount)}: {m.get('reason') or 'no reason given'}")
            continue
        if approval > day(data["period_to"], "period_to"):
            add("REVIEW", "approval-after-period", f"Budget change {i} was approved on {approval}, after the draw period. Confirm it applies to this draw.")
        for side, sign in (("from", -1), ("to", 1)):
            code = m.get(side)
            if code is None and side == "from" and m.get("new_money"):
                continue
            if str(code) not in lines:
                raise DrawError(f"budget change {i}: {side} code {code!r} is not in the budget")
            lines[str(code)].changes += sign * amount
        approved.append({"from": m.get("from") or "New money", "to": m["to"], "cents": amount, "date": m["date"], "by": m["approved_by"], "why": m.get("reason") or ""})
    if "budget_stated_total" in project:
        said, real = cents(project["budget_stated_total"], "budget_stated_total"), sum(b.original for b in lines.values())
        if said != real:
            add("STOP", "budget-stated-total", f"The budget paper gives a total of {money(said)}. Its lines add to {money(real)}. Difference {money(said - real)}. Ask the owner or the lender which figure is right, then correct the line or the total.")

    # Earlier draws
    seen_invoices, seen_same, seen_any, last = {}, {}, {}, None
    alias = renamed(project)
    who = lambda name: alias.get(key(name), key(name))
    drawn, finals = defaultdict(int), {}  # what is left of each invoice on each budget line, and who had a final payment
    for h in history:
        verify_frozen(h)
        if last is not None and h["number"] != last["number"] + 1:
            add("STOP", "history-gap", f"Draw {h['number']} follows draw {last['number']} in the history.")
        last = h
        for c in h.get("invoices", []):
            seen_invoices.setdefault((who(c["vendor"]), invoice_key(c["invoice"])), []).append((h["number"], c["cents"]))
        finals.update({alias.get(v, v): h["number"] for v in h.get("finals", [])})
        for c in h["costs"]:
            if c["code"] not in lines:
                raise DrawError(f"draw {h['number']}: code {c['code']} is not in the budget")
            lines[c["code"]].previous += c["cents"]
            drawn[who(c["vendor"]), invoice_key(c.get("credit_for") or c.get("invoice")), c["code"]] += c["cents"]
            if c.get("invoice"):
                seen_invoices.setdefault((who(c["vendor"]), invoice_key(c["invoice"])), []).append((h["number"], c["cents"]))
                seen_same.setdefault((who(c["vendor"]), str(c.get("invoice_date")), c["cents"]), []).append((h["number"], c["invoice"]))
                seen_any.setdefault((invoice_key(c["invoice"]), str(c.get("invoice_date")), c["cents"]), []).append((who(c["vendor"]), f"draw {h['number']}"))
    number = int(data["number"])
    expected = last["number"] + 1 if last else 1
    if number != expected:
        add("STOP", "number-sequence", f"This is draw {number}. The history says it must be draw {expected}.")

    start, end = day(data["period_from"], "period_from"), day(data["period_to"], "period_to")
    if start > end:
        raise DrawError("period_from is after period_to")
    period_end(add, end)
    if last and start <= day(last["period_to"], "earlier period_to"):
        add("STOP", "period-sequence", f"This period starts {start}. The last draw ran to {last['period_to']}. Correct period_from, so that it is after that day.")
    gap = project["loan"].get("days_between_draws")
    if last and gap and (end - day(last["period_to"], "earlier period_to")).days < int(gap):
        add("REVIEW", "draw-too-soon", f"The loan allows one draw every {gap} days. The last draw ended {last['period_to']}.")
    basis = data.get("basis")
    if basis not in BASES:
        raise DrawError(f"basis must be one of {', '.join(BASES)}")
    vendors = {key(v["name"]): v for v in project.get("vendors", [])}
    gc_name = key(project.get("contractor", {}).get("name"))
    vendor_gone(add, vendors, history, who)
    if not data["costs"] and (data.get("last_draw_paid") or {}).get("ask_again") is not True:
        add("STOP", "nothing-requested", "This draw has no costs.")
    twins, numbers = {}, {k: list(v) for k, v in seen_invoices.items()}

    # Costs in this draw
    costs, inside, by_vendor, split = [], defaultdict(list), defaultdict(int), defaultdict(list)
    keep, told = project.get("retainage_required") or {}, set()
    for c in data["costs"]:  # a credit can take back an invoice from this same draw
        if c.get("invoice") and not c.get("credit_for") and cents(c.get("amount"), "cost amount") > 0:
            drawn[key(c.get("vendor")), invoice_key(c["invoice"]), str(c.get("code"))] += cents(c["amount"], "cost amount")
    for i, raw in enumerate(data["costs"], 1):
        c = dict(raw)
        where = f"cost {i} ({c.get('vendor', 'no vendor')})"
        c["cents"], c["code"] = cents(c.get("amount"), where), str(c.get("code"))
        costs.append(c)
        if c["code"] not in lines:
            add("STOP", "unknown-code", f"{where} uses budget code {c['code']}, which is not in the budget.")
        else:
            lines[c["code"]].this_draw += c["cents"]
        hard = c["code"] in lines and lines[c["code"]].category == "hard"
        vk = key(c.get("vendor"))
        if c["cents"] <= 0:
            of = (vk, invoice_key(c.get("credit_for")), c["code"])
            left = drawn.get(of, 0) if c.get("credit_for") else 0
            if c["cents"] and -c["cents"] <= left:
                drawn[of] += c["cents"]
                add("REVIEW", "credit", f"{where} takes back {money(-c['cents'])} of invoice {c['credit_for']}. Before this, {money(left)} of it was drawn or is in this draw. Read the credit note.")
            else:
                add("STOP", "cost-not-positive", f"{where} is {money(c['cents'])}. A credit must name its invoice in credit_for. That invoice must be in this draw or an earlier one, from the same vendor and on the same budget line, and not be less than the credit ({money(left)} is left of it).")
        elif c.get("credit_for"):
            add("STOP", "cost-not-positive", f"{where} names credit_for, but {money(c['cents'])} is added to the draw. A credit takes money back. Enter it with a minus sign.")
        in_app = flag(c, "pay_app", where)
        if in_app and pay_app is None:
            add("STOP", "pay-app-missing", f"{where} for {money(c['cents'])} is marked pay_app, but this draw has no pay_app.json. The amount cannot be tested.")
        if in_app and vk != gc_name:
            add("STOP", "pay-app-vendor", f"{where} is marked pay_app, but the contractor is {project.get('contractor', {}).get('name') or 'not given'}. The payment and the waiver must be in the contractor's name.")
        if vk in finals:
            add("REVIEW", "cost-after-final", f"{where}: this vendor had its final payment in draw {finals[vk]}. Ask what this cost is for.")
        if not in_app and gc_name and vk == gc_name:
            why = c.get("no_pay_app_reason")
            add("REVIEW" if why else "STOP", "contractor-without-pay-app", f"{where} is the contractor, but {money(c['cents'])} is not on a pay application. " + (f"Reason given: {why}" if why else "Add the application, or write no_pay_app_reason."))
        c["held"] = not_negative(c.get("retainage") or 0, f"{where} retainage")
        if hard and not in_app and c["cents"] > 0:
            if keep.get("work") is None:
                if pay_app is None and "rate" not in told:
                    told.add("rate")
                    add("STOP", "retainage-rate-missing", "This draw has construction costs, but the project does not say how much retainage the loan and the contract hold back. Write it in retainage_required (work, stored, clause). Use 0 only if they say none.")
            else:
                need = pct_of(c["cents"] + c["held"], rate(keep["work"], "retainage_required.work"))
                if c["held"] + 1 < need:
                    why = c.get("no_retainage_reason")
                    add("REVIEW" if why else "STOP", "retainage-not-held", f"{where}: the loan or contract holds back {rate(keep['work'])}% of construction work. This line holds back {money(c['held'])}. It must be {money(need)}. "
                        + (f"Reason given: {why}" if why else f"If the invoice is for {money(c['cents'] + c['held'])}, enter amount {money(c['cents'] + c['held'] - need)} and retainage {money(need)}. If nothing is held on this cost, say why in no_retainage_reason."))
        by_vendor[vk] += c["cents"]  # the waiver is always for what this draw asks for
        vendor = vendors.get(vk)
        if vendor is None:
            add("STOP", "vendor-not-set-up", f"{where} is not in the vendor list, so its lien rights are unknown.")
        else:
            if hard and vendor.get("lien_rights") is False:
                add("REVIEW", "no-lien-rights", f"{vendor['name']} is on a hard cost line but is marked as having no lien rights, so no waiver is asked for.")
            if hard and vendor.get("lien_rights") is not False and not vendor.get("coi_expires") and ("coi", vk) not in told:
                told.add(("coi", vk))
                add("REVIEW", "insurance-date-missing", f"There is no insurance end date for {vendor['name']}. Read the certificate, make sure that it names this company, and enter coi_expires.")
            if ("w9", vk) not in told and not flag(vendor, "w9", vendor["name"]):
                told.add(("w9", vk))
                add("REVIEW", "w9-missing", f"No W-9 on file for {vendor['name']}.")
            if vendor.get("coi_expires") and ("old", vk) not in told and day(vendor["coi_expires"], f"{vendor['name']} coi_expires") < end:
                told.add(("old", vk))
                add("REVIEW", "insurance-expired", f"Insurance for {vendor['name']} ended {vendor['coi_expires']}.")
            if flag(vendor, "related_party", vendor["name"]):
                add("REVIEW", "related-party", f"{vendor['name']} is a related party. Tell the lender.")
        if not c.get("invoice"):
            add("STOP", "invoice-number-missing", f"{where} for {money(c['cents'])} has no invoice number.")
        if not c.get("file"):
            add("STOP", "invoice-file-missing", f"{where} for {money(c['cents'])} has no invoice file.")
        if c.get("invoice"):
            ik = (vk, invoice_key(c["invoice"]))
            level, why = ("REVIEW", f" Reason given: {c['repeat_reason']}") if c.get("repeat_reason") else ("STOP", " If it is a second part of the invoice, say so in repeat_reason.")
            for when, amount in seen_invoices.get(ik, []):
                add(level, "invoice-drawn-before", f"{where} invoice {c['invoice']} had {money(amount)} in draw {when}. This draw has {money(c['cents'])}.{why}")
            if c["cents"] > 0:
                if ik not in seen_invoices:
                    for when, other in seen_same.get((vk, str(c.get("invoice_date")), c["cents"]), []):
                        add(level, "invoice-looks-repeated", f"{where} invoice {c['invoice']} has the same vendor, date and amount as invoice {other} in draw {when}.{why}")
                for n, other in twins.get((vk, str(c.get("invoice_date")), c["cents"]), []):
                    if invoice_key(other) != ik[1]:
                        add(level, "invoice-looks-repeated", f"{where} invoice {c['invoice']} has the same vendor, date and amount as invoice {other} on cost {n} of this draw.{why}")
                twins.setdefault((vk, str(c.get("invoice_date")), c["cents"]), []).append((i, c["invoice"]))
                other_vendor(add, where, c, vk, seen_any)
                close_number(add, where, c, vk, numbers)
                seen_any.setdefault((ik[1], str(c.get("invoice_date")), c["cents"]), []).append((vk, "this draw"))
            inside[ik + (c["code"],)].append(i)
            split[ik].append(c)
        d = day(c.get("invoice_date"), f"{where} invoice_date")
        if d > today():
            add("STOP", "date-in-future", f"{where} is dated {d}. That day has not come yet.")
        if d > end:
            add("STOP", "invoice-after-period", f"{where} is dated {d}, after the period ends {end}.")
        elif (start - d).days > 90:
            add("REVIEW", "invoice-old", f"{where} is dated {d}, more than 90 days before this period. Check the year.")
        pay = c.get("payment") or {}
        if c["cents"] > 0 and basis != "invoiced" and not (pay.get("ref") and pay.get("date")):  # a credit has no payment
            add("STOP", "payment-proof-missing", f"{where} has no payment reference and date. This lender funds {basis} costs.")
        if c["cents"] > 0 and basis == "cleared" and not pay.get("cleared"):
            add("STOP", "payment-not-cleared", f"{where} has not cleared the bank.")
        if basis != "invoiced" and pay.get("ref") and not pay.get("file"):
            add("STOP", "payment-file-missing", f"{where} has a payment reference but no copy of the check, wire or bank line.")
        check_payment_dates(add, pay, where)
        photos = flag(project, "photos_required", "project")
        if hard and not c.get("photo") and (photos or basis != "invoiced"):
            add("STOP" if photos else "REVIEW", "photo-missing", f"{where} is construction work with no photo.")
    if basis != "invoiced":
        payment_sums(add, costs, who)
    for rows in inside.values():
        if len(rows) > 1 and not all(costs[n - 1].get("repeat_reason") for n in rows[1:]):
            add("STOP", "invoice-twice-in-draw", f"Costs {', '.join(map(str, rows))} are the same invoice on the same budget line. Join them, or explain in repeat_reason.")
    for rows in split.values():
        if len(rows) > 1:
            same = len({c["cents"] for c in rows}) < len(rows) and not any(c.get("repeat_reason") for c in rows)
            add("STOP" if same else "REVIEW", "invoice-split", ("Two lines have the same amount. If that is right, say why in repeat_reason. " if same else "") + f"Invoice {rows[0]['invoice']} from {rows[0]['vendor']} is on {len(rows)} lines that add to {money(sum(c['cents'] for c in rows))}. Compare that with the total on the paper.")
    if pay_app is not None:
        gc = sum(c["cents"] for c in costs if c.get("pay_app") is True)
        if gc != pay_app.payment_due:
            add("STOP", "pay-app-ties", f"Pay app costs are {money(gc)}. The pay application is due {money(pay_app.payment_due)}.")
        ends = day(pay_app.period_to, "pay app period_to")
        if ends > end or ends < start:
            add("STOP", "pay-app-period", f"The pay application runs to {ends}. This draw covers {start} to {end}.")
        if not pay_app.ok:
            add("STOP", "pay-app-blocked", "The contractor's pay application has open STOP items.")

    loan = project["loan"]
    equity = not_negative(loan.get("equity", 0), "loan.equity")
    if equity > sum(h["equity"] for h in history) and "equity_first" not in loan:
        raise DrawError("Confirm loan.equity_first while owner equity remains. Pro rata funding is unsupported.")
    short = data.get("last_draw_paid") or {}
    gap_cents, parts, again = 0, [], flag(short, "ask_again", "last_draw_paid")
    if short:
        if not last:
            raise DrawError("last_draw_paid is for the draw before this one. This is the first draw")
        gap_cents = last["loan"] - not_negative(short.get("loan_paid"), "last_draw_paid.loan_paid")
        if gap_cents < 0:
            raise DrawError(f"last_draw_paid: the lender paid more than the {money(last['loan'])} that draw {last['number']} asked for. Check the figure")
        if any(c.get("opening") for c in last["costs"]):
            raise DrawError("last_draw_paid cannot be used on the first draw after starting_point, because starting_point already holds what the lender paid so far. In starting_point, enter loan as the money that the lender paid, and add to equity what the borrower paid in its place. Then remove last_draw_paid. To ask again for a cost that was not paid, leave it out of drawn, and list it as a cost in this draw")
        if gap_cents and again:
            split = short.get("split") or [{"vendor": short.get("vendor"), "amount": str(Decimal(gap_cents) / 100)}]
            asked = defaultdict(int)
            for c in last["costs"]:
                asked[who(c["vendor"])] += c["cents"]
            for name, amount in last.get("carry_parts", []):
                asked[who(name)] += amount
            for x in split:
                part = not_negative(x.get("amount"), "last_draw_paid.split amount")
                if who(x.get("vendor")) not in asked:
                    raise DrawError("last_draw_paid: with ask_again, name in vendor the company from the last draw that was paid short")
                parts.append([x["vendor"], part])
            for vk in {who(n) for n, _ in parts}:
                part = sum(a for n, a in parts if who(n) == vk)
                if part > asked[vk]:
                    raise DrawError(f"last_draw_paid: the lender paid {money(gap_cents)} less, but the last draw had only {money(asked[vk])} for {next(n for n, _ in parts if who(n) == vk)}. If more than one company was paid short, list each one in split, with vendor and amount")
            if sum(a for _, a in parts) != gap_cents:
                raise DrawError(f"last_draw_paid: the amounts in split add to {money(sum(a for _, a in parts))}. The lender paid {money(gap_cents)} less than was asked. They must be the same")
        names = " and ".join(n for n, _ in parts)
        if gap_cents:
            add("REVIEW", "short-funded", f"The lender paid {money(gap_cents)} less than draw {last['number']} asked for. Reason given: {short.get('reason') or 'none'}. " + (f"This draw asks for it again, for {names}." if again else "The borrower paid that part, so it stays in the loan and is not asked for here."))
    covered = sum(h.get("short", 0) - h.get("carried", 0) for h in history) + (0 if again else gap_cents)
    unpaid = sum(h.get("short", 0) for h in history) + gap_cents
    draw = Draw(number, str(start), str(end), basis, list(lines.values()), costs, equity,
                sum(h["equity"] for h in history) + covered, not_negative(loan["amount"], "loan.amount"),
                sum(h["loan"] for h in history) - unpaid, flag(loan, "equity_first", "loan"), findings, uncounted=uncounted, changes=approved,
                short=gap_cents, carried=gap_cents if again else 0, carry_vendor=" and ".join(n for n, _ in parts), carry_parts=parts)
    if draw.equity_this_draw and basis == "invoiced":
        add("REVIEW", "equity-proof", f"The borrower pays {money(draw.equity_this_draw)} of this draw. Most lenders ask for proof that this money was paid. Have it ready.")

    # Totals and balance
    if "stated_total" in data and cents(data["stated_total"], "stated_total") != draw.total:
        add("STOP", "stated-total", f"The stated total is {money(cents(data['stated_total']))}. The costs add to {money(draw.total)}.")
    for b in draw.budget:
        if b.balance < 0:
            add("STOP", "line-over-budget", f"Budget line {b.code} {b.description} is over by {money(-b.balance)}. Get a budget change approved.")
    need = draw.balance_to_fund
    if project.get("cost_to_complete") is not None:
        need = not_negative(project["cost_to_complete"], "cost_to_complete")
        baseline = sum(b.balance for b in draw.budget if b.category != "contingency")
        if need < baseline:
            why = project.get("cost_to_complete_reason")
            add("REVIEW" if why else "STOP", "cost-to-complete-low", f"cost_to_complete is {money(need)}, but undrawn costs excluding contingency are {money(baseline)}. " + (f"Reason given: {why}" if why else "Say why the work will cost less in cost_to_complete_reason."))
    if draw.sources_left < need:
        add("STOP", "loan-out-of-balance", f"Funds left are {money(draw.sources_left)}. Cost to finish is {money(need)}. Short {money(need - draw.sources_left)}.")
    if draw.loan_this_draw + draw.loan_previous > draw.loan:
        add("STOP", "loan-exceeded", "This draw takes the loan past its full amount.")
    if loan.get("minimum_draw") and 0 < draw.loan_this_draw < not_negative(loan["minimum_draw"], "loan.minimum_draw"):
        add("REVIEW", "below-minimum", f"The lender advance is {money(draw.loan_this_draw)}, under the lender minimum of {money(cents(loan['minimum_draw']))}.")

    if not costs and not draw.carried and not any(f["rule"] == "nothing-requested" for f in findings):
        add("STOP", "nothing-requested", "This draw has no costs.")
    # Money from the last draw that never came. If the vendor was paid by the borrower then, nothing is owed to it now.
    before = defaultdict(int)
    for name, amount in (last or {}).get("carry_parts", []):
        before[who(name)] += amount
    for name, amount in draw.carry_parts:
        draw.still_owed[who(name)] = draw.still_owed.get(who(name), 0) + amount
    if last and last["basis"] != "invoiced":
        draw.still_owed = {vk: min(a, before[vk]) for vk, a in draw.still_owed.items() if min(a, before[vk]) > 0}
    draw.waivers_required = required_waivers(vendors, by_vendor, basis, end, last, who, draw.still_owed)
    draw.waivers = data.get("waivers", [])
    check_waivers(add, draw.waivers_required, draw.waivers)
    return draw


def payment_sums(add, rows, who=key):
    """One check can pay one cost, a part of a cost, or several costs. What was asked for must be what was paid."""
    checks = defaultdict(list)
    for n, x in enumerate(rows, 1):
        pay = x.get("payment") or {}
        # Many banks write only "ACH", so two payments can have one reference. The day and the proof tell them apart
        checks[(who(x.get("vendor")), key(pay["ref"]), str(pay.get("date")), normpath(str(pay.get("file") or ""))) if pay.get("ref") else n].append(x)
    for group in checks.values():
        typed = [None if (x.get("payment") or {}).get("amount") in (None, "") else cents(x["payment"]["amount"], f"{x.get('vendor')} payment amount") for x in group]
        given, asked = [t for t in typed if t is not None], sum(x["cents"] for x in group)
        if asked in given or all(t in (None, x["cents"]) for t, x in zip(typed, group)):
            if len(group) > 1 and len(set(given)) == 1 and given[0] < asked:  # a part, or the whole check? The figures fit both
                add("REVIEW", "payment-short", f"Payment {group[0]['payment'].get('ref')} to {group[0].get('vendor')} is listed for {len(group)} costs, {money(asked)} in all, and {money(given[0])} is typed for it. If that is the whole check, it is {money(asked - given[0])} short. Read the check.")
            continue
        whole_check = len(group) > 1 and len(set(given)) == 1  # typed on one line or on all: it is the total of the check
        sent = given[0] if whole_check else sum(x["cents"] if t is None else t for t, x in zip(typed, group))
        name = f"Payment {group[0]['payment'].get('ref') or 'with no reference'} to {group[0].get('vendor')}"
        if sent < asked:
            add("STOP", "payment-short", f"{name} was {money(sent)}. This draw asks for {money(asked)} against it. Ask only for the part that was paid, or enter the other payment.")
        elif sent > asked:
            add("REVIEW", "payment-larger", f"{name} was {money(sent)}. The costs listed for it add to {money(asked)}. Make sure that no cost is missing and that the figures are typed right.")


def required_waivers(vendors, by_vendor, basis, end, last, who=key, unpaid=None) -> list[dict]:
    """Current costs: conditional if unpaid, unconditional if paid.
    The last draw: unconditional for what it paid, when it was only invoiced."""
    out, unpaid = [], unpaid or {}

    def need(vk, kind, amount, through, label):
        v = vendors.get(vk)
        if v and v.get("lien_rights") is not False and amount > 0:
            out.append({"vendor": v["name"], "kind": kind, "for": label, "cents": amount, "through": str(through)})

    for vk in [*by_vendor, *(v for v in unpaid if v not in by_vendor)]:
        mine, owed = by_vendor.get(vk, 0), unpaid.get(vk, 0)
        if basis == "invoiced":
            need(vk, "conditional", mine + owed, end, "current")
        else:  # what was paid, and what is asked for again and is not paid yet
            need(vk, "unconditional", mine, end, "current")
            need(vk, "conditional", owed, end, "current")
    if last:
        earlier = defaultdict(int)
        for c in last["costs"] if last["basis"] == "invoiced" else ():
            earlier[who(c["vendor"])] += c["cents"]
        for name, amount in last.get("carry_parts", []):
            earlier[who(name)] += amount
        for vk, amount in unpaid.items():
            earlier[vk] -= amount
        for vk, amount in earlier.items():
            need(vk, "unconditional", amount, last["period_to"], "previous")
    return out


def check_waivers(add, required, waivers, missing="STOP"):
    asked = {(key(r["vendor"]), r["kind"], r["for"]) for r in required}
    for w in waivers:
        if w.get("kind") == "unconditional" and (key(w.get("vendor")), "conditional", w.get("for")) in asked and (key(w.get("vendor")), "unconditional", w.get("for")) not in asked:
            add("STOP", "waiver-too-early", f"The waiver listed for {w['vendor']}, {w['for']} draw is unconditional, but this money is not paid yet. Use the conditional form. An unconditional waiver gives up the lien rights even if the payment never comes.")
        elif (key(w.get("vendor")), w.get("kind"), w.get("for")) not in asked:
            add("REVIEW", "waiver-not-asked", f"The waiver listed for {w.get('vendor')}, {w.get('kind')}, {w.get('for')} draw matches nothing that this draw needs. It was not tested against an amount or a date.")
    for r in required:
        name = f"{r['vendor']}, {r['kind']} waiver, {r['for']} draw"
        match = [w for w in waivers if key(w["vendor"]) == key(r["vendor"])
                 and w.get("kind") == r["kind"] and w.get("for") == r["for"]]
        if not match:
            add(missing, "waiver-missing", f"{name}: missing. Amount {money(r['cents'])}.")
            continue
        got = sum(cents(w.get("amount"), name) for w in match)
        if got != r["cents"]:
            add("STOP", "waiver-amount", f"{name}: says {money(got)}. It must say {money(r['cents'])}.")
        for w in match:
            if day(w.get("through"), f"{name} through") < day(r["through"], name):
                add("STOP", "waiver-date", f"{name}: runs through {w['through']}. The period ends {r['through']}.")
            late = (day(w["through"], name) - day(r["through"], name)).days
            if late > 31 or (late > 0 and day(w["through"], name) > today()):
                add("STOP", "waiver-date-late", f"{name}: runs through {w['through']}, but it must cover work to {r['through']}. Check the date on the paper.")
            elif late > 0:
                add("REVIEW", "waiver-date-late", f"{name}: runs through {w['through']}, {late} days after {r['through']}.")
            if not flag(w, "signed", name):
                add(missing, "waiver-unsigned", f"{name}: not signed yet.")
            elif not w.get("file"):
                add("STOP", "waiver-file-missing", f"{name}: marked signed, but no signed file is listed.")


def check_payment_dates(add, pay, where):
    if pay.get("date") and pay.get("cleared") and day(pay["cleared"], f"{where} payment cleared") < day(pay["date"], f"{where} payment date"):
        add("STOP", "cleared-before-paid", f"{where} has a payment of {pay['date']} that cleared on {pay['cleared']}. A payment cannot clear before it is made. Read the bank line.")
    for k in ("date", "cleared"):
        if pay.get(k) and day(pay[k], f"{where} payment {k}") > today():
            add("STOP", "date-in-future", f"{where} has a payment {k} of {pay[k]}. That day has not come yet.")


COST_KEYS = ("vendor", "credit_for", "invoice", "invoice_date", "code", "cents", "file_sha", "advance", "location", "description", "held", "installations")


def seal(record: dict, history=(), **extra) -> dict:
    """Close a record. It carries the hash of the record before it, so an earlier one cannot be swapped later."""
    record.update(extra, previous_sha256=history[-1]["sha256"] if history else None)
    record["sha256"] = _digest(record)
    return record


def _digest(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != "sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def freeze(draw: Draw, history=(), **extra) -> dict:
    """The record of a submitted draw. Later fixes go in the next draw."""
    if not draw.ok:
        raise DrawError("This draw has open STOP items. It cannot be frozen.")
    record = {"number": draw.number, "period_from": draw.period_from, "period_to": draw.period_to,
              "basis": draw.basis, "total": draw.total, "equity": draw.equity_this_draw, "loan": draw.loan_this_draw,
              **({"short": draw.short, "carried": draw.carried, "carry_vendor": draw.carry_vendor, "carry_parts": draw.carry_parts} if draw.short else {}),
              "costs": [{k: c[k] for k in COST_KEYS if k in c} for c in draw.costs]}
    return seal(record, history, **extra)


def verify_frozen(record: dict) -> None:
    if record.get("sha256") != _digest(record):
        raise DrawError(f"draw {record.get('number')}: the frozen record was changed after it was submitted")
    if sum(c["cents"] for c in record["costs"]) != record["total"]:
        raise DrawError(f"draw {record.get('number')}: costs do not add to its total")
