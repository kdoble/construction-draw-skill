"""Every field that the tool reads. A field that is not here is refused, so a typing mistake is never ignored.

Kinds: t text, m money, b true or false, d date, p percent, q number, i whole number, x any value.
Names that start with note or _ are for the user. The tool does not read them.
"""
from __future__ import annotations

import difflib
import re
from decimal import Decimal, InvalidOperation

from engine import DrawError, cents, day, flag, rate

WHO = {"approved_by": "t", "date": "d", "reason": "t"}
PAYMENT = {"ref": "t", "date": "d", "cleared": "d", "file": "t", "amount": "m"}
PARTY = {"name": "t", "address": "t", "phone": "t", "customer": "t", "paid_by": "t", "work": "t", "formerly": ["t"]}
PROJECT = {
    "type": "t", "name": "t", "address": "t", "borrower": "t", "owner": "t", "lender": "t", "loan_number": "t", "architect": "t",
    "property": {"city": "t", "county": "t", "state": "t", "legal": "t", "residential": "b"},
    "contractor": {**PARTY, "contract_date": "d", "final": "b", "retainage_escrow": {"bank": "t", "deposited": "m"}},
    "vendors": [{**PARTY, "w9": "b", "coi_expires": "d", "lien_rights": "b", "related_party": "b", "final": "b", "final_reason": "s"}],
    "required_documents": [{"name": "t", "clause": "t", "draws": ["i"]}], "official_forms": ["t"], "lender_forms": [{"form": "t", "map": "t"}], "terms_change": WHO, "photos_required": "b",
    "starting_point": {"draw": "i", "period_to": "d", "equity": "m", "loan": "m", "drawn": [{"code": "t", "amount": "m"}], "invoices": [{"vendor": "t", "invoice": "t", "amount": "m"}], "source": "t"},
    # construction and contractor
    "budget_stated_total": "m",
    "loan": {"amount": "m", "equity": "m", "equity_first": "b", "minimum_draw": "m", "days_between_draws": "i"},
    "budget": [{"code": "t", "description": "t", "category": "t", "original": "m"}],
    "budget_changes": [{"from": "t", "to": "t", "amount": "m", **WHO, "new_money": "b"}],
    "retainage_required": {"work": "p", "stored": "p", "clause": "t"}, "retainage_exception": "t", "cost_to_complete": "m", "cost_to_complete_reason": "t",
    # reserve
    "program": "t", "kind": "t", "loan_balance": "m", "loan_date": "d", "units": "i", "fha_number": "t", "initial_monthly_deposit": "m", "narrative": "t",
    "reserve": {"opening_balance": "m", "minimum_balance": "m", "minimum_request": "m", "document_threshold": "m", "days_between_requests": "i", "lien_waivers": "b"},
    "items": [{"code": "t", "description": "t", "budget": "m", "deadline": "d"}]}
ROW = {"vendor": "t", "invoice": "t", "invoice_date": "d", "code": "t", "amount": "m", "file": "t", "photo": "t", "payment": PAYMENT, "description": "t", "repeat_reason": "t", "paper_reason": "t"}
DRAW = {
    "number": "i", "stated_total": "m", "previous_paid": ["t"], "forms": {"*": {"fields": {"*": "x"}}},
    "documents": [{"name": "t", "file": "t", "sent_by": "t"}],
    "waivers": [{"vendor": "t", "kind": "t", "for": "t", "amount": "m", "through": "d", "signed": "b", "file": "t", "paper_reason": "t"}],
    "excluded": [{"file": "t", "vendor": "t", "invoice": "t", "amount": "m", "reason": "t"}]}
CONSTRUCTION = {**DRAW, "period_from": "d", "period_to": "d", "basis": "t", "costs": [{**ROW, "pay_app": "b", "credit_for": "t", "no_pay_app_reason": "t", "retainage": "m", "no_retainage_reason": "t"}],
                "last_draw_paid": {"loan_paid": "m", "reason": "t", "ask_again": "b", "vendor": "t", "split": [{"vendor": "t", "amount": "m"}]}}
