"""Money engine for construction pay applications.

All money is integer cents. Retainage is computed per line, then summed, so the
summary always ties to the continuation sheet. No third party packages.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


class DrawError(ValueError):
    """The input cannot be used. The message says which field and why."""


def cents(value, where="amount") -> int:
    """Parse dollars to integer cents. Refuses blanks, NaN and sub-cent values."""
    if isinstance(value, bool) or value is None:
        raise DrawError(f"{where}: missing or not a number")
    text = str(value).strip().replace("$", "").replace(",", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise DrawError(f"{where}: {value!r} is not a dollar amount") from None
    if not amount.is_finite():
        raise DrawError(f"{where}: {value!r} is not a finite amount")
    scaled = amount * 100
    if scaled != scaled.to_integral_value():
        raise DrawError(f"{where}: {value!r} has a fraction of a cent")
    return int(scaled)


def rate(value, where="rate") -> Decimal:
    """Parse a percent such as 10 or 7.5. 0.10 is refused as a likely mistake."""
    try:
        pct = Decimal(str(value).strip().rstrip("%"))
    except InvalidOperation:
        raise DrawError(f"{where}: {value!r} is not a percent") from None
    if not pct.is_finite() or pct < 0 or pct > 100:
        raise DrawError(f"{where}: {value!r} must be from 0 to 100")
    if 0 < pct < 1:
        raise DrawError(f"{where}: {value!r} looks like a fraction. Write 10 for 10 percent")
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
    findings: list[dict] = field(default_factory=list)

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


def load(path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh, parse_float=Decimal)


def build_pay_app(data: dict, prior: PayApp | None = None) -> PayApp:
    """Build and check one pay application from plain data."""
    for key in ("number", "period_to", "original_contract", "retainage", "lines"):
        if key not in data:
            raise DrawError(f"pay app: {key} is missing")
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
        line.rate_work, line.rate_stored, line.change_order = lw, ls, bool(raw.get("change_order"))
        line.retainage = pct_of(line.previous + line.this_period, lw) + pct_of(line.stored, ls)
        lines.append(line)
    cos = 0
    for co in data.get("change_orders", []):
        status = co.get("status")
        if status not in ("approved", "pending", "rejected"):
            raise DrawError(f"change order {co.get('number')}: status must be approved, pending or rejected")
        if status == "approved":
            cos += cents(co.get("amount"), f"change order {co.get('number')}")
    app = PayApp(int(data["number"]), data["period_to"],
                 cents(data["original_contract"], "original_contract"), cos, lines,
                 cents(data.get("previous_certificates"), "previous_certificates"))
    app.findings = check(app, prior)
    return app


def check(app: PayApp, prior: PayApp | None) -> list[dict]:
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
    for x in app.lines:
        over = x.completed > x.scheduled if x.scheduled >= 0 else x.completed < x.scheduled
        if over:
            add("STOP", "line-overbilled", f"Line {x.id} is billed {money(x.completed)} against {money(x.scheduled)}.")
        if x.stored < 0:
            add("STOP", "negative-stored", f"Line {x.id} has negative stored material.")
        if x.this_period < 0 and x.scheduled >= 0:
            add("REVIEW", "negative-period", f"Line {x.id} goes backward by {money(x.this_period)} this period.")
    if app.payment_due < 0:
        add("STOP", "negative-payment", f"Payment due is {money(app.payment_due)}.")
    if prior is None:
        if app.number != 1:
            add("STOP", "prior-app-missing", f"Application {app.number} was built without application {app.number - 1}.")
        elif app.previous_certificates or any(x.previous for x in app.lines):
            add("STOP", "first-app-has-history", "Application 1 cannot show earlier work or payments.")
        return out
    if app.number != prior.number + 1:
        add("STOP", "number-sequence", f"Application {app.number} follows application {prior.number}.")
    if app.period_to <= prior.period_to:
        add("STOP", "period-sequence", f"Period end {app.period_to} is not after {prior.period_to}.")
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
