"""Replacement reserve and repair escrow draws on a permanent loan."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from engine import DrawError, cents, day, flag, money, period_end, today
from funding import cutoff
from controls import code as identifier, installations
from owner import close_number, COST_KEYS, check_payment_dates, check_waivers, invoice_key, key, not_negative, seal, verify_frozen, other_vendor, renamed, vendor_gone, payment_sums

PROGRAMS = ("fannie", "freddie", "hud", "other")
KINDS = ("replacement_reserve", "repair_escrow")
ROUTINE = re.compile(r"(?i)\b(?:cleaning|touch[ -]?up|mower|mowing|landscap\w*|light ?bulbs?|air filters?|furnace filters?|pest|snow removal|janitorial|service call|tune[ -]?up|drain clear\w*)\b")


@dataclass
class ReserveDraw:
    number: int
    date: str
    kind: str
    program: str
    items: dict
    lines: list[dict]
    opening: int
    deposits: int
    interest: int
    previous: int
    threshold: int
    findings: list[dict] = field(default_factory=list)
    waivers_required: list[dict] = field(default_factory=list)
    balance_date: str = ""  # the date on the lender's statement

    @property
    def total(self): return sum(x["cents"] for x in self.lines)
    @property
    def available(self): return self.opening + self.deposits + self.interest - self.previous
    @property
    def off_list(self): return self.total - sum(i["this"] for i in self.items.values())
    @property
    def off_list_before(self): return self.previous - sum(i["previous"] for i in self.items.values())
    @property
    def closing(self): return self.available - self.total
    @property
    def ok(self): return not any(f["level"] == "STOP" for f in self.findings)


def line_total(x: dict, where: str) -> int:
    """quantity x unit price, plus labor, tax and freight. Must come to whole cents."""
    qty = Decimal(str(x.get("quantity", 1)))
    if not qty.is_finite() or qty <= 0:
        raise DrawError(f"{where}: quantity must be more than zero")
    goods = qty * cents(x.get("unit_price", 0), f"{where} unit_price")
    if goods != goods.to_integral_value():
        raise DrawError(f"{where}: quantity x unit price is not a whole number of cents")
    return int(goods) + cents(x.get("labor", 0), f"{where} labor") + cents(x.get("tax", 0), f"{where} tax") + cents(x.get("freight", 0), f"{where} freight")


def build_reserve(project: dict, data: dict, history: list[dict], funding=None) -> ReserveDraw:
    findings = []

    def add(level, rule, text):
        findings.append({"level": level, "rule": rule, "text": text})

    program, kind, acct = project.get("program"), project.get("kind"), project["reserve"]
    if program not in PROGRAMS or kind not in KINDS:
        raise DrawError(f"program must be one of {', '.join(PROGRAMS)} and kind one of {', '.join(KINDS)}")
    if program == "fannie":
        if not project.get("loan_balance"):
            raise DrawError("loan_balance is needed. Fannie Mae's document threshold is the lesser of $25,000 or 1% of it.")
        threshold = min(2_500_000, cents(project["loan_balance"], "loan_balance") // 100)
    else:
        threshold = cents(acct.get("document_threshold", 0), "reserve.document_threshold")

    items = {}
    for i in project["items"]:
        code = str(i["code"])
        if code in items:
            raise DrawError(f"item {code}: code is used twice")
        items[code] = {"description": i["description"], "budget": not_negative(i["budget"], f"item {code}"), "previous": 0, "this": 0, "deadline": i.get("deadline")}
    seen, seen_same, seen_any, advances, settled, last = {}, {}, {}, [], [], None
    equipment, units = set(), set()
    alias = renamed(project)
    who = lambda name: alias.get(key(name), key(name))
    for h in history:
        verify_frozen(h)
        last = h
        row = (funding or {}).get(h["number"], {})
        if row.get("submitted"):
            cutoff(row, min(day(data["date"], "date"), day(data.get("lender_balance_date") or data["date"], "lender_balance_date")))
        if row.get("gap") and not row["cuts"]:
            raise DrawError(f"Allocate the outstanding amount for reserve draw {h['number']} by line in funding.json withheld")
        for index, c in enumerate(h["costs"], 1):
            for entry in c.get("installations") or []:
                equipment.add(identifier(entry.get("equipment_id")))
                units.add((identifier(c["code"]), identifier(entry.get("unit"))))
            if c["code"] in items:
                items[c["code"]]["previous"] += c["cents"] - row.get("cuts", {}).get(str(index), 0)
            if c.get("advance"):
                advances.append((h["number"], c))
            else:
                settled.append((h["number"], c))
            if c.get("invoice"):
                seen.setdefault((who(c.get("vendor")), invoice_key(c["invoice"])), []).append((h["number"], c["cents"]))
                seen_same.setdefault((who(c.get("vendor")), str(c.get("invoice_date")), c["cents"]), []).append((h["number"], c["invoice"]))
                seen_any.setdefault((invoice_key(c["invoice"]), str(c.get("invoice_date")), c["cents"]), []).append((who(c.get("vendor")), f"request {h['number']}"))
    number, when = int(data["number"]), day(data["date"], "date")
    if number != (last["number"] + 1 if last else 1):
        add("STOP", "number-sequence", f"This is request {number}. The history says it must be {last['number'] + 1 if last else 1}.")
    if last and when <= day(last["period_to"], "earlier date"):
        add("STOP", "period-sequence", f"The request date {when} is not after the last request, {last['period_to']}. Enter the day on which you send this request.")
    period_end(add, when)
    gap = acct.get("days_between_requests")
    if last and gap and (when - day(last["period_to"], "earlier date")).days < int(gap):
        add("REVIEW", "draw-too-soon", f"The loan allows one request every {gap} days. The last request was {last['period_to']}.")
    if program == "hud" and last and (when - day(last["period_to"], "earlier date")).days < 90 and not flag(data, "emergency", "draw.json"):
        add("REVIEW", "hud-quarterly", "HUD asks owners not to request more than once a quarter, except in an emergency (Handbook 4350.1, 4-15).")

    closed_on = day(project["loan_date"], "loan_date") if project.get("loan_date") else None
    if not closed_on:
        add("REVIEW", "loan-date-missing", "The project has no loan_date, so the tool cannot tell if an invoice is older than the loan. Enter the day on which the loan closed.")
    vendors = {key(v["name"]): v for v in project.get("vendors", [])}
    vendor_gone(add, vendors, history, who)
    if not data["lines"]:
        add("STOP", "nothing-requested", "This request has no lines.")
    twins, numbers = {}, {k: list(v) for k, v in seen.items()}
    lines, inside, invoices, split = [], defaultdict(list), defaultdict(int), defaultdict(list)
    for n, raw in enumerate(data["lines"], 1):
        x = dict(raw)
        where = f"line {n} ({x.get('description', 'no description')})"
        x["code"], x["cents"] = str(x.get("code")), cents(x.get("amount"), f"{where} amount")
        lines.append(x)
        worked = x["worked"] = line_total(x, where)
        if worked != x["cents"]:
            add("STOP", "line-math", f"{where}: quantity, price, labor, tax and freight come to {money(worked)}. The line says {money(x['cents'])}.")
        if x["cents"] <= 0:
            add("STOP", "line-not-positive", f"{where} must be more than zero.")
        again, why = ("REVIEW", f" Reason given: {x['repeat_reason']}") if x.get("repeat_reason") else ("STOP", " If it is not the same work, say so in repeat_reason.")
        for w, old in advances:
            if old["code"] == x["code"] or (who(old.get("vendor")) == key(x.get("vendor")) and old["cents"] == x["cents"]):
                add(again, "advance-drawn-before", f"{where}: request {w} already took an advance of {money(old['cents'])} for {old.get('description')} (item {old['code']}).{why}")
            elif who(old.get("vendor")) == key(x.get("vendor")):
                add("REVIEW", "advance-drawn-before", f"{where}: request {w} paid this vendor an advance of {money(old['cents'])} for {old.get('description')}. Make sure that this line is not the bill for that work.")
        item = items.get(x["code"])
        if item:
            item["this"] += x["cents"]
            if item["deadline"] and x.get("completed") and x["completed"] > item["deadline"]:
                add("REVIEW", "repair-late", f"{where} was finished {x['completed']}. The loan deadline was {item['deadline']}.")
        elif program == "freddie" and not x.get("approval"):
            add("STOP", "item-not-in-schedule", f"{where} is not on the loan's item list. Freddie Mac approval may be needed (Guide 39.6). Record it in approval.")
        elif not x.get("why") and not x.get("approval"):
            add("STOP", "item-not-in-schedule", f"{where} is not on the loan's item list. Say why the reserve should pay for it, in why.")
        else:
            add("REVIEW", "item-needs-lender-ok", f"{where} is not on the loan's item list. Reason given: {x.get('why') or x.get('approval')}")
        said = ROUTINE.search(str(x.get("description") or ""))
        if said and not x.get("routine") and not x.get("why"):
            add("REVIEW", "maybe-routine", f"{where} says {said[0]!r}. If this is routine maintenance, leave it out. If it is not, say so in why.")
        if flag(x, "routine", where):
            add("STOP", "routine-maintenance", f"{where} is routine maintenance. That is an operating cost, not a reserve cost.")
        if not x.get("location"):
            add("STOP", "location-missing", f"{where} has no unit or building. An inspector cannot find it.")
        if key(x.get("vendor")) not in vendors:
            add("STOP", "vendor-not-set-up", f"{where}: {x.get('vendor')} is not in the vendor list.")
        elif vendors[key(x.get("vendor"))].get("lien_rights") is False and (x.get("labor") and cents(x["labor"], where)):
            add("REVIEW", "no-lien-rights", f"{x['vendor']} charges for labor but is marked as having no lien rights, so no waiver is asked for.")
        check_payment_dates(add, x.get("payment") or {}, where)
        bids = read_bids(x, where)
        if flag(x, "advance", where):
            if program != "hud":
                add("STOP", "work-not-complete", f"{where} is an advance. This lender pays for finished work.")
            else:
                check_bids(add, x, bids, where)
            for w, old in settled:
                same = who(old.get("vendor")) == key(x.get("vendor"))
                if same and (old["cents"] == x["cents"] or (x.get("invoice") and invoice_key(old.get("invoice")) == invoice_key(x["invoice"]))):
                    add(again, "advance-already-paid", f"{where}: request {w} already paid {money(old['cents'])} to this vendor for {old.get('description')} (item {old['code']}).{why}")
                elif old["code"] == x["code"]:
                    add("REVIEW", "advance-already-paid", f"{where}: request {w} already paid {money(old['cents'])} on item {old['code']} for {old.get('description')}. Make sure that this advance is for other work.")
            inside[("advance", key(x.get("vendor")), x["code"], key(x.get("location")))].append(n)
            continue
        if not x.get("completed"):
            add("STOP", "work-not-complete", f"{where} has no completion date.")
        elif day(x["completed"], f"{where} completed") > min(when, today()):
            add("STOP", "work-not-complete", f"{where} has a completion date after the request date or after today.")
        installations(x, where, equipment, units, add)
        if not x.get("photo") and not (x.get("installations") and all(i.get("photo") for i in x["installations"])):
            add("STOP" if project.get("photos_required") else "REVIEW", "photo-missing", f"{where} has no photo.")
        if not x.get("invoice"):
            add("STOP", "invoice-number-missing", f"{where} has no invoice number.")
            continue
        vk = key(x.get("vendor"))
        ik = (vk, invoice_key(x["invoice"]))
        invoices[ik] += x["cents"]
        inside[ik + (x["code"], key(x.get("location")), x["cents"])].append(n)
        split[ik].append((n, x))
        for w, amount in seen.get(ik, []):
            add(again, "invoice-drawn-before", f"{where}: invoice {x['invoice']} had {money(amount)} in request {w}.{why}")
        if ik not in seen:
            for w, other in seen_same.get((vk, str(x.get("invoice_date")), x["cents"]), []):
                add(again, "invoice-looks-repeated", f"{where}: invoice {x['invoice']} has the same vendor, date and amount as invoice {other} in request {w}.{why}")
        for n2, other in twins.get((vk, str(x.get("invoice_date")), x["cents"]), []):
            if invoice_key(other) != ik[1]:
                add(again, "invoice-looks-repeated", f"{where}: invoice {x['invoice']} has the same vendor, date and amount as invoice {other} on line {n2} of this request.{why}")
        twins.setdefault((vk, str(x.get("invoice_date")), x["cents"]), []).append((n, x["invoice"]))
        other_vendor(add, where, x, vk, seen_any)
        close_number(add, where, x, vk, numbers)
        seen_any.setdefault((ik[1], str(x.get("invoice_date")), x["cents"]), []).append((vk, "this request"))
        d = day(x.get("invoice_date"), f"{where} invoice_date")
        if closed_on and x.get("completed") and day(x["completed"], "completed") < closed_on:
            why_old = x.get("approval")
            add("REVIEW" if why_old else "STOP", "before-the-loan", f"{where} was completed before loan closing on {closed_on}. " + (f"Approval given: {why_old}" if why_old else "Confirm eligibility and document lender approval."))
        if closed_on and d < closed_on:
            why_old = x.get("approval")
            add("REVIEW" if why_old else "STOP", "before-the-loan", f"{where} is dated {d}. The loan closed {closed_on}. A reserve pays for work after that day. " + (f"Approval given: {why_old}" if why_old else "Leave it out. If the lender approved it, write that in approval."))
        if d > today():
            add("STOP", "date-in-future", f"{where} is dated {d}. That day has not come yet.")
        if d > when:
            add("STOP", "invoice-after-period", f"{where} is dated {d}, after the request.")
        elif (when - d).days > 365:
            add("REVIEW", "invoice-old", f"{where} is dated {d}, more than a year ago. Check the year.")
    for a, x in enumerate(lines, 1):
        for b, y in enumerate(lines, 1):
            if x.get("advance") is True and y.get("advance") is not True and (x["code"] == y["code"] or (key(x.get("vendor")) == key(y.get("vendor")) and x["cents"] == y["cents"])):
                why = x.get("repeat_reason") or y.get("repeat_reason")
                add("REVIEW" if why else "STOP", "advance-and-payment", f"Line {a} is an advance and line {b} is finished work, on the same item or for the same vendor and amount. " + (f"Reason given: {why}" if why else "One job cannot have both. If they are different work, say so in repeat_reason."))
    for k, rows in inside.items():
        if len(rows) > 1:
            add("STOP", "invoice-twice-in-draw", f"Lines {', '.join(map(str, rows))} are the same invoice or advance, on the same item and place.")

    for rows in split.values():
        if len(rows) > 1:
            same = len({x["cents"] for _, x in rows}) < len(rows) and not any(x.get("repeat_reason") for _, x in rows)
            add("STOP" if same else "REVIEW", "invoice-split", ("Two lines have the same amount. If that is right, say why in repeat_reason. " if same else "")
                + f"Invoice {rows[0][1]['invoice']} from {rows[0][1]['vendor']} is on lines {', '.join(str(n) for n, _ in rows)}, which add to {money(sum(x['cents'] for _, x in rows))}. Compare that with the total on the paper.")
    payment_sums(add, [x for x in lines if x.get("payment")])
    # Documents are judged on the whole invoice, so splitting one does not avoid the rule.
    per_vendor = defaultdict(int)
    for x in lines:
        if x.get("advance") or not x.get("invoice"):
            continue
        ik = (key(x.get("vendor")), invoice_key(x["invoice"]))
        over, pay = invoices[ik] > threshold or program != "fannie", x.get("payment") or {}
        level, tail = ("STOP", "") if over else ("REVIEW", " It is under the loan's document threshold. Keep it on file.")
        if not x.get("file"):
            add(level, "invoice-file-missing", f"{x['description']}: no invoice file.{tail}")
        if not (pay.get("ref") and pay.get("date")):
            joint = not over and x.get("approval")  # Guide 408.04J: every invoice must be paid, also a small one, unless the servicer issues a joint check
            missing = " and ".join(label for k, label in (("ref", "payment reference"), ("date", "payment date")) if not pay.get(k))
            detail = "A payment file is listed." if pay.get("file") else "No payment file is listed."
            add("REVIEW" if joint else "STOP", "payment-proof-missing",
                f"{x['description']}: missing {missing}. {detail}" +
                (f" Reason given: {joint}" if joint else " Check the payment record before requesting reimbursement."))
        elif not pay.get("file"):
            add(level, "payment-file-missing", f"{x['description']}: there is a payment reference, but no copy of the check, wire or bank line.{tail}")
        if (program == "fannie" and invoices[ik] > threshold) or (program != "fannie" and acct.get("lien_waivers", True) and invoices[ik] > threshold):
            per_vendor[ik[0]] += x["cents"]
    required = [{"vendor": vendors[v]["name"], "kind": "unconditional", "for": "current", "cents": amt, "through": str(when)}
                for v, amt in per_vendor.items() if v in vendors and vendors[v].get("lien_rights") is not False]

    draw = ReserveDraw(number, str(when), kind, program, items, lines, not_negative(acct["opening_balance"], "reserve.opening_balance"),
                       not_negative(data.get("deposits", 0), "deposits"), not_negative(data.get("interest", 0), "interest"), sum((funding or {}).get(h["number"], {}).get("received", h["total"]) for h in history), threshold, findings, required, str(data.get("lender_balance_date") or ""))
    check_waivers(add, required, data.get("waivers", []))
    if program != "fannie" and "lien_waivers" not in acct:
        for f in findings:
            if f["rule"] == "waiver-missing":
                f["text"] += " If the loan papers do not ask for waivers, set lien_waivers to false under reserve in project.json."
    if "stated_total" in data and cents(data["stated_total"], "stated_total") != draw.total:
        add("STOP", "stated-total", f"The stated total is {money(cents(data['stated_total']))}. The lines add to {money(draw.total)}.")
    if last and (draw.deposits < last.get("deposits", 0) or draw.interest < last.get("interest", 0)):
        add("STOP", "deposits-went-down", "Deposits and interest are totals since the opening balance. They are less than on the last request.")
    minimum = not_negative(acct.get("minimum_balance") or 0, "reserve.minimum_balance")
    typed = draw.total + minimum > draw.opening - draw.previous
    if data.get("lender_balance") is None:
        add("STOP" if typed else "REVIEW", "lender-balance-missing", f"No lender balance was entered. {money(draw.deposits + draw.interest)} of deposits and interest is typed in and not proven."
            + (" This request needs that money." if typed else ""))
    elif not data.get("lender_balance_file"):
        add("STOP" if typed else "REVIEW", "lender-balance-no-file", "The lender's balance has no statement behind it. Add lender_balance_file." + (" This request needs money from deposits, and a typed balance does not prove them." if typed else ""))
    if data.get("lender_balance") is not None and cents(data["lender_balance"], "lender_balance") != draw.available:
        add("STOP", "balance-does-not-tie", f"The lender shows {money(cents(data['lender_balance']))}. The account roll gives {money(draw.available)}.")
    for code, i in items.items():
        if i["previous"] + i["this"] > i["budget"]:
            add("STOP", "item-over-budget", f"Item {code} {i['description']} is {money(i['previous'] + i['this'])} against {money(i['budget'])}.")
    if draw.closing < 0:
        add("STOP", "reserve-short", f"The request is {money(draw.total)}. The account has {money(draw.available)}. It is short by {money(-draw.closing)}. Leave out lines, or wait for more deposits.")
    elif draw.closing < minimum:
        add("STOP", "below-minimum-balance", f"The balance would be {money(draw.closing)}. The loan minimum is {money(cents(acct['minimum_balance']))}.")
    if program == "hud" and not project.get("narrative"):
        add("REVIEW", "narrative-missing", "HUD-9250 asks for a short text that says what the money is for and why the work is needed. Write it in narrative in project.json.")
    if program == "hud":
        # Handbook 4350.1, 4-11: the greater of 144 initial monthly deposits or $1,000 a unit. A target, not a mandate.
        monthly = project.get("initial_monthly_deposit")
        target = max(int(project.get("units") or 0) * 100_000, 144 * not_negative(monthly or 0, "initial_monthly_deposit"))
        if not project.get("units") or not monthly:
            add("REVIEW", "hud-target-unknown", "HUD's suggested minimum balance needs units and initial_monthly_deposit. It could not be worked out in full (Handbook 4350.1, 4-11).")
        if draw.closing < target:
            add("REVIEW", "hud-target-balance", f"The balance would be {money(draw.closing)}. HUD suggests at least {money(target)}, the greater of $1,000 a unit or 144 initial monthly deposits (Handbook 4350.1, 4-11).")
        if draw.total >= max(2_000_000, draw.available // 5):
            add("REVIEW", "hud-inspection", "This request is large enough that HUD may inspect first (Handbook 4350.1, 4-16).")
        if any(x["cents"] > 2_500_000 and len(x.get("bids", [])) < 3 for x in lines):
            add("REVIEW", "hud-bids", "A line is over $25,000. HUD may ask for copies of bids (Form HUD-9250 instructions).")
    if acct.get("minimum_request") and draw.total < cents(acct["minimum_request"], "reserve.minimum_request"):
        add("REVIEW", "below-minimum", f"The request is {money(draw.total)}, under the lender minimum.")
    return draw


def read_bids(x: dict, where: str) -> list[dict]:
    out = []
    for i, b in enumerate(x.get("bids") or [], 1):
        if not isinstance(b, dict) or not b.get("vendor") or not b.get("file"):
            raise DrawError(f"{where}: bid {i} needs vendor, amount and file")
        out.append({**b, "cents": not_negative(b.get("amount"), f"{where} bid {i}")})
    return out


def check_bids(add, x, bids, where):
    """HUD Handbook 4350.1, 4-15 D: at least three bids, and a reason when the lowest is not picked."""
    if len({key(b["vendor"]) for b in bids}) < 3 or len({b["file"] for b in bids}) < 3:
        add("STOP", "hud-three-bids", f"{where} is an advance. HUD asks for three bids from three vendors, each with its file (Handbook 4350.1, 4-15).")
        return
    picked = [b["cents"] for b in bids if key(b["vendor"]) == key(x.get("vendor"))]
    if x["cents"] not in picked:
        add("STOP", "advance-not-the-bid", f"{where} is {money(x['cents'])}. No bid from {x.get('vendor')} is for that amount.")
    elif x["cents"] > min(b["cents"] for b in bids):
        why = x.get("bid_reason")
        add("REVIEW" if why else "STOP", "not-the-lowest-bid", f"{where} is not the lowest bid. " + (f"Reason given: {why}" if why else "HUD asks why. Write it in bid_reason."))


def freeze_reserve(draw: ReserveDraw, history=(), **extra) -> dict:
    if not draw.ok:
        raise DrawError("This request has open STOP items. It cannot be frozen.")
    r = {"number": draw.number, "period_from": draw.date, "period_to": draw.date, "basis": "paid", "total": draw.total, "equity": 0, "loan": 0,
         "deposits": draw.deposits, "interest": draw.interest, "costs": [{k: x[k] for k in COST_KEYS if k in x} for x in draw.lines]}
    return seal(r, history, **extra)
