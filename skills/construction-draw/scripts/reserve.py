"""Replacement reserve and repair escrow draws on a permanent loan."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from engine import DrawError, cents, money
from owner import day, key, verify_frozen, _digest

PROGRAMS = ("fannie", "freddie", "hud", "other")
KINDS = ("replacement_reserve", "repair_escrow")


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

    @property
    def total(self): return sum(x["cents"] for x in self.lines)
    @property
    def available(self): return self.opening + self.deposits + self.interest - self.previous
    @property
    def closing(self): return self.available - self.total
    @property
    def ok(self): return not any(f["level"] == "STOP" for f in self.findings)


def line_total(x: dict, where: str) -> int:
    """quantity x unit price, plus labor and tax. Must come to whole cents."""
    qty = Decimal(str(x.get("quantity", 1)))
    if not qty.is_finite() or qty <= 0:
        raise DrawError(f"{where}: quantity must be more than zero")
    goods = qty * cents(x.get("unit_price", 0), f"{where} unit_price")
    if goods != goods.to_integral_value():
        raise DrawError(f"{where}: quantity x unit price is not a whole number of cents")
    return int(goods) + cents(x.get("labor", 0), f"{where} labor") + cents(x.get("tax", 0), f"{where} tax")


def build_reserve(project: dict, data: dict, history: list[dict]) -> ReserveDraw:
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
        items[code] = {"description": i["description"], "budget": cents(i["budget"], f"item {code}"), "previous": 0, "this": 0, "deadline": i.get("deadline")}
    seen, last = {}, None
    for h in history:
        verify_frozen(h)
        last = h
        for c in h["costs"]:
            if c["code"] in items:
                items[c["code"]]["previous"] += c["cents"]
            seen.setdefault((key(c["vendor"]), key(c["invoice"])), []).append((h["number"], c["cents"]))
    number, when = int(data["number"]), day(data["date"], "date")
    if number != (last["number"] + 1 if last else 1):
        add("STOP", "number-sequence", f"This is request {number}. The history says it must be {last['number'] + 1 if last else 1}.")
    if last and when <= date.fromisoformat(last["period_to"]):
        add("STOP", "period-sequence", f"The request date {when} is not after the last request, {last['period_to']}.")
    if program == "hud" and last and (when - date.fromisoformat(last["period_to"])).days < 90 and not data.get("emergency"):
        add("REVIEW", "hud-quarterly", "HUD asks owners not to request more than once a quarter, except in an emergency (Handbook 4350.1, 4-15).")

    vendors = {key(v["name"]): v for v in project.get("vendors", [])}
    lines, inside, invoices, advance_total = [], defaultdict(list), defaultdict(int), 0
    for n, raw in enumerate(data["lines"], 1):
        x = dict(raw)
        where = f"line {n} ({x.get('description', 'no description')})"
        x["code"], x["cents"] = str(x.get("code")), cents(x.get("amount"), f"{where} amount")
        lines.append(x)
        worked = line_total(x, where)
        if worked != x["cents"]:
            add("STOP", "line-math", f"{where}: quantity, price, labor and tax come to {money(worked)}. The line says {money(x['cents'])}.")
        if x["cents"] <= 0:
            add("STOP", "line-not-positive", f"{where} must be more than zero.")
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
        if x.get("routine"):
            add("STOP", "routine-maintenance", f"{where} is routine maintenance. That is an operating cost, not a reserve cost.")
        if not x.get("location"):
            add("STOP", "location-missing", f"{where} has no unit or building. An inspector cannot find it.")
        if x.get("advance"):
            advance_total += x["cents"]
            if program != "hud":
                add("STOP", "work-not-complete", f"{where} is an advance. This lender pays for finished work.")
            elif len(x.get("bids", [])) < 3:
                add("STOP", "hud-three-bids", f"{where} is an advance. HUD asks for three bids (Handbook 4350.1, 4-15).")
            continue
        if not x.get("completed"):
            add("STOP", "work-not-complete", f"{where} has no completion date.")
        elif day(x["completed"], f"{where} completed") > when:
            add("STOP", "work-not-complete", f"{where} is finished after the request date.")
        if not x.get("photo"):
            add("REVIEW", "photo-missing", f"{where} has no photo.")
        if not x.get("invoice"):
            add("STOP", "invoice-number-missing", f"{where} has no invoice number.")
            continue
        vk = key(x.get("vendor"))
        ik = (vk, key(x["invoice"]))
        if vk not in vendors:
            add("STOP", "vendor-not-set-up", f"{where}: {x.get('vendor')} is not in the vendor list.")
        invoices[ik] += x["cents"]
        inside[ik + (x["code"], key(x.get("location")), x["cents"])].append(n)
        for w, amount in seen.get(ik, []):
            add("REVIEW" if x.get("repeat_reason") else "STOP", "invoice-drawn-before", f"{where}: invoice {x['invoice']} had {money(amount)} in request {w}.")
        d = day(x.get("invoice_date"), f"{where} invoice_date")
        if d > when:
            add("STOP", "invoice-after-period", f"{where} is dated {d}, after the request.")
        elif (when - d).days > 365:
            add("REVIEW", "invoice-old", f"{where} is dated {d}, more than a year ago. Check the year.")
    for k, rows in inside.items():
        if len(rows) > 1:
            add("STOP", "invoice-twice-in-draw", f"Lines {', '.join(map(str, rows))} are the same invoice, item, location and amount.")

    # Documents are judged on the whole invoice, so splitting one does not avoid the rule.
    per_vendor = defaultdict(int)
    for x in lines:
        if x.get("advance") or not x.get("invoice"):
            continue
        ik = (key(x.get("vendor")), key(x["invoice"]))
        over, pay = invoices[ik] > threshold or program != "fannie", x.get("payment") or {}
        level, tail = ("STOP", "") if over else ("REVIEW", " It is under the loan's document threshold. Keep it on file.")
        if not x.get("file"):
            add(level, "invoice-file-missing", f"{x['description']}: no invoice file.{tail}")
        if not (pay.get("ref") and pay.get("date")) and not x.get("joint_check"):
            add(level, "payment-proof-missing", f"{x['description']}: no proof of payment.{tail}")
        if (program == "fannie" and invoices[ik] > threshold) or (program != "fannie" and acct.get("lien_waivers", True) and invoices[ik] > threshold):
            per_vendor[ik[0]] += x["cents"]
    required = [{"vendor": vendors[v]["name"], "kind": "unconditional", "for": "current", "cents": amt, "through": str(when)}
                for v, amt in per_vendor.items() if v in vendors and vendors[v].get("lien_rights") is not False]

    draw = ReserveDraw(number, str(when), kind, program, items, lines, cents(acct["opening_balance"], "reserve.opening_balance"),
                       cents(data.get("deposits", 0), "deposits"), cents(data.get("interest", 0), "interest"), sum(h["total"] for h in history), threshold, findings, required)
    from owner import check_waivers
    check_waivers(add, required, data.get("waivers", []))
    if "stated_total" in data and cents(data["stated_total"], "stated_total") != draw.total:
        add("STOP", "stated-total", f"The stated total is {money(cents(data['stated_total']))}. The lines add to {money(draw.total)}.")
    if data.get("lender_balance") is not None and cents(data["lender_balance"], "lender_balance") != draw.available:
        add("STOP", "balance-does-not-tie", f"The lender shows {money(cents(data['lender_balance']))}. The account roll gives {money(draw.available)}.")
    for code, i in items.items():
        if i["previous"] + i["this"] > i["budget"]:
            add("STOP", "item-over-budget", f"Item {code} {i['description']} is {money(i['previous'] + i['this'])} against {money(i['budget'])}.")
    if draw.closing < 0:
        add("STOP", "reserve-short", f"The request is {money(draw.total)}. The account has {money(draw.available)}.")
    elif acct.get("minimum_balance") and draw.closing < cents(acct["minimum_balance"], "reserve.minimum_balance"):
        add("STOP", "below-minimum-balance", f"The balance would be {money(draw.closing)}. The loan minimum is {money(cents(acct['minimum_balance']))}.")
    if program == "hud":
        if project.get("units") and draw.closing < int(project["units"]) * 100_000:
            add("REVIEW", "hud-target-balance", f"The balance would be under HUD's suggested $1,000 a unit ({money(int(project['units']) * 100_000)}).")
        if draw.total >= max(2_000_000, draw.available // 5):
            add("REVIEW", "hud-inspection", "This request is large enough that HUD may inspect first (Handbook 4350.1, 4-16).")
        if any(x["cents"] > 2_500_000 and len(x.get("bids", [])) < 3 for x in lines):
            add("REVIEW", "hud-bids", "A line is over $25,000. HUD may ask for copies of bids (Form HUD-9250 instructions).")
    if acct.get("minimum_request") and draw.total < cents(acct["minimum_request"], "reserve.minimum_request"):
        add("REVIEW", "below-minimum", f"The request is {money(draw.total)}, under the lender minimum.")
    return draw


def freeze_reserve(draw: ReserveDraw) -> dict:
    if not draw.ok:
        raise DrawError("This request has open STOP items. It cannot be frozen.")
    r = {"number": draw.number, "period_from": draw.date, "period_to": draw.date, "basis": "paid", "total": draw.total, "equity": 0, "loan": 0,
         "costs": [{"vendor": x.get("vendor"), "invoice": x.get("invoice"), "invoice_date": x.get("invoice_date"), "code": x["code"], "cents": x["cents"]} for x in draw.lines]}
    r["sha256"] = _digest(r)
    return r
