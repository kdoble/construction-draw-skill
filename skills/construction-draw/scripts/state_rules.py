"""Retainage limits on private work. Only statutes opened during research are listed.
See references/retainage.md for sources and what was not checked."""
from __future__ import annotations

import re

from engine import DrawError, PayApp, cents, day, money, rate, today

STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR GU VI AS MP".split())
CAPS = {
    "TN": (5, "Tenn. Code 66-34-103", "public and private work"), "CA": (5, "Cal. Civ. Code 8811", "contracts from 2026-01-01, with bond and low-rise residential exceptions"),
    "WA": (5, "RCW 60.30.010", "private work"), "OR": (5, "ORS 701.420", "private work"), "CO": (5, "C.R.S. 38-46-103", "check the contract size threshold"),
    "MA": (5, "M.G.L. c. 149, s. 29F", "prime contracts of $3,000,000 or more"), "MN": (5, "Minn. Stat. 337.10", "private work"),
    "MT": (5, "MCA 28-2-2110", "check the scope"), "NV": (5, "NRS 624.609", "private work"), "NY": (5, "N.Y. Gen. Bus. Law 756-c", "check the contract size threshold")}


def check_state(project: dict) -> list[dict]:
    """The state picks the waiver form and the retainage limit, so it must be real and match the address."""
    state = str(project.get("property", {}).get("state") or "")
    if state not in STATES:
        raise DrawError(f"property.state is {state!r}. Use a two letter state code in capitals, such as TN")
    seen = re.search(r"\b([A-Z]{2})\s+\d{5}(?:-\d{4})?\s*$", str(project.get("address") or "").strip())
    if seen and seen.group(1) in STATES and seen.group(1) != state:
        return [{"level": "STOP", "rule": "state-does-not-match", "text": f"The address is in {seen.group(1)}. property.state is {state}. The state picks the lien waiver form."}]
    return []


def check_retainage(project: dict, app: PayApp) -> tuple[list[dict], list[str]]:
    """Return findings, and notices that must print on the pay application."""
    state = project["property"]["state"]
    out, notices = [], []
    add = lambda level, rule, text: out.append({"level": level, "rule": rule, "text": text})
    want = project.get("retainage_required") or {}
    if want.get("work") is None or want.get("stored") is None:
        add("STOP", "retainage-rate-missing", "Write the retainage that the loan and the contract require in retainage_required (work, stored, clause). Use 0 only if they say none.")
    else:
        need = rate(want["work"], "retainage_required.work"), rate(want["stored"], "retainage_required.stored")
        change = app.rate_change
        groups = {}  # one finding for all lines with the same rates
        for x in app.lines:
            groups.setdefault((x.rate_work, x.rate_stored), []).append(x)
        for same in groups.values():
            x, names = same[0], ", ".join(y.id for y in same)
            who = f"Line {names} holds" if len(same) == 1 else "Every line holds" if len(same) == len(app.lines) else f"Lines {names} hold"
            if x.rate_work < need[0] or x.rate_stored < need[1]:
                ok = all(change.get(k) for k in ("approved_by", "date", "reason")) and day(change["date"], "retainage_change.date") <= today()
                add("REVIEW" if ok else "STOP", "retainage-too-low", f"{who} {x.rate_work}% on work and {x.rate_stored}% on stored material. The loan or contract requires {need[0]}% and {need[1]}%. "
                    + (f"Approved by {change['approved_by']} on {change['date']}: {change['reason']}" if ok else "If the lender or owner approved less, or released it at the end of the job, write who approved it in retainage_change. See references/retainage.md."))
            elif x.rate_work > need[0] or x.rate_stored > need[1]:
                add("REVIEW", "retainage-too-high", f"{who} {x.rate_work}% on work and {x.rate_stored}% on stored material. Only {need[0]}% and {need[1]}% are required. Check the rate.")
    top = max((max(x.rate_work, x.rate_stored) for x in app.lines), default=0)
    if state in CAPS:
        cap, cite, scope = CAPS[state]
        signed = str(project.get("contractor", {}).get("contract_date") or "")
        if top > cap and state == "CA" and signed and signed < "2026-01-01":
            add("REVIEW", "retainage-old-contract", f"Retainage is {top}%. {cite} limits it to {cap}% for contracts from 2026-01-01. This contract is dated {signed}. Ask counsel.")
        elif top > cap:
            why = project.get("retainage_exception")
            add("REVIEW" if why else "STOP", "retainage-over-cap", f"Retainage is {top}%. {cite} limits it to {cap}% ({scope}). " + (f"Reason given: {why}. Ask counsel if that exception applies." if why else "If an exception applies, write it in retainage_exception."))
    elif state == "TX":
        add("REVIEW", "texas-reserved-funds", "Texas makes the owner reserve 10% for lien claimants until 30 days after completion (Prop. Code 53.101).")
    else:
        add("REVIEW", "retainage-cap-not-checked", f"The retainage limit for {state or 'this state'} was not checked. Ask counsel.")
    if state == "TN" and app.contract_to_date >= 50_000_000 and app.retainage > 0:
        esc = project.get("contractor", {}).get("retainage_escrow") or {}
        if not esc.get("bank") or esc.get("deposited") is None:
            add("STOP", "tennessee-escrow", "Tennessee contracts of $500,000 or more need retainage in escrow. The pay application must name the bank and the amount deposited (Tenn. Code 66-34-104).")
        else:
            held = cents(esc["deposited"], "retainage_escrow.deposited")
            if held < app.retainage:
                add("STOP", "tennessee-escrow-short", f"Retainage held is {money(app.retainage)}. The escrow account shows {money(held)}.")
            notices.append(f"Retainage escrow notice (Tenn. Code 66-34-104). Bank: {esc['bank']}. Amount deposited: {money(held)}. Account number, written by hand: ____________________")
    return out, notices
