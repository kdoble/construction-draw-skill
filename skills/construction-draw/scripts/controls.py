"""Reconciliation of field records to billed amounts. All money is in cents."""
import re
from collections import defaultdict
from decimal import Decimal

from engine import cents, money


def norm(value):
    return " ".join(str(value or "").casefold().split())


def code(value):
    return re.sub(r"[\W_]", "", norm(value))


def check_schedule(app, prior, raw, add):
    before = {x.id: x for x in prior.lines} if prior else {}
    app.purchase_refs = set(getattr(prior, "purchase_refs", ()))
    orders, totals = {}, defaultdict(int)
    for order in app.other_changes:
        number = norm(order.get("number"))
        if not number or number in orders:
            add("STOP", "order-match", "Every order needs a unique number across all statuses.")
        orders[number] = order
    for line, data in zip(app.lines, raw):
        old = before.get(line.id)
        opening = old.stored if old else 0
        stock = data.get("materials") or {}
        declared = cents(stock["opening"]) if "opening" in stock else opening
        if not prior and app.number > 1:
            opening = declared
            if (stock or line.stored) and "opening" not in stock:
                add("STOP", "materials-roll", f"Line {line.id}: document opening stock from the prior certificate.")
        if declared != opening or declared < 0:
            add("STOP", "materials-roll", f"Line {line.id}: opening stock must tie to the prior application.")
        if opening or line.stored or stock:
            bought = cents(stock.get("purchased", 0))
            used = cents(stock.get("installed", 0))
            ref = code(stock.get("evidence"))
            if bought > 0:
                if not ref or ref in app.purchase_refs:
                    add("STOP", "materials-roll", f"Line {line.id}: missing or reused purchase reference.")
                app.purchase_refs.add(ref)
            if (not {"purchased", "installed"} <= stock.keys() or
                    not all(norm(stock.get(k)) for k in ("evidence", "verified_by")) or
                    min(bought, used) < 0 or used > max(0, line.this_period) or
                    opening + bought - used != line.stored):
                add("STOP", "materials-roll", f"Line {line.id}: opening {money(opening)} plus purchases {money(bought)} less installed {money(used)} must equal stored {money(line.stored)}. Include installation in current work and give the evidence reference and verifier.")
        if not line.change_order:
            if (data.get("order_number") or (old and (old.change_order or norm(old.description) != norm(line.description)))
                    or re.fullmatch(r"co[\s#-]*\d+", norm(line.id))
                    or any(norm(line.description) and norm(line.description) == norm(o.get("description")) for o in orders.values())):
                add("STOP", "order-match", f"Line {line.id}: change order classified as original work.")
            continue
        inferred = re.fullmatch(r"co[\s#-]*(.+)", norm(line.id))
        number = norm(data.get("order_number")) or (inferred[1] if inferred else "")
        line.order_number = number
        order = orders.get(number, {})
        if order and line.scheduled * cents(order.get("amount")) < 0:
            add("STOP", "order-match", f"Line {line.id}: a credit and an addition need separate approvals.")
        scope = norm(order.get("description"))
        description = norm(line.description)
        prefix = rf"^(?:change order|co)\s*#?{re.escape(number)}\s*[,.: -]+\s*"
        if (order.get("status") != "approved" or not scope or
                (description != scope and re.sub(prefix, "", description) != scope) or
                (inferred and inferred[1] != number) or
                (old and getattr(old, "order_number", "") != number)):
            add("STOP", "order-match", f"Line {line.id}: match the approved order number and exact scope.")
        totals[number] += line.scheduled
    if prior:
        for previous in prior.other_changes:
            if previous["status"] == "pending" and norm(previous["number"]) not in orders:
                add("STOP", "order-match", f"Pending order {previous['number']} disappeared. Record its current status.")
    for number, order in orders.items():
        if order["status"] != "approved":
            continue
        amount = cents(order["amount"])
        if totals.get(number) != amount and (number in totals or (order.get("date") and norm(order.get("approved_by")))):
            add("STOP", "order-match", f"Order {number}: scheduled {money(totals[number])}, approved {money(amount)}.")
        if prior and any(norm(c.get("number")) == number and c["status"] == "approved" and
                         norm(c.get("description")) != norm(order.get("description")) for c in prior.other_changes):
            add("STOP", "order-match", f"Order {number}: scope changed after approval.")


def installations(row, where, equipment, units, add):
    location = norm(row.get("location"))
    records = row.get("installations") or []
    prefix = re.search(r"(?:\b(?:units?|apartments?|apts?\.?)(?=\s|#|\d|$)|#)\s*#?\s*", location)
    if not prefix and re.fullmatch(r"\d[\w-]*(?:\s*,\s*[\w-]+)*", location):
        prefix = re.match("", location)
    if not prefix and not records:
        return
    names = [code(x) for x in location[prefix.end():].split(",")] if prefix else []
    actual = [code(entry.get("unit")) for entry in records]
    if (not actual or not all(actual) or len(actual) != len(set(actual)) or
            Decimal(str(row.get("quantity", 1))) != len(actual) or
            (prefix and sorted(names) != sorted(actual))):
        add("STOP", "unit-register", f"{where}: match invoice quantity to distinct installations and the comma-separated unit list.")
    for unit, entry in zip(actual, records):
        tag = code(entry.get("equipment_id"))
        pair = (code(row["code"]), unit)
        if not tag or tag in equipment or pair in units:
            add("STOP", "unit-register", f"{where}: check unit {unit}, unique equipment ID and photo. Each unit counts once per item.")
        equipment.add(tag)
        units.add(pair)


def forecast(draw, project, app, add=None):
    remaining = sum(b.balance for b in draw.budget if b.category == "contingency")
    hard = sum(b.revised for b in draw.budget if b.category == "hard")
    committed = app.original_contract + sum(cents(c["amount"]) for c in app.other_changes
                if c["status"] == "approved" and c.get("date") and norm(c.get("approved_by"))) if app else 0
    unfunded = max(0, committed - hard)
    if unfunded and add:
        add("REVIEW", "contract-budget", f"Signed contract exceeds the hard cost budget by {money(unfunded)}. Confirm the source.")
    pending = sum(max(0, cents(c.get("amount"))) for c in (app.other_changes if app else [])
                  if c["status"] == "pending")
    # Undrawn budget already includes contingency. A supplied estimate excludes
    # both pending orders and unused contingency.
    explicit = project.get("cost_to_complete") is not None
    base = cents(project["cost_to_complete"]) if explicit else draw.balance_to_fund - remaining + unfunded
    need = base + pending
    headroom = draw.sources_left - need
    if headroom < 0 and add:
        add("REVIEW", "pending-shortfall", f"Projected shortfall {money(-headroom)} if pending additions proceed. Confirm funding before approval.")
    return [
        f"Contingency remaining {money(remaining)} | Contract over budget {money(unfunded)} | Pending additions {money(pending)} | If covered by contingency {money(remaining - pending - unfunded)}",
        f"Cost to finish ({'owner estimate' if explicit else 'undrawn budget excluding contingency'}) {money(base)} | With pending additions {money(need)} | Funds remaining {money(draw.sources_left)}",
        ("Projected funding shortfall " + money(-headroom) if headroom < 0 else "Projected funds after completion " + money(headroom)),
        "Scenario only. Excludes pending credits. Confirm remaining costs and funding before approval."
    ]
