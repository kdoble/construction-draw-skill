"""Money engine for construction pay applications.

All money is integer cents. Retainage is computed per line, then summed, so the
summary always ties to the continuation sheet. No third party packages.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path


class DrawError(ValueError):
    """The input cannot be used. The message says which field and why."""


def cents(value, where="amount") -> int:
    """Parse dollars to integer cents. Refuses blanks, NaN and sub-cent values."""
    if isinstance(value, bool) or value is None:
        raise DrawError(f"{where}: missing or not a number")
    text = re.sub(r"^([(\-\s]*)\$", r"\1", str(value).strip())  # only in front: 1$2 is not 12
    if "," in text and not re.fullmatch(r"[(\-\s]*\d{1,3}(?:,\d{3})+(?:\.\d*)?[\s)]*", text):
        raise DrawError(f"{where}: {value!r} has a comma in the wrong place. Write it like 18,000.00")
    text = text.replace(",", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise DrawError(f"{where}: {value!r} is not a dollar amount") from None
    if not amount.is_finite():
        raise DrawError(f"{where}: {value!r} is not a finite amount")
    if amount and amount.adjusted() > 12:
        raise DrawError(f"{where}: {str(value)[:30]!r} is too large")
    scaled = amount * 100
    if scaled != scaled.to_integral_value():
        raise DrawError(f"{where}: {value!r} has a fraction of a cent")
    return int(scaled)


def day(value, where) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise DrawError(f"{where}: {value!r} is not a YYYY-MM-DD date") from None


def today() -> date:
    return date.today()


def flag(record: dict, name: str, where: str) -> bool:
    """A yes or no field. The text "false" must never count as yes."""
    value = record.get(name, False)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise DrawError(f"{where}: {name} must be true or false, without quotes")
    return value


def period_end(add, value: date):
    """Contractors may bill to the end of the month. A date further ahead is a mistake."""
    ahead = (value - today()).days
    if ahead > 31:
        add("STOP", "period-in-future", f"The period or request date {value} is {ahead} days from now.")
    elif ahead > 0:
        add("REVIEW", "period-not-over", f"The period or request date {value} has not come yet. Make sure that the work billed is done.")


def rate(value, where="rate") -> Decimal:
    """Parse a percent such as 10 or 7.5. 0.10 is refused as a likely mistake."""
    try:
        pct = Decimal(str(value).strip().rstrip("%"))
    except InvalidOperation:
        raise DrawError(f"{where}: {value!r} is not a percent") from None
    if not pct.is_finite() or pct < 0 or pct > 100:
        raise DrawError(f"{where}: {value!r} must be from 0 to 100")
    if 0 < pct < 1:
        raise DrawError(f"{where}: {str(value)} looks like a fraction. Write 10 for 10 percent, not 0.10")
    return pct


def pct_of(amount: int, pct: Decimal) -> int:
    return int((Decimal(amount) * pct / 100).quantize(Decimal(1), ROUND_HALF_UP))


def money(c: int) -> str:
    """Accounting format: negatives in parentheses."""
    body = f"{abs(c) // 100:,}.{abs(c) % 100:02d}"
    return f"({body})" if c < 0 else body


@dataclass
class Line:
    id: str
    description: str
    scheduled: int
    previous: int      # work completed in earlier applications
    this_period: int   # work completed this period, incl. stored material now installed
    stored: int        # material stored now and not yet installed
    retainage: int = 0
    rate_work: Decimal = Decimal(0)
    rate_stored: Decimal = Decimal(0)
    change_order: bool = False
    order_number: str = ""

    @property
    def completed(self) -> int:
        return self.previous + self.this_period + self.stored

    @property
    def balance(self) -> int:
        return self.scheduled - self.completed

    @property
    def percent(self) -> Decimal:
        if self.scheduled == 0:
            return Decimal(0)
        return (Decimal(self.completed) * 100 / self.scheduled).quantize(Decimal("0.1"), ROUND_HALF_UP)


@dataclass
class PayApp:
    number: int
    period_to: str
    original_contract: int
    change_orders: int
    lines: list[Line]
    previous_certificates: int
    approved: dict = field(default_factory=dict)
    rate_change: dict = field(default_factory=dict)
    findings: list[dict] = field(default_factory=list)
    other_changes: list[dict] = field(default_factory=list)  # every change order as entered, for the printed page

    @property
    def contract_to_date(self) -> int:
        return self.original_contract + self.change_orders

    @property
    def completed_and_stored(self) -> int:
        return sum(x.completed for x in self.lines)

    @property
    def retainage(self) -> int:
        return sum(x.retainage for x in self.lines)

    @property
    def earned_less_retainage(self) -> int:
        return self.completed_and_stored - self.retainage

    @property
    def payment_due(self) -> int:
        return self.earned_less_retainage - self.previous_certificates

    @property
    def balance_to_finish(self) -> int:
        return self.contract_to_date - self.earned_less_retainage

    @property
    def ok(self) -> bool:
        return not any(f["level"] == "STOP" for f in self.findings)


def once(pairs, where) -> dict:
    """JSON lets a field be written twice, and quietly keeps the last one."""
    out = dict(pairs)
    if len(out) != len(pairs):
        names = [k for k, _ in pairs]
        raise DrawError(f"{where}: {next(k for k in names if names.count(k) > 1)!r} is written twice in the same place. Keep the right one")
    return out


def load(path) -> dict:
    where = "/".join(Path(path).parts[-3:])
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh, parse_float=Decimal, object_pairs_hook=lambda pairs: once(pairs, where))
    except FileNotFoundError:
        raise DrawError(f"{where} is not there. Looked for {path}. Check the folder name, or write the file first. See references/data-format.md") from None
    except UnicodeDecodeError:
        raise DrawError(f"{where} was not saved as UTF-8 text. Open it, save it again with the encoding UTF-8, and run this again") from None
    except json.JSONDecodeError as e:
        raise DrawError(f"{where}, line {e.lineno}: this is not valid JSON ({e.msg}). Look for a missing or extra comma or quote near that line") from None


def build_pay_app(data: dict, prior: PayApp | None = None, first: int = 1) -> PayApp:
    """Build and check one pay application from plain data. first is its number when no earlier one is on file."""
    for key in ("number", "period_to", "original_contract", "retainage", "lines"):
        if key not in data:
            raise DrawError(f"pay_app.json: {key} is missing." + (' Write it as {"work": 10, "stored": 10}, in percent' if key == "retainage" else " See references/data-format.md"))
    work_rate = rate(data["retainage"].get("work"), "retainage.work")
    stored_rate = rate(data["retainage"].get("stored"), "retainage.stored")
    lines, seen = [], set()
    for raw in data["lines"]:
        lid = str(raw.get("id", "")).strip()
        if not lid:
            raise DrawError("line: id is missing")
        if lid in seen:
            raise DrawError(f"line {lid}: id is used twice")
        seen.add(lid)
        line = Line(lid, str(raw.get("description", "")).strip(),
                    *(cents(raw.get(k), f"line {lid}.{k}")
                      for k in ("scheduled", "previous", "this_period", "stored")))
        lw = rate(raw["retainage_work"], f"line {lid}.retainage_work") if "retainage_work" in raw else work_rate
        ls = rate(raw["retainage_stored"], f"line {lid}.retainage_stored") if "retainage_stored" in raw else stored_rate
        line.rate_work, line.rate_stored, line.change_order = lw, ls, flag(raw, "change_order", f"line {lid}")
        line.retainage = pct_of(line.previous + line.this_period, lw) + pct_of(line.stored, ls)
        lines.append(line)
    cos, approved, unsigned, ahead = 0, {}, [], []
    for co in data.get("change_orders", []):
        status = co.get("status")
        if status not in ("approved", "pending", "rejected"):
            raise DrawError(f"change order {co.get('number')}: status must be approved, pending or rejected")
        if status == "approved":
            number, amount = str(co.get("number")), cents(co.get("amount"), f"change order {co.get('number')}")
            if number in approved:
                raise DrawError(f"change order {number}: number is used twice")
            cos, approved[number] = cos + amount, amount
            if not str(co.get("approved_by") or "").strip() or not co.get("date"):
                unsigned.append((number, amount))
            elif day(co["date"], f"change order {number} date") > today():
                ahead.append((number, co["date"]))
    app = PayApp(int(data["number"]), str(day(data["period_to"], "pay app period_to")),
                 cents(data["original_contract"], "original_contract"), cos, lines,
                 cents(data.get("previous_certificates"), "previous_certificates"),
                 approved, data.get("retainage_change") or {})
    app.other_changes = list(data.get("change_orders", []))
    app.findings = check(app, prior, first)
    from controls import check_schedule
    def finding(level, rule, text):
        app.findings.append({"level": level, "rule": rule, "text": text})
    check_schedule(app, prior, data["lines"], finding)
    app.findings += [{"level": "STOP", "rule": "change-order-no-approver", "text": f"Change order {n} for {money(a)} is marked approved, but approved_by or date is empty."} for n, a in unsigned]
    app.findings += [{"level": "STOP", "rule": "date-in-future", "text": f"Change order {n} is marked approved on {d}. That day has not come yet."} for n, d in ahead]
    for co in app.other_changes:
        if co.get("status") == "approved" and co.get("date"):
            approved_on = day(co["date"], "change order date")
            if day(app.period_to, "period_to") < approved_on <= today():
                app.findings.append({"level": "REVIEW", "rule": "approval-after-period",
                    "text": f"Change order {co.get('number')} was approved on {approved_on}, after {app.period_to}. Confirm it belongs in this period."})
    return app


def check(app: PayApp, prior: PayApp | None, first: int = 1) -> list[dict]:
    """STOP blocks the package. REVIEW needs a person to look."""
    out = []

    def add(level, rule, text):
        out.append({"level": level, "rule": rule, "text": text})

    sov = sum(x.scheduled for x in app.lines)
    if sov != app.contract_to_date:
        add("STOP", "sov-ties-to-contract",
            f"Schedule of values is {money(sov)}. Contract to date is {money(app.contract_to_date)}. "
            f"Difference {money(sov - app.contract_to_date)}.")
    base = sum(x.scheduled for x in app.lines if not x.change_order)
    if base != app.original_contract:
        add("STOP", "original-lines-tie", f"Lines not marked change_order add to {money(base)}. The original contract is {money(app.original_contract)}.")
    done = sum(x.completed for x in app.lines)
    if done > app.contract_to_date:
        add("STOP", "contract-overbilled", f"The work billed to date is {money(done)}. The contract to date is {money(app.contract_to_date)}. Take the credit for deleted work.")
    for x in app.lines:
        if x.scheduled < 0 and x.scheduled < x.completed <= 0:
            add("REVIEW", "credit-not-taken", f"Line {x.id} takes {money(-x.scheduled)} out of the contract, but only {money(-x.completed)} of that credit is on this application. Make sure that the deleted work is not billed on another line.")
        over = x.completed > x.scheduled if x.scheduled >= 0 else x.completed < x.scheduled
        if over:
            add("STOP", "line-overbilled", f"Line {x.id} is billed {money(x.completed)} against {money(x.scheduled)}.")
        if x.scheduled < 0 < x.completed:
            add("STOP", "line-overbilled", f"Line {x.id} takes {money(-x.scheduled)} out of the contract, but {money(x.completed)} is billed on it as work. A deduction is entered with a minus sign.")
        if x.stored < 0:
            add("STOP", "negative-stored", f"Line {x.id} has negative stored material.")
        if x.this_period < 0 and x.scheduled >= 0:
            add("REVIEW", "negative-period", f"Line {x.id} goes backward by {money(x.this_period)} this period.")
    period_end(add, day(app.period_to, "pay app period_to"))
    if app.payment_due < 0:
        add("STOP", "negative-payment", f"Payment due is {money(app.payment_due)}.")
    if app.retainage < 0:
        add("STOP", "negative-retainage", f"Retainage adds to {money(app.retainage)}, so the payment would be more than the work. A deduction and the work it came from must have the same retainage rate.")
    if app.previous_certificates < 0:
        add("STOP", "previous-certificates", f"Previous certificates are {money(app.previous_certificates)}. They are the payments before this one, so they cannot be less than zero.")
    if prior is None:
        if app.number != first:
            add("STOP", "prior-app-missing", f"Application {app.number} was built without application {app.number - 1}.")
        elif first == 1 and (app.previous_certificates or any(x.previous for x in app.lines)):
            add("STOP", "first-app-has-history", "Application 1 cannot show earlier work or payments.")
        elif first > 1 and app.number == first:
            work = sum(x.previous for x in app.lines)
            kept = sum(pct_of(x.previous, x.rate_work) for x in app.lines)
            if work and not app.previous_certificates:
                add("STOP", "previous-certificates", f"The lines show {money(work)} of earlier work, but previous certificates are 0.00, so all of it would be billed again. Copy the figure from the last application.")
            elif app.previous_certificates != work - kept:
                add("REVIEW", "previous-certificates", f"Previous certificates are {money(app.previous_certificates)}. The earlier work less retainage at today's rate is {money(work - kept)}. Stored material or another rate can explain it. Compare the last application.")
        return out
    if app.number != prior.number + 1:
        add("STOP", "number-sequence", f"Application {app.number} follows application {prior.number}.")
    if app.period_to <= prior.period_to:
        add("STOP", "period-sequence", f"Period end {app.period_to} is not after {prior.period_to}.")
    if app.original_contract != prior.original_contract:
        add("STOP", "original-contract-changed", f"The original contract was {money(prior.original_contract)}. It now says {money(app.original_contract)}. Use a change order.")
    for number, amount in prior.approved.items():
        if app.approved.get(number) != amount:
            add("STOP", "change-order-changed", f"Change order {number} was approved at {money(amount)} on the last application. It is now {money(app.approved[number]) if number in app.approved else 'gone'}.")
    if app.previous_certificates != prior.earned_less_retainage:
        add("STOP", "previous-certificates",
            f"Previous certificates are {money(app.previous_certificates)}. "
            f"The last application earned {money(prior.earned_less_retainage)} less retainage.")
    now = {x.id: x for x in app.lines}
    for p in prior.lines:
        x = now.pop(p.id, None)
        if x is None:
            add("STOP", "line-dropped", f"Line {p.id} was on the last application and is gone.")
            continue
        if x.previous != p.previous + p.this_period:
            add("STOP", "previous-work", f"Line {x.id} shows {money(x.previous)} earlier work. "
                f"The last application gives {money(p.previous + p.this_period)}.")
        if x.scheduled != p.scheduled:
            add("REVIEW", "scheduled-changed", f"Line {x.id} moved from {money(p.scheduled)} to {money(x.scheduled)}.")
        if p.stored > x.stored + max(x.this_period, 0):
            add("REVIEW", "stored-vanished", f"Line {x.id} had {money(p.stored)} stored. It is not all installed or still stored.")
    for x in now.values():
        if x.previous:
            add("STOP", "new-line-history", f"New line {x.id} shows earlier work.")
    return out
