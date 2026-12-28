#!/usr/bin/env python3
"""Check, build and close construction draws.

  python3 draw.py intake PROJECT N     show missing papers and changes before building
  python3 draw.py discover PROJECT N SOURCES       find supporting PDFs and build a private draft
  python3 draw.py review-scans PROJECT N SOURCES   inspect scans, record decisions and rebuild
  python3 draw.py rehab PROJECT N      prepare an internal reimbursement from rehab.json and two registers
  python3 draw.py deliver PROJECT N    assemble verified outputs, printed lender schedules and ZIP locally
  python3 draw.py check  PROJECT N     list open items. Writes nothing
  python3 draw.py build  PROJECT N     write the package. It is marked DRAFT while a STOP item is open
  python3 draw.py close  PROJECT N     after you submit it, lock the record so later draws tie to it
  python3 draw.py paid   PROJECT N "VENDOR" [AMOUNT]
                                       after the money for a closed draw arrived, write that vendor's unconditional waiver
  python3 draw.py values PROJECT N     list the figures that a lender's own form can use

PROJECT is a folder with project.json and draws/01, draws/02 and so on.
Exit code: 0 clean, 1 open STOP items, 2 the input cannot be used.
This tool never signs, notarizes, sends or pays.
"""
from __future__ import annotations

import ready  # first: it stops with plain words when a part is missing

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import forms
import funding
import official
import template
from decimal import Decimal

from engine import DrawError, build_pay_app, cents, day, load, money, rate, today
from evidence import Evidence, data_sha, mark_unsigned, sha
from owner import build_draw, freeze, key, seal, verify_frozen, check_waivers, renamed
from reserve import build_reserve, freeze_reserve
from schema import DRAWS, PAY_APP, PROJECT, PROJECTS, validate
from state_rules import check_retainage, check_state
from waivers import DISCLAIMER, reads_as, select

# Open items that only wait for a paper. The amounts are settled, so waivers can go out for signature.
COLLECT = {"waiver-missing", "waiver-unsigned", "waiver-file-missing", "waiver-amount", "waiver-date", "waiver-date-late", "waiver-is-blank-form", "waiver-file-wrong", "waiver-kind-differs", "waiver-scope-differs", "waiver-through-differs", "waiver-too-early", "document-missing", "photo-missing"}

# Words on a vendor's or lender's own waiver form that give up more than one payment.
EVEN_UNPAID = re.compile(r"(?i)(?:whether or not|regardless of (?:whether )?|even if)[^.]{0,40}\b(?:payment|paid|receiv\w+)\b[^.]{0,20}|effective (?:immediately|upon (?:signing|execution))|acknowledges? (?:the )?receipt")
SIGNERS = {"HUD-92448": "{gc}, contractor, then the architect and the HUD inspector", "HUD-92403": "{owner}, borrower, then the lender and HUD", "HUD-2328": "{gc}, contractor, and {owner}, borrower, then HUD",
           "HUD-9746-A": "{owner}, borrower, and {gc}, contractor, then the inspector and the lender"}  # all others: the borrower
GIVES_UP_ALL = re.compile(r"(?i)\bfull (?:and (?:final|complete) )?(?:unconditional )?(?:lien )?(?:waiver|release|satisfaction|and complete satisfaction)|\bpaid in full\b|\bfull and (?:final|complete)\b|past(?:, present,?)? (?:and|or) future|\bforever\b"
                          r"|nothing (?:further|more|else) is (?:owed|due)|no (?:further|other) (?:sums?|amounts?|payments?|money) (?:is|are) (?:owed|due)|all work ever|\bnow (?:and|or) (?:in the future|hereafter|later)\b")
# "Waives any and all lien rights" with no date or amount in the same sentence gives up everything.
REST = r"(?:[^.]|\.(?=\d))"
ALL_RIGHTS = re.compile(rf"(?i)\b(?:waives?|releases?|surrenders?|relinquish(?:es)?|gives? up|discharges?)\b{REST}*?\b(?:all|any)\b{REST}{{0,60}}?\b(?:liens?|rights?|claims?)\b{REST}*")
ANY_LIEN = re.compile(rf"(?i)\b(?:waives|releases|relinquishes|surrenders|gives up|discharges|(?:hereby|does) (?:waive|release|relinquish|surrender|discharge))\b{REST}*?\bliens?\b{REST}*")
LIMIT = re.compile(r"(?i)\bthrough\b|to the extent|\bup to\b|\bas of\b|on or before|prior to|\bto (?:this )?date\b|\bto the date\b|in the (?:amount|sum) of|covered by|for (?:this|the above|said) payment|up to that amount")
AHEAD = re.compile(r"(?i)hereafter|in the future|at any time")


def gives_up_all(text: str):
    """The words that give up more than this one payment, or None."""
    said_not = lambda m: re.search(r"(?i)\b(?:not|nor|never)\s+(?:(?:be|been|a|an|the|yet)\s+){0,2}$", text[:m.start()])
    hit = next((m for m in GIVES_UP_ALL.finditer(text) if not said_not(m)), None)
    if hit:
        return hit[0]
    for m in [*ALL_RIGHTS.finditer(text), *ANY_LIEN.finditer(text)]:
        if not said_not(m) and (not LIMIT.search(m[0]) or AHEAD.search(m[0])):
            return m[0][:120]
    return None

BLANKS = {"unpaid_waiver_amounts": "the amounts of earlier waivers that are not paid yet", "unpaid_waiver_dates": "the dates of earlier waivers that are not paid yet",
          **{f"ma{n}": f"line {n} of the form" for n in range(1, 11)}}


