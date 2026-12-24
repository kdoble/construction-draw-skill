"""Retainage limits on private work. Only statutes opened during research are listed.
See references/retainage.md for sources and what was not checked."""
from __future__ import annotations

from engine import DrawError, PayApp, cents, money

CAPS = {
    "TN": (5, "Tenn. Code 66-34-103", "public and private work"), "CA": (5, "Cal. Civ. Code 8811", "contracts from 2026-01-01, with bond and low-rise residential exceptions"),
    "WA": (5, "RCW 60.30.010", "private work"), "OR": (5, "ORS 701.420", "private work"), "CO": (5, "C.R.S. 38-46-103", "check the contract size threshold"),
    "MA": (5, "M.G.L. c. 149, s. 29F", "prime contracts of $3,000,000 or more"), "MN": (5, "Minn. Stat. 337.10", "private work"),
    "MT": (5, "MCA 28-2-2110", "check the scope"), "NV": (5, "NRS 624.609", "private work"), "NY": (5, "N.Y. Gen. Bus. Law 756-c", "check the contract size threshold")}


def check_retainage(project: dict, app: PayApp) -> tuple[list[dict], list[str]]:
    """Return findings, and notices that must print on the pay application."""
    state = str(project.get("property", {}).get("state") or "").upper()
    out, notices = [], []
    add = lambda level, rule, text: out.append({"level": level, "rule": rule, "text": text})
    top = max((max(x.rate_work, x.rate_stored) for x in app.lines), default=0)
    if state in CAPS:
        cap, cite, scope = CAPS[state]
        if top > cap and not project.get("retainage_exception"):
            add("STOP", "retainage-over-cap", f"Retainage is {top}%. {cite} limits it to {cap}% ({scope}). If an exception applies, write it in retainage_exception.")
    elif state == "TX":
        add("REVIEW", "texas-reserved-funds", "Texas makes the owner reserve 10% for lien claimants until 30 days after completion (Prop. Code 53.101).")
    else:
        add("REVIEW", "retainage-cap-not-checked", f"The retainage limit for {state or 'this state'} was not checked. Ask counsel.")
    if state == "TN" and app.contract_to_date >= 50_000_000:
        esc = project.get("contractor", {}).get("retainage_escrow") or {}
        if not esc.get("bank") or esc.get("deposited") is None:
            add("STOP", "tennessee-escrow", "Tennessee contracts of $500,000 or more need retainage in escrow. The pay application must name the bank and the amount deposited (Tenn. Code 66-34-104).")
        else:
            held = cents(esc["deposited"], "retainage_escrow.deposited")
            if held < app.retainage:
                add("STOP", "tennessee-escrow-short", f"Retainage held is {money(app.retainage)}. The escrow account shows {money(held)}.")
            notices.append(f"Retainage escrow notice (Tenn. Code 66-34-104). Bank: {esc['bank']}. Amount deposited: {money(held)}. Account number, written by hand: ____________________")
    return out, notices