RESERVE = {
    **DRAW, "date": "d", "deposits": "m", "interest": "m", "lender_balance": "m", "lender_balance_file": "t", "lender_balance_date": "d", "emergency": "b",
    "lines": [{**ROW, "location": "t", "quantity": "q", "unit_price": "m", "labor": "m", "tax": "m", "freight": "m", "completed": "d", "routine": "b", "why": "t", "approval": "t", "advance": "b",
               "installations": [{"unit": "t", "equipment_id": "t", "photo": "t"}],
               "bids": [{"vendor": "t", "amount": "m", "file": "t"}], "bid_reason": "t", "energy_efficient": "b", "energy_reason": "t"}]}
PAY_APP = {
    "number": "i", "period_to": "d", "original_contract": "m", "previous_certificates": "m", "retainage": {"work": "p", "stored": "p"}, "retainage_change": WHO,
    "change_orders": [{"number": "t", "description": "t", "amount": "m", "status": "t", "approved_by": "t", "date": "d"}],
    "lines": [{"id": "t", "description": "t", "scheduled": "m", "previous": "m", "this_period": "m", "stored": "m", "change_order": "b", "order_number": "t",
               "materials": {"opening": "m", "purchased": "m", "installed": "m", "verified_by": "t", "evidence": "t"},
               "retainage_work": "p", "retainage_stored": "p"}]}
LOAN_ONLY = ("loan", "budget", "budget_changes", "budget_stated_total", "cost_to_complete", "cost_to_complete_reason")
WORK_ONLY = ("starting_point", "retainage_required", "retainage_exception")
RESERVE_ONLY = ("program", "kind", "loan_balance", "loan_date", "units", "fha_number", "initial_monthly_deposit", "narrative", "reserve", "items")
without = lambda *names: {k: v for k, v in PROJECT.items() if k not in names}
PROJECTS = {"construction": without(*RESERVE_ONLY), "contractor": without(*RESERVE_ONLY, *LOAN_ONLY), "reserve": without(*LOAN_ONLY, *WORK_ONLY)}
DRAWS = {"construction": CONSTRUCTION, "contractor": DRAW, "reserve": RESERVE}


def leaf(kind, v, where):
    if kind == "b":
        flag({"value": v}, "value", where)
    elif kind == "m":
        cents(v, where)
    elif kind == "d":
        if v != "":
            day(v, where)
    elif kind == "p":
        rate(v, where)
    elif kind in ("q", "i"):
        try:
            n = Decimal(str(v))
        except InvalidOperation:
            n = None
        if isinstance(v, bool) or n is None or not n.is_finite() or n < 0 or n.adjusted() > 12 or (kind == "i" and n != int(n)):
            raise DrawError(f"{where}: {v!r} is not a {'whole ' if kind == 'i' else ''}number. Write it without commas or words")
    elif kind == "t":
        if isinstance(v, (bool, dict, list)):
            raise DrawError(f"{where} must be text")
        if re.search(r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]", str(v)):
            raise DrawError(f"{where} holds a character that cannot be printed")
        limit = 5000 if where.endswith("narrative") else 200 if where.endswith(("name", "vendor", "invoice", "code", " id")) else 1000
        if len(str(v)) > limit:
            raise DrawError(f"{where} has {len(str(v))} characters. The most that fits is {limit}")


def validate(value, shape, where: str):
    if value is None:
        return
    if isinstance(shape, str):
        return leaf(shape, value, where)
    if isinstance(shape, list):
        if not isinstance(value, list):
            raise DrawError(f"{where} must be a list in square brackets")
        for i, v in enumerate(value, 1):
            if v is None:
                raise DrawError(f"{where} {i} is empty")
            validate(v, shape[0], f"{where} {i}")
        return
    if not isinstance(value, dict):
        raise DrawError(f"{where} must be a group of fields in curly brackets")
    for k, v in value.items():
        if k.startswith(("_", "note")):
            continue
        if k not in shape and "*" not in shape:
            near = [n for n in shape if n.startswith(k + "_")] or difflib.get_close_matches(k, shape, 3)
            raise DrawError(f"{where}: the tool does not know the field {k!r}." + (f" Did you mean {' or '.join(near)}?" if near else "") + " See references/data-format.md, and check that the field belongs to this type of job")
        validate(v, shape.get(k, shape.get("*")), f"{where} {k}")