class Job:
    def __init__(self, folder: str, number: str, *, report_only=False):
        if not str(number).isdigit() or not int(number):
            raise DrawError(f"{number!r} is not a draw number. Write it like this: draw.py check PROJECT 2")
        self.root, self.n = Path(folder).resolve(), int(number)
        self.project = load(self.root / "project.json")
        validate(self.project, PROJECT, "project.json")
        if self.project.get("owner") and not self.project.get("borrower"):
            self.project["borrower"] = self.project["owner"]  # a contractor's job has an owner, not a borrower
        if self.project.get("type") not in DRAWS:
            raise DrawError("project.json type must be construction, contractor or reserve")
        validate(self.project, PROJECTS[self.project["type"]], "project.json")
        for x in [*(self.project.get("budget") or []), *(self.project.get("items") or [])]:
            if re.search(r"[*?~]|^\s*[<>=]", str(x.get("code") or "")):
                raise DrawError(f"code {x['code']!r}: do not use * ? ~ or a first < > = in a code. Excel reads them as a pattern, and its totals would be wrong")
        self.dir = self.at(self.n)
        self.data = load(self.dir / "draw.json")
        validate(self.data, DRAWS[self.project["type"]], "draw.json")
        if int(self.data["number"]) != self.n:
            raise DrawError(f"draw.json says number {self.data['number']}. The folder is {self.n:02d}.")
        self.history = []
        begin = self.starting_point()
        for i in range(begin + 1, self.n):
            f = self.at(i) / "closed.json"
            if not self.at(i).exists():
                raise DrawError(f"There is no folder draws/{i:02d}, so the tool does not know what draw {i} had. Two ways: enter the earlier draws from 1 and close each one, or, if you do not have their papers, write starting_point in project.json from the last draw that was sent (see references/data-format.md)")
            if not f.exists():
                raise DrawError(f"Draw {i} is not closed. Run: draw.py close PROJECT {i}")
            self.history.append(self.locked(i, load(f), self.history))
        records = self.history[1:] if begin else self.history[:]
        closed = (self.dir / "closed.json").exists()
        if closed:
            records.append(self.locked(self.n, load(self.dir / "closed.json"), self.history))
        self.app, self.notices, self.reserve, kind = None, [], None, self.project.get("type")
        if report_only or not closed:
            if (report_only or (self.root / "funding.json").exists()) and any(
                    record["number"] != i for i, record in enumerate(records, begin + 1)):
                raise DrawError("Closed record does not match its draw folder")
            self.funding = funding.read_register(self.root, kind, records)
            if kind == "construction":
                for prior in records:
                    if prior["number"] < self.n:
                        funding.reconcile(self.funding, prior, load(self.at(prior["number"] + 1) / "draw.json"))
        if report_only:
            return
        state = check_state(self.project)
        if kind == "reserve":
            self.reserve = self.main = build_reserve(self.project, self.data, self.history, {} if closed else self.funding)
        elif kind == "contractor":
            self.app = self.main = self.pay_app(self.n)
        else:
            self.app = self.pay_app(self.n)
            self.main = build_draw(self.project, self.data, self.history, self.app)
            from controls import forecast
            latest = self.app
            if not latest:
                for i in range(self.n - 1, 0, -1):
                    if (self.at(i) / "pay_app.json").exists():
                        latest = self.pay_app(i)
                        break
            self.projection = forecast(self.main, self.project, latest, self.add)
        if self.project.get("starting_point"):
            x, first = self.project["starting_point"], self.history[0]
            if self.main is not self.app and first["equity"] + first["loan"] != first["total"]:
                self.add("STOP", "starting-point-ties", f"In starting_point, the budget lines drawn add to {money(first['total'])}. Equity and loan add to {money(first['equity'] + first['loan'])}. They must be the same. Read the last draw again.")
            if self.n == first["number"] + 1:
                self.add("REVIEW", "starting-point", f"Draws 1 to {first['number']} are not in this project. Their totals come from: {x['source']}. The tool can find a bill that was paid before only if it is listed under invoices there. {len(first['invoices'])} are listed. Compare the rest with the earlier draws, and make sure that the vendors gave their waivers for them.")
        self.main.findings += state
        if self.app:
            found, self.notices = check_retainage(self.project, self.app)
            self.app.findings += found
        self.terms()
        rows = [] if self.main is self.app else self.reserve.lines if self.reserve else self.main.costs
        self.files = Evidence(self.dir, self.n, self.project, self.data, self.history, self.add, rows)
        self.checklist, self.attach, self.excluded = self.files.checklist, self.files.attach, self.files.excluded
        self.final_check()
        if self.main is self.app:
            check_waivers(self.add, [r for r in self.app_waivers() if r["cents"] > 0], self.data.get("waivers", []), missing="REVIEW")
        self.read_waivers()
        self.waiver_rows()
        self.versions()
        self.lender_forms()
        self.can_print()

    def can_print(self):
        """The forms use fonts with Latin letters only. Anything else prints as a black box."""
        def walk(x, at):
            for k, v in x.items() if isinstance(x, dict) else enumerate(x, 1) if isinstance(x, list) else ():
                if k not in ("file", "photo", "bids", "map", "form"):
                    yield from walk(v, f"{at}, {k}")
            if isinstance(x, str):
                odd = "".join(dict.fromkeys(c for c in x if c not in "\n\t" and not c.encode("cp1252", "ignore")))
                if odd:
                    yield at, odd
        for f in (self.root / "project.json", self.dir / "draw.json", self.dir / "pay_app.json"):
            for at, odd in walk(load(f), f.name) if f.exists() else ():
                self.add("STOP", "text-cannot-print", f"{at}: the forms cannot print {odd[:12]!r}. It would show as black boxes. Write this in Latin letters, the same way as on the legal papers.")

    def starting_point(self) -> int:
        """The job was already going when the tool was first used. One record stands in for the earlier draws."""
        x = self.project.get("starting_point")
        if not x:
            return 0
        n = int(x.get("draw") or 0)
        if not n or not x.get("source"):
            raise DrawError("starting_point needs draw (the number of the last draw that was sent), period_to and source (the paper that the figures come from)")
        if self.n <= n:
            raise DrawError(f"starting_point says that draws 1 to {n} were sent before. The first draw here is {n + 1}")
        shut = [i for i in range(1, n + 1) if (self.at(i) / "closed.json").exists()]
        if shut:
            raise DrawError(f"starting_point says that draws 1 to {n} are not in this project, but draw {', '.join(map(str, shut))} is closed here. The closed record is the better proof. Remove starting_point, or set draw to the last one before draw {shut[0]}")
        end, rows = str(day(x.get("period_to"), "starting_point.period_to")), [{"vendor": "Earlier draws", "code": str(r["code"]), "cents": cents(r["amount"], "starting_point.drawn"), "opening": True} for r in x.get("drawn") or []]
        self.history.append(seal({"number": n, "period_from": end, "period_to": end, "basis": "paid", "total": sum(r["cents"] for r in rows), "equity": cents(x.get("equity") or 0, "starting_point.equity"), "loan": cents(x.get("loan") or 0, "starting_point.loan"), "costs": rows,
                                  "invoices": [{"vendor": r["vendor"], "invoice": r["invoice"], "cents": cents(r.get("amount") or 0, "starting_point.invoices")} for r in x.get("invoices") or []]}))
        return n

    def add(self, level, rule, text):
        self.main.findings.append({"level": level, "rule": rule, "text": text})

    def inputs(self, i) -> dict:
        """A hash of every file that a draw was built from."""
        d = self.at(i)
        out = {f.name: data_sha(f) for f in (d / "draw.json", d / "pay_app.json") if f.exists()}
        for f in sorted((d / "files").rglob("*")) if (d / "files").is_dir() else []:
            if f.is_file() and not f.name.startswith("."):
                out[f.relative_to(d).as_posix()] = sha(f)
        return out

    def locked(self, i, record, earlier) -> dict:
        """A closed draw and the files behind it must be as they were on the day it was closed."""
        verify_frozen(record)
        if record.get("previous_sha256") != (earlier[-1]["sha256"] if earlier else None):
            raise DrawError(f"draw {i}: it was closed on top of a different draw {i - 1}. That record was replaced later")
        then, now = record.get("inputs"), self.inputs(i)
        if not then:
            raise DrawError(f"draw {i}: closed.json does not list the files behind it")
        moved = sorted(k for k in then.keys() | {"draw.json", "pay_app.json"} if then.get(k) != now.get(k))
        if moved:
            raise DrawError(f"draw {i} is closed, but these files changed after that: {', '.join(moved)}. Put them back. Put any fix in the next draw")
        return record

    def terms_now(self) -> dict:
        """The loan figures, the first budget and what the lender requires. They do not change without paper."""
        c = lambda v: cents(v or 0, "loan terms")
        p, keep = self.project, self.project.get("retainage_required") or {}
        base = {"required_documents": sorted(key(d["name"]) + "".join(f" {n}" for n in sorted(d.get("draws") or [])) for d in p.get("required_documents") or []), "photos_required": bool(p.get("photos_required")), "state": p["property"]["state"],
                "contractor": key((p.get("contractor") or {}).get("name")), "lien rights": {key(v["name"]): v.get("lien_rights") is not False for v in p.get("vendors") or []}, "loan_date": p.get("loan_date")}
        if self.reserve:
            acct = p["reserve"]
            return {**base, "opening_balance": self.reserve.opening, "minimum_balance": c(acct.get("minimum_balance")), "lien_waivers": acct.get("lien_waivers") is not False,
                    "minimum_request": c(acct.get("minimum_request")), "days_between_requests": int(acct.get("days_between_requests") or 0), "document_threshold": self.reserve.threshold, "program": self.reserve.program, **{f"item {k}": i["budget"] for k, i in self.reserve.items.items()}, **{f"deadline {k}": i["deadline"] for k, i in self.reserve.items.items() if i.get("deadline")}}
        base.update({f"retainage_required {k}": str(rate(keep[k])) if keep.get(k) is not None else None for k in ("work", "stored")}, retainage_exception=bool(p.get("retainage_exception")))
        if self.main is self.app:
            return base
        loan = p["loan"]
        return {**base, "loan amount": c(loan["amount"]), "equity": c(loan.get("equity")), "equity_first": bool(loan.get("equity_first")), "minimum_draw": c(loan.get("minimum_draw")), "days_between_draws": int(loan.get("days_between_draws") or 0), **{f"budget {b.code}": b.original for b in self.main.budget}}

    def terms(self):
        if not self.history or not self.history[-1].get("terms"):
            return
        then, now = dict(self.history[-1].get("terms", {})), self.terms_now()
        alias = renamed(self.project)
        then["contractor"] = alias.get(then.get("contractor"), then.get("contractor"))
        had, has = then.pop("lien rights", {}), now.pop("lien rights")
        added = lambda k: then.get(k) is None and (k == "loan_date" or k.startswith("deadline "))  # a date that was not known before is not a change
        moved = sorted(k for k in then.keys() | now.keys() if then.get(k) != now.get(k) and not added(k))
        moved += [f"lien rights of {v}, which had them" for v, yes in had.items() if yes and has.get(alias.get(v, v)) is False]
        if moved:
            ok = self.project.get("terms_change") or {}
            good = all(ok.get(k) for k in ("approved_by", "date", "reason")) and str(ok["date"]) >= self.history[-1]["period_from"] and day(ok["date"], "terms_change.date") <= today()
            self.add("REVIEW" if good else "STOP", "terms-changed", f"These changed since the last draw: {', '.join(moved)}. " + (f"Approved by {ok['approved_by']} on {ok['date']}: {ok['reason']}" if good else "If this is a mistake, put the old value back. " + ("" if self.main is self.app or self.reserve else "To move budget money, use budget_changes. ") + f"If the {'owner' if self.main is self.app else 'lender'} agreed to it, write approved_by, date and reason in terms_change, with a date after the last draw began and not after today."))

    def versions(self):
        """Every form and rule page in use must have a recent check against its official source."""
        typed = {i: v["fields"] for i, v in (self.data.get("forms") or {}).items() if v.get("fields")}
        ids = self.form_ids = official.needed(self.project, typed)
        needs = [(r["kind"], self.scope(r)) for r in getattr(self.main, "waivers_required", [])]
        if self.main is self.app:
            needs = [(r["kind"], self.scope(r)) for r in self.app_waivers()]
        state = self.project.get("property", {}).get("state")
        if any(select(state, k, s, self.project)[0] for k, s in needs):
            ids.append(f"WAIVER-{str(state).upper()}")
        for i in ids:
            found = forms.gate(i)
            if found:
                self.add(found[0], "form-version", found[1])
        hud = bool(self.reserve and self.reserve.program == "hud")
        for i in self.project.get("official_forms", []):
            if i not in typed and not (hud and i == "HUD-9250"):
                self.add("STOP", "official-form-empty", f"The project uses {i}. Put its field values in draw.json under forms.")
        if "HUD-9250" in typed:
            self.add("STOP", "official-form-override", "HUD-9250 is filled from the request, so its amounts always match. Remove its fields from draw.json. Write anything else on the printed form by hand.")
            del typed["HUD-9250"]
        for i in typed:
            self.add("REVIEW", "official-form-typed", f"The values on {i} were typed in, not worked out. Compare each amount with this draw, {money(self.total)}.")
        if hud:
            try:
                typed["HUD-9250"] = official.hud_9250(self.project, self.reserve)
            except DrawError as e:
                self.add("STOP", "official-form-not-filled", f"HUD-9250: {e}")
        self.filled = {}
        for i, values in typed.items():
            if (forms.gate(i) or ("",))[0] == "STOP":
                continue  # the finding is already on the list
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    self.filled[i] = official.write(i, values, Path(tmp) / "form.pdf").read_bytes()
                except DrawError as e:
                    self.add("STOP", "official-form-not-filled", f"{i}: {e}")
        if self.reserve and self.reserve.program == "hud":
            for n, x in enumerate(self.reserve.lines, 1):
                if x.get("energy_efficient") is None or (x["energy_efficient"] is False and not x.get("energy_reason")):
                    self.add("REVIEW", "energy-note", f"line {n} ({x['description']}): HUD-9250 asks if replacements are energy efficient, and why if they are not. Fill energy_efficient (true or false) and energy_reason.")

    def finals(self) -> list[str]:
        """Vendors whose payment in this draw is the final one."""
        c = self.project.get("contractor") or {}
        paid = {key(c.get("name"))} if self.main is self.app else {key(x.get("vendor")) for x in (self.reserve.lines if self.reserve else self.main.costs)} | {key(n) for n, _ in getattr(self.main, "carry_parts", [])}
        return sorted(key(v["name"]) for v in [*self.project.get("vendors", []), c] if v.get("name") and v.get("final") and key(v["name"]) in paid)

    def final_check(self):
        """A final waiver gives up every lien right, so the figures must show that nothing is left to pay."""
        names = {key(v["name"]): v["name"] for v in [*self.project.get("vendors", []), self.project.get("contractor") or {}] if v.get("name")}
        on_app = set()
        if self.app:
            on_app = {key(self.project["contractor"]["name"])} if self.main is self.app else {key(x.get("vendor")) for x in self.main.costs if x.get("pay_app")}
        done, alias = self.finals(), renamed(self.project)
        for v in done:
            kept = lambda rows: sum(c.get("held", 0) for c in rows if alias.get(key(c.get("vendor")), key(c.get("vendor"))) == v)
            now, earlier = kept(getattr(self.main, "costs", [])), sum(kept(h["costs"]) for h in self.history)
            if v not in on_app and now:
                self.add("STOP", "final-not-complete", f"{names[v]} is marked final, but this draw holds back {money(now)} of its money as retainage" + (f", and earlier draws held {money(earlier)}" if earlier else "") + ". That money is still owed. A final waiver would give up the lien rights for it. Set final to false.")
            elif v not in on_app and earlier:
                why = next((x.get("final_reason") for x in self.project.get("vendors") or [] if key(x["name"]) == v), None)
                self.add("REVIEW" if why else "STOP", "final-payment-check", f"{names[v]} is marked final. Earlier draws held back {money(earlier)} of its money as retainage. A final waiver gives up all lien rights. " + (f"Reason given: {why}" if why else "If all of that money is paid, or is asked for in this draw, say so in final_reason. If not, set final to false."))
            elif v not in on_app:
                self.add("REVIEW", "final-payment-check", f"{names[v]} is marked final. A final waiver gives up all lien rights. The tool has no contract amount for this vendor. Compare the contract and make sure that nothing more is owed.")
            elif self.app.balance_to_finish:
                self.add("STOP", "final-not-complete", f"{names[v]} is marked final, but {money(self.app.balance_to_finish)} of the contract is still not paid, with {money(self.app.retainage)} of it held as retainage. A final waiver would give up the lien rights for that money. Set final to false, or correct the pay application.")
        for v in on_app - set(done):
            if self.app.balance_to_finish == 0:
                self.add("REVIEW", "final-not-marked", f"This application pays the last of the contract with {names.get(v, v)}. If no more work comes, set final to true. The waiver is then the final form.")

    def read_waivers(self):
        """The words on a signed waiver must be the form that was asked for. A final waiver in place of a progress waiver gives up everything."""
        needs = self.app_waivers() if self.main is self.app else getattr(self.main, "waivers_required", [])
        for w in self.data.get("waivers", []):
            text = self.files.texts.get(w.get("file"), "")
            if not w.get("signed") or len(text.split()) < 8:
                continue
            asked = next((r for r in needs if (key(r["vendor"]), r["kind"], r["for"]) == (key(w.get("vendor")), w.get("kind"), w.get("for"))), None)
            kind, scope = w.get("kind"), self.scope(asked) if asked else None
            like, start, why = reads_as(text, self.project), " ".join(text.split()[:40]).lower(), w.get("paper_reason")
            level, tail = ("REVIEW", f" Reason given: {why}") if why else ("STOP", " Get the right paper. If the tool read the page wrongly, say so in paper_reason.")
            if like:
                kinds, scopes = {k for k, _ in like}, {s for k, s in like if k == kind} or {s for _, s in like}
            else:
                said = re.search(r"(?i)\b(?:un)?conditional", text)
                self.add("REVIEW", "waiver-form-unknown", f"{w['file']} is not a form that this tool knows. Read it. It must be {kind}" + (f", for {scope} payment," if scope else "") + f" and give up rights for {money(cents(w.get('amount'), 'waiver amount'))} through {w.get('through')}" + (" and no more." if scope == "progress" else "."))
                early = EVEN_UNPAID.search(text)
                if kind == "conditional" and early:
                    self.add(level, "waiver-kind-differs", f"{w['file']} is listed as conditional, but it says: {' '.join(early[0].split())}. The rights would be gone before the money comes.{tail}")
                wide = gives_up_all(text)
                if scope == "progress" and wide:
                    self.add(level, "waiver-scope-differs", f"{w['file']} must be a progress waiver, but it says: {' '.join(wide.split())}. That can give up all lien rights, also for money that is still owed.{tail}")
                kinds = {said[0].lower()} if said else {kind}
                last, part = re.search(r"\bfinal\b", start), re.search(r"\b(?:progress|partial|interim)\b", start)
                scopes = {"final"} if last and not part else {"progress"} if part and not last else {scope}
                if scope == "progress" and scopes != {"final"} and re.search(r"(?i)\bfinal (?:payment|waiver|release|lien)\b", text):
                    self.add("REVIEW", "waiver-scope-differs", f"{w['file']} speaks of a final payment or waiver. This payment is not marked final. Read the paper. A final waiver gives up all lien rights.")
            if kind not in kinds:
                self.add(level, "waiver-kind-differs", f"{w['file']} is listed as {kind}, but the paper reads as {' or '.join(sorted(kinds))}.{tail}")
            if scope and scope not in scopes:
                self.add(level, "waiver-scope-differs", f"{w['file']} must be a {scope} waiver, but the paper reads as a {' or '.join(sorted(scopes))} waiver." + (" A final waiver gives up all lien rights, also for money that is still owed." if scope == "progress" else "") + tail)

    def scope(self, r) -> str:
        """The waiver for the last draw follows what that payment was, not what the vendor list says now."""
        if r["kind"] == "unconditional" and key(r["vendor"]) in getattr(self.main, "still_owed", {}):
            return "progress"  # a part of that payment never came, so the vendor still has rights
        done = self.finals() if r["for"] == "current" else [renamed(self.project).get(v, v) for v in self.history[-1].get("finals", [])] if self.history else []
        return "final" if key(r["vendor"]) in done else "progress"

    def app_waivers(self) -> list[dict]:
        c = self.project["contractor"]
        needs = [{"vendor": c["name"], "kind": "conditional", "for": "current", "cents": self.app.payment_due, "through": self.app.period_to}]
        if self.app.previous_certificates and self.prior_app:
            p = self.prior_app
            needs.append({"vendor": c["name"], "kind": "unconditional", "for": "previous", "cents": p.payment_due, "through": p.period_to})
        return needs

    def at(self, i): return self.root / "draws" / f"{i:02d}"

    def pay_app(self, n):
        """Build every application from the first, so each one ties to the one before."""
        if not (self.at(n) / "pay_app.json").exists():
            if self.project["type"] == "contractor":
                raise DrawError(f"draws/{n:02d}/pay_app.json is missing")
            return None
        prior = self.prior_app = None
        for i in range(1, n + 1):
            f = self.at(i) / "pay_app.json"
            if f.exists():
                raw = load(f)
                validate(raw, PAY_APP, f"draw {i} pay_app.json")
                self.prior_app, prior = prior, build_pay_app(raw, prior, int((self.project.get("starting_point") or {}).get("draw") or 0) + 1)
        return prior

    def waiver_rows(self):
        signed = lambda r: [w for w in self.data.get("waivers", []) if key(w["vendor"]) == key(r["vendor"]) and w.get("kind") == r["kind"] and w.get("for") == r["for"] and w.get("signed") is True]
        for r in getattr(self.main, "waivers_required", []):
            got = signed(r)
            state = "NEEDED" if not got else "Signed" if any(cents(w.get("amount"), "waiver amount") == r["cents"] for w in got) else "WRONG AMOUNT"
            self.checklist.append([f"{r['kind'].title()} waiver, {r['vendor']}", state, f"{r['for']} draw, {money(r['cents'])}, through {r['through']}"])
        used = {key(x.get("vendor")) for x in (self.reserve.lines if self.reserve else [] if self.main is self.app else self.main.costs)}
        for v in self.project.get("vendors", []):
            if v.get("lien_rights") is False and key(v["name"]) in used:
                self.checklist.append([f"No waiver asked, {v['name']}", "Not needed", "The project file says that this vendor has no lien rights"])
        if self.main is self.app:
            paid = {key(x) for x in self.data.get("previous_paid", [])}
            for r in self.app_waivers():
                if r["cents"] > 0:
                    ready, got = r["for"] == "current" or key(r["vendor"]) in paid, signed(r)
                    self.checklist.append([f"{r['kind'].title()} waiver, {r['vendor']}", ("Signed" if any(cents(w.get("amount"), "waiver amount") == r["cents"] for w in got) else "WRONG AMOUNT") if got else "To sign" if ready else "Not written", f"{r['for']} application, {money(r['cents'])}, through {r['through']}" + ("" if ready or got else ". Confirm that the payment arrived first")])

    @property
    def total(self): return self.app.payment_due if self.main is self.app else getattr(self.main, "requested", self.main.total)

    @property
    def findings(self):
        out = list(self.main.findings)
        if self.app and self.app is not self.main:
            out += self.app.findings
        return [{**f, "text": self.words(f["text"])} for f in out]

    def words(self, text: str) -> str:
        """A contractor with no loan has applications and an owner, not draws and a lender."""
        if self.main is not self.app:
            return text
        for old, new in ((r"\bthe loan or contract\b", "the contract"), (r"\bThe loan or contract\b", "The contract"), (r"\bthe loan and the contract\b", "the contract"), (r"\blender or owner\b", "owner"), (r"\bthis draw\b", "this application"), (r"\b(current|previous|earlier|last) draw\b", r"\1 application"), (r"\bdraw (\d+)\b", r"application \1")):
            text = re.sub(old, new, text)
        return text

    @property
    def notes(self):
        """What the reader of the package sees. A draft shows every open item. A clean package shows only the reasons that were given."""
        return self.ordered if not self.ok else [f for f in self.ordered if re.search(r"(?i)reason given|approved by|approval given", f["text"])]

    @property
    def ordered(self): return sorted(self.findings, key=lambda f: f["level"] != "STOP")

    @property
    def ok(self): return not any(f["level"] == "STOP" for f in self.findings)

    @property
    def waiver_warning(self):
        return DISCLAIMER.replace("the lender", "the owner") if self.main is self.app else DISCLAIMER

    def report(self):
        rows = [f"{self.project.get('name')}, {'application' if self.main is self.app else 'draw'} {self.n}: {money(self.total)}"]
        if not self.reserve and self.main is not self.app:
            rows.append(f"Lender advance: {money(self.main.loan_this_draw)} | Borrower equity: {money(self.main.equity_this_draw)}")
            rows.extend(self.projection)
        rows += [f"{f['level']:6} {f['rule']}: {f['text']}" for f in self.ordered]
        stops = sum(f["level"] == "STOP" for f in self.findings)
        rows.append(f"{stops} STOP, {len(self.findings) - stops} REVIEW. " + ("No blocking items found. Look at every page before you sign." if self.ok else "Not ready to send."))
        return "\n".join(rows)

    def build(self):
        """Write to a new folder first. A failure never leaves half a package."""
        import documents as D
        from waivers import fill
        new = Path(tempfile.mkdtemp(prefix="out_new_", dir=self.dir))
        try:
            return self.write(D, fill, new)
        except BaseException:  # never leave half a package behind
            shutil.rmtree(new, ignore_errors=True)
            raise

    def write(self, D, fill, new):
        out, old = self.dir / "out", self.dir / "out_previous"
        (new / "waivers_to_sign").mkdir(parents=True)
        slug = f"draw_{self.n:02d}"
        lender = None if self.reserve or self.main is self.app else self.main
        books = {}  # work out the lender's own workbooks first: a fault in one makes the whole package a draft
        for name, content in self.lender_filled.items():
            if name.lower().endswith(".pdf"):
                continue
            target = new / name
            target.write_bytes(content)
            try:
                book = D.recalculated(target)
                if book is not None:
                    D.no_errors(book)
            except DrawError as e:
                book = None
                self.add("STOP", "lender-form-not-filled", f"{name}: {e}. Open the form in Excel and find out why.")
            except (OSError, ValueError, KeyError) as e:
                book = None
                self.add("REVIEW", "lender-form-not-checked", f"{name}: the totals could not be worked out here ({type(e).__name__}). Open it in Excel and look at them.")
            books[name] = book
        clean = self.ok
        try:
            checked = D.write_workbook(new / "book.xlsx", self.app, lender, self.reserve, self.notes, self.about())
            if checked.startswith("NOT CHECKED"):
                self.add("REVIEW", "excel-not-checked", checked)
        except DrawError as e:
            checked = f"FAILED: {e}"
            self.add("STOP", "excel-does-not-match", f"{e} Do not send the Excel file.")
        draft, tag, parts = not self.ok, "DRAFT_" if not self.ok else "", []
        if draft and clean:
            D.mark_book(new / "book.xlsx")
        (new / "book.xlsx").rename(new / f"{tag}{slug}.xlsx")
        for i, content in self.filled.items():
            target = new / f"{i}_to_sign.pdf"
            target.write_bytes(content)
            if draft:
                D.stamp(target)
            self.checklist.append([forms.registry()[i]["name"], "To sign", "Official form, filled. Signature and date are blank."])
            parts.append((forms.registry()[i]["name"], target))
        for name, content in self.lender_filled.items():
            target = new / f"{tag}{name}"
            if name in books:
                (new / name).rename(target)
            else:
                target.write_bytes(content)
            if target.suffix.lower() == ".pdf":
                if draft:
                    D.stamp(target)
                parts.append((f"Lender form, {name}", target))
            else:
                if books[name] is not None and target.suffix.lower() == ".xlsx":
                    D.store_values(target, books[name])
                if draft and target.suffix.lower() != ".pdf":
                    D.mark_book(target)
        if self.reserve:
            for title, path in self.attach:
                if not any(row[0] == title for row in self.checklist):
                    self.checklist.append([title, "Included", "See the attachment bookmark in this package."])
            for name in self.lender_filled:
                self.checklist.append([name, "Lender form", "Check signature lines." if name.lower().endswith(".pdf") else "Excel file supplied separately."])
        self.checklist = [[self.words(str(v)) for v in row] for row in self.checklist]
        extra = {"checklist": self.checklist, "findings": self.notes, "excluded": self.excluded}
        if self.reserve:
            D.reserve_pdf(new / "1_request.pdf", self.project, self.reserve, draft, **extra)
            parts.append(("Reserve request", new / "1_request.pdf"))
        elif lender:
            D.draw_pdf(new / "1_request.pdf", self.project, self.main, draft, **extra)
            parts.append(("Draw request", new / "1_request.pdf"))
        if self.app:
            D.pay_app_pdf(new / "2_pay_application.pdf", self.project, self.app, draft, self.notices, None if lender else extra)
            parts.append(("Application for payment", new / "2_pay_application.pdf"))
        notes = self.waivers(D, fill, new / "waivers_to_sign")
        pages = D.merge(new / f"{tag}{slug}_package.pdf", parts + self.attach)
        self.section_pages = {}
        start = 1
        for _, section in parts:
            self.section_pages[section.name] = start
            start += len(D.PdfReader(str(section)).pages)
        block = lambda title, rows: f"\n{title}:\n" + "\n".join(rows) + "\n" if rows else ""
        forms_made = [f"- {tag}{x}" + ("" if x.lower().endswith(".pdf") else (". Send this file beside the package" if self.ok else ". This draft must not be sent")) for x in self.lender_filled]
        warning = self.waiver_warning + "\n\n" if notes or self.data.get("waivers") else ""
        text = (warning + self.report() + f"\n\nExcel: {checked}\nPackage: {pages} pages\n" + block("Who must sign", self.signers())
                + block("Lender's own form, filled. Look at each figure on it", forms_made) + block("Waivers to sign", notes) + block("Left out of this draw", [f"- {x[0]}: {', '.join(str(v) for v in x[1:4] if v)}{'. ' if any(x[1:4]) else ''}{x[4]}" for x in self.excluded])
                + block("Forms checked against the official source", self.form_notes()))
        (new / "READ_FIRST.txt").write_text(text, encoding="utf-8")
        import handoff
        (new / "PRIVATE_INTAKE.txt").write_text(handoff.intake(self), encoding="utf-8")
        manifest = {**self.fingerprint(), "clean": self.ok, "outputs": self.outputs(new)}
        (new / ".build.json").write_text(json.dumps(manifest), encoding="utf-8")
        moved = out.exists()
        if moved:
            if old.exists() or old.is_symlink():
                archive = Path(tempfile.mkdtemp(prefix="out_archive_", dir=self.dir))
                old.rename(archive / "out_previous")
            out.rename(old)
        try:
            new.rename(out)
        except OSError:
            if moved and not out.exists():
                old.rename(out)
            raise
        return text + f"\nWritten to {out}"

    def about(self):
        p = self.project
        what = "Application for payment" if self.main is self.app else "Reserve request" if self.reserve else "Draw request"
        return [("Project", p.get("name")), ("Request", f"{what} {self.n}" + ("" if self.ok else ", DRAFT")), ("Property", p.get("address")), ("Owner" if self.main is self.app else "Borrower", p.get("borrower")), ("Contractor", (p.get("contractor") or {}).get("name")),
                ("Lender", p.get("lender")), ("Loan number", p.get("loan_number")), ("Date", self.app.period_to if self.main is self.app else self.reserve.date if self.reserve else f"{self.main.period_from} to {self.main.period_to}"), ("Amount requested", money(self.total))]

    def values(self) -> dict:
        """Every figure that a lender's own form can use, by name."""
        p, d = self.project, lambda c: Decimal(c) / 100
        v = {k: p.get(k) or "" for k in ("name", "address", "borrower", "lender", "loan_number", "architect")}
        v = {"project": v.pop("name"), **v, "contractor": (p.get("contractor") or {}).get("name") or "", "number": self.n, "total": d(self.total)}
        if self.reserve:
            r = self.reserve
            v |= {"date": r.date, **{k: d(getattr(r, k)) for k in ("opening", "deposits", "interest", "previous", "available", "closing")}, "line.count": len(r.lines)}
            for i, x in enumerate(r.lines, 1):
                v |= {f"line.{i}.{k}": x.get(k) or "" for k in ("vendor", "invoice", "invoice_date", "description", "location", "completed", "code")} | {f"line.{i}.amount": d(x["cents"]), f"line.{i}.paid_on": (x.get("payment") or {}).get("date") or "", f"line.{i}.payment_ref": (x.get("payment") or {}).get("ref") or ""}
            for c, x in r.items.items():
                v |= {f"item.{c}.description": x["description"], f"item.{c}.budget": d(x["budget"]), f"item.{c}.previous": d(x["previous"]), f"item.{c}.this": d(x["this"]), f"item.{c}.left": d(x["budget"] - x["previous"] - x["this"])}
        elif self.main is not self.app:
            r = self.main
            v |= {"period_from": r.period_from, "period_to": r.period_to, "costs": d(r.total), "retainage_held": d(r.held + (self.app.retainage if self.app else 0)), "funds_left": d(r.sources_left), "balance_to_fund": d(r.balance_to_fund),
                  "equity.total": d(r.equity), "equity.previous": d(r.equity_previous), "equity.this_draw": d(r.equity_this_draw), "equity.left": d(r.equity_left),
                  "loan.total": d(r.loan), "loan.previous": d(r.loan_previous), "loan.this_draw": d(r.loan_this_draw), "loan.left": d(r.loan - r.loan_previous - r.loan_this_draw), "cost.count": len(r.costs)}
            keys = ("original", "changes", "revised", "previous", "this_draw", "drawn", "balance")
            for b in r.budget:
                v |= {f"budget.{b.code}.description": b.description, **{f"budget.{b.code}.{k}": d(getattr(b, k)) for k in keys}}
            for what in (*sorted({b.category for b in r.budget}), "total"):
                v |= {f"budget_{what}.{k}": d(sum(getattr(b, k) for b in r.budget if what in ("total", b.category))) for k in keys}
            for i, x in enumerate(r.costs, 1):
                pay = x.get("payment") or {}
                v |= {f"cost.{i}.{k}": x.get(k) or "" for k in ("vendor", "invoice", "invoice_date", "description", "code")} | {f"cost.{i}.amount": d(x["cents"]), f"cost.{i}.retainage": d(x["held"]), f"cost.{i}.invoice_total": d(x["cents"] + x["held"]), f"cost.{i}.paid_on": pay.get("date") or "", f"cost.{i}.payment_ref": pay.get("ref") or ""}
        if self.app:
            a = self.app
            v |= {f"app.{k}": d(getattr(a, k)) for k in ("original_contract", "change_orders", "contract_to_date", "completed_and_stored", "retainage", "earned_less_retainage", "previous_certificates", "payment_due", "balance_to_finish")} | {"app.number": a.number, "app.period_to": a.period_to}
            for x in a.lines:
                v |= {f"sov.{x.id}.description": x.description, **{f"sov.{x.id}.{k}": d(getattr(x, k)) for k in ("scheduled", "previous", "this_period", "stored", "completed", "balance", "retainage")}}
        return v

    def lender_forms(self):
        """Fill the lender's own forms with the figures of this draw, on every build."""
        self.lender_filled = {}
        for x in self.project.get("lender_forms") or []:
            if not x.get("form") or not x.get("map"):
                raise DrawError("lender_forms: each entry needs form and map, both inside the project folder")
            form, table = (self.root / x["form"]).resolve(), (self.root / x["map"]).resolve()
            if not form.is_relative_to(self.root) or not table.is_relative_to(self.root):
                raise DrawError("lender_forms: keep the form and its map inside the project folder")
            if f"lender_{form.name}".lower() in {n.lower() for n in self.lender_filled}:
                self.add("STOP", "lender-form-not-filled", f"{form.name}: two lender forms have this file name, and one would replace the other. Rename one.")
                continue
            try:
                mapping, typed = template.resolve(load(table), self.values())
                if self.reserve and form.suffix.lower() == ".pdf" and not mapping.get("positions"):
                    template.check_reserve_balances(form, mapping, self.values())
                with tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp) / form.name
                    template.fill(form, mapping, out, locked=True)
                    self.lender_filled[f"lender_{form.name}"] = out.read_bytes()
            except DrawError as e:
                self.add("STOP", "lender-form-not-filled", f"{form.name}: {e}")
                continue
            if typed:
                self.add("REVIEW", "lender-form-typed", f"{form.name}: these figures were typed in the map and do not come from this draw: {', '.join(typed)}. They stay the same in the next draw. Compare each one, or use a name from draw.py values.")

    def fingerprint(self) -> dict:
        lender = {str(x[k]): sha(self.root / x[k]) for x in self.project.get("lender_forms") or [] for k in ("form", "map") if x.get(k) and (self.root / x[k]).is_file()}
        register = self.root / "funding.json"
        return {"project": data_sha(self.root / "project.json"), "inputs": self.inputs(self.n), "lender_forms": lender, "total": self.total,
                **({"funding": sha(register)} if register.exists() else {})}

    @staticmethod
    def outputs(folder):
        return {f.relative_to(folder).as_posix(): sha(f) for f in folder.rglob("*")
                if f.is_file() and f != folder / ".build.json" and not f.name.startswith(".")}

    def was_built(self):
        """Only what was built and sent can be closed."""
        f = self.dir / "out" / ".build.json"
        then = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        clean = then.pop("clean", None) if then else None
        outputs = then.pop("outputs", None) if then else None
        if then == json.loads(json.dumps(self.fingerprint())) and not clean:
            raise DrawError("The last package that was built is a DRAFT. READ_FIRST.txt says why. Run build again, and send the clean package. Then close")
        if then != json.loads(json.dumps(self.fingerprint())):
            raise DrawError(("No package was built for this draw. " if not then else "The project files changed after the last build, so the package that you sent can hold other figures. ") + "Run build, look at the new package, and send that one. Then close")

        if not outputs:
            raise DrawError("This build has no output record. Rebuild and compare it with the submitted documents before closing.")
        current = self.outputs(f.parent)
        changed = sorted(name for name, digest in outputs.items() if current.get(name) != digest)
        if changed:
            raise DrawError("Generated output changed or missing: " + ", ".join(changed) +
                            ". Compare with the submitted package and restore the original files before closing.")

    def paid(self, name: str, amount=None) -> str:
        """After the money for a closed draw arrived: the unconditional waiver for it. This is also the last step of a job."""
        import documents as D
        from waivers import fill
        f = self.dir / "closed.json"
        if not f.exists():
            raise DrawError(f"Draw {self.n} is not closed yet. Close it after you send it")
        record, alias = load(f), renamed(self.project)
        then, now = (record.get("terms") or {}).get("state"), self.project["property"]["state"]
        if then and then != now:
            raise DrawError(f"Draw {self.n} was closed for a property in {then}. property.state is now {now}. The state picks the waiver form. Correct it first")
        who = lambda n: alias.get(key(n), key(n))
        vk = who(name)
        people = {key(v["name"]): v for v in [*(self.project.get("vendors") or []), self.project.get("contractor") or {}] if v.get("name")}
        mine = sum(c["cents"] for c in record["costs"] if who(c.get("vendor")) == vk) + sum(a for n, a in record.get("carry_parts", []) if who(n) == vk)
        if vk not in people or mine <= 0:
            raise DrawError(f"{name!r} was not paid in draw {self.n}. The names there are: {', '.join(sorted({c['vendor'] for c in record['costs']}))}")
        if people[vk].get("lien_rights") is False:
            raise DrawError(f"{name} has no lien rights in the project file, so it gives no waiver")
        after = self.at(self.n + 1) / "draw.json"
        cut = (load(after).get("last_draw_paid") or {}) if after.exists() else {}
        if amount is None and cut.get("ask_again") and vk in {who(x.get("vendor")) for x in [cut, *(cut.get("split") or [])]}:
            raise DrawError(f"Draw {self.n + 1} says that the lender paid {name} less than {money(mine)}. Add the amount that arrived to this command")
        got = cents(amount, "amount") if amount is not None else mine
        if not 0 < got <= mine:
            raise DrawError(f"The draw had {money(mine)} for {name}. The amount must be more than zero and not more than that")
        last = vk in {who(v) for v in record.get("finals", [])}
        rest = mine - got if last else 0
        last = last and not rest  # a part of the final payment gets a progress waiver
        w = fill(self.project, people[vk], {"vendor": people[vk]["name"], "kind": "unconditional", "for": "current", "cents": got, "through": record["period_to"], "scope": "final" if last else "progress", "app_no": str(self.n)})
        blocked = forms.gate(f"WAIVER-{self.project['property']['state']}") if w["form"] else None
        if blocked and blocked[0] == "STOP":
            raise DrawError(blocked[1])
        folder = self.dir / "after_payment"
        folder.mkdir(exist_ok=True)
        plain = lambda n: re.sub(r"[^A-Za-z0-9]+", "_", n).strip("_")
        twins = sorted(k for k, v in people.items() if plain(v["name"]).lower() == plain(people[vk]["name"]).lower())  # A&B and A-B give one file name
        out = folder / (plain(people[vk]["name"]) + (f"_{twins.index(vk) + 1}" if len(twins) > 1 else "") + "_unconditional" + ("_final" if last else "") + ".pdf")
        if got < mine and out.exists():  # a second part must not replace the waiver for the first
            out = out.with_name(f"{out.stem}_{got // 100}_{got % 100:02d}.pdf")
        D.waiver_pdf(out, w)
        mark_unsigned(out)
        (folder / "READ_BEFORE_SIGNING.txt").write_text(self.waiver_warning + "\n", encoding="utf-8")
        return "\n".join([self.waiver_warning, "", f"Wrote {out}", f"Unconditional {'final' if last else 'progress'} waiver, {people[vk]['name']}, {money(got)}, through {record['period_to']}, form {w['form'] or 'general'}.", "Get it signed only when the money is in the vendor's bank account." + (" A final waiver gives up all lien rights." if last else ""), *([f"This was to be the final payment, but {money(rest)} of it is still owed. So this is a progress waiver. Get the final waiver only after all the money arrived."] if rest else []), *w["notes"],
                          *([f"Fill by hand: {', '.join(BLANKS.get(b, b.replace('_', ' ')) for b in w['blanks'])}"] if w["blanks"] else [])])

    def signers(self):
        out, owner = [], self.project.get("borrower") or "NOT GIVEN"
        if self.main is not self.app:
            out.append(f"- {owner}, borrower: the statement in 1_request.pdf")
        out += [f"- {SIGNERS.get(i, owner).format(owner=owner, gc=(self.project.get('contractor') or {}).get('name') or 'the contractor')}: {i}_to_sign.pdf. Read the certification on it first" for i in self.filled]
        if self.app:
            out.append(f"- {self.project.get('contractor', {}).get('name') or 'NOT GIVEN'}, contractor: the statement in 2_pay_application.pdf")
            out.append(f"- {self.project.get('architect') or owner}, architect or owner: the review in 2_pay_application.pdf")
        for name in self.lender_filled:
            out.append(f"- Check {name} for lender-required signatures, dates and certifications. Confirm who signs each blank.")
        for filename, page in getattr(self, "section_pages", {}).items():
            out = [line.replace(filename, f"{filename} (section starts on package page {page})") for line in out]
        return out

    def form_notes(self):
        status, reg, out = forms.read_status(), forms.registry(), []
        for i in self.form_ids:
            s, name = status.get(i), reg.get(i, {}).get("name", i)
            c = (s or {}).get("confirmed")
            out.append(f"- {name}: " + (f"{s['result']}, checked {s['checked']}" + (f", confirmed {c['date']} by {c['by']}" if c else "") if s else "NEVER CHECKED"))
        return out

    def waivers(self, D, fill, folder):
        vendors = {key(v["name"]): v for v in self.project.get("vendors", [])}
        needs = list(getattr(self.main, "waivers_required", []))
        if self.main is self.app:
            c = self.project["contractor"]
            vendors[key(c["name"])] = c
            needs = self.app_waivers()
        # Waivers must be signed before the package can be clean, so a missing paper does not make them a draft.
        draft = any(f["level"] == "STOP" and f["rule"] not in COLLECT for f in self.findings)
        notes = []
        paid_names = {key(x) for x in self.data.get("previous_paid", [])}
        signed = {(key(w.get("vendor")), w.get("kind"), w.get("for")) for w in self.data.get("waivers", []) if w.get("signed") is True and w.get("file")}
        bad = any(f["rule"].startswith("waiver-") and f["level"] == "STOP" for f in self.findings)
        for r in needs:
            v = vendors[key(r["vendor"])]
            if (key(r["vendor"]), r["kind"], r["for"]) in signed and not bad:
                continue  # it came back signed, and nothing is wrong with it
            line = self.words(f"- {r['vendor']}, {r['kind']}, {r['for']} draw, {money(r['cents'])}")
            if r["for"] == "previous" and key(r["vendor"]) not in paid_names:
                notes.append(line + ": NOT WRITTEN. Confirm this vendor was paid, then add the name to previous_paid.")
                continue
            if r["cents"] <= 0:
                notes.append(line + ": NOT WRITTEN. There is no payment to waive for.")
                continue
            w = fill(self.project, v, {**r, "scope": self.scope(r), "app_no": str(self.n - (r["for"] == "previous"))})
            blocked = forms.gate(f"WAIVER-{str(self.project['property']['state']).upper()}") if w["form"] else None
            if blocked and blocked[0] == "STOP":
                notes.append(line + ": NOT WRITTEN. " + blocked[1])
                continue
            name = re.sub(r"[^A-Za-z0-9]+", "_", r["vendor"]).strip("_") + f"_{r['for']}_{r['kind']}.pdf"
            if (folder / name).exists():  # two names that differ only in signs, such as A&B and A-B
                name = name[:-4] + f"_{len(notes) + 1}.pdf"
            D.waiver_pdf(folder / name, w)
            if draft:
                D.stamp(folder / name)
            else:
                mark_unsigned(folder / name)
            (folder / "READ_BEFORE_SIGNING.txt").write_text(self.waiver_warning + "\n", encoding="utf-8")
            notes.append("\n    ".join([line + f": {name}, form {w['form'] or 'general'}" + (". DRAFT. The amounts are not final. Do not get it signed" if draft else "")] + w["notes"] + ([f"Fill by hand: {', '.join(BLANKS.get(b, b.replace('_', ' ')) for b in w['blanks'])}"] if w["blanks"] else [])))
        return notes

    def close(self):
        f = self.dir / "closed.json"
        if f.exists():
            raise DrawError("This draw is already closed. Put any fix in the next draw.")
        if not self.ok:
            raise DrawError("This draw cannot be closed. Fix these first:\n" + "\n".join(f"  {f['rule']}: {f['text']}" for f in self.ordered if f["level"] == "STOP"))
        extra = {"inputs": self.inputs(self.n), "terms": self.terms_now(), "papers": self.files.papers(), "finals": self.finals()}
        if self.main is self.app:
            record = seal({"number": self.n, "period_from": self.app.period_to, "period_to": self.app.period_to, "basis": "invoiced", "total": self.app.payment_due, "equity": 0, "loan": 0,
                           "costs": [{"vendor": self.project["contractor"]["name"], "invoice": f"App {self.n}", "invoice_date": self.app.period_to, "code": "", "cents": self.app.payment_due}]}, self.history, **extra)
        else:
            record = (freeze_reserve if self.reserve else freeze)(self.main, self.history, **extra)
        f.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
        more = "" if self.reserve or self.main is self.app else f" When the lender pays, ask how much it paid. If it was less than {money(record['loan'])}, write last_draw_paid in the next draw."
        then = "" if record["basis"] == "paid" and self.main is not self.app else f' After the money arrives, run: draw.py paid PROJECT {self.n} "VENDOR"'
        return self.words(f"Draw {self.n} is closed at {money(record['total'] + record.get('carried', 0))}.") + more + then + " Record submission and cleared funding separately in PROJECT/funding.json. See references/funding.md."


def main(argv):
    if (len(argv) == 3 and argv[0] == "rehab") or (len(argv) == 4 and argv[0] in ("discover", "review-scans")):
        try:
            from rehab import Rehab
            review = Rehab(*argv[1:])
            if review.discovery:
                print("Private inventory:", review.discovery.folder / "inventory.json")
            if argv[0] == "review-scans":
                from review_scans import interactive
                interactive(review)
            folder = review.build()
            print(f"{money(review.total)} requested. {len(review.issues)} open items. Review {folder}")
            return 0 if review.ok else 1
        except Exception as exc:
            print(f"Cannot prepare reimbursement: {exc}", file=sys.stderr)
            return 2
    if not (len(argv) == 3 and argv[0] in ("check", "build", "close", "values", "intake", "deliver") or len(argv) in (4, 5) and argv[0] == "paid"):
        print(__doc__)
        return 2
    try:
        job = Job(argv[1], argv[2])
        if argv[0] in ("intake", "deliver"):
            import handoff
            print(handoff.intake(job) if argv[0] == "intake" else handoff.delivery(job))
            return 0 if job.ok else 1
        if argv[0] == "paid":
            print(job.paid(*argv[3:]))
            return 0
        if argv[0] == "values":
            print("\n".join(f"{{{k}}}\t{v:,.2f}" if isinstance(v, Decimal) else f"{{{k}}}\t{v}" for k, v in job.values().items()))
            return 0
        if argv[0] == "close" and not (job.dir / "closed.json").exists() and job.ok:
            job.was_built()
        print(job.report() if argv[0] == "check" else job.build() if argv[0] == "build" else job.close())
        return 0 if job.ok else 1
    except (DrawError, OSError, KeyError, ValueError, TypeError) as e:
        print(f"CANNOT RUN: {'missing ' + str(e) if isinstance(e, KeyError) else e}", file=sys.stderr)
        return 2
    except Exception as e:  # a crash must not look like a list of open items
        print(f"CANNOT RUN: a value in the project files has the wrong form ({type(e).__name__}: {e})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
