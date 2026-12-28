"""The files behind the numbers: is each one there, readable, used once and in the right place?

The tool can test a file. It cannot judge a signature or a photo. A person must look at each page.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter

from engine import DrawError, cents, flag, money
from owner import key

logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # a bad file gets a finding, not a line of noise


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def data_sha(path: Path) -> str:
    """Spaces and line ends do not count. Any changed value does."""
    return hashlib.sha256(json.dumps(json.loads(path.read_text(encoding="utf-8")), sort_keys=True).encode()).hexdigest()


def unreadable(path: Path) -> str | None:
    kind = path.suffix.lower()
    try:
        if kind == ".pdf":
            if not len(PdfReader(str(path)).pages):
                return "it has no pages"
        elif kind in (".jpg", ".jpeg", ".png"):
            with Image.open(path) as im:
                im.verify()
        else:
            return "only PDF, JPG and PNG can go in the package. Save it as PDF"
    except Exception as e:  # any failure means the lender cannot open it either
        return f"it cannot be opened ({type(e).__name__})"
    return None


READ_PAGES = 40


def words_in(path: Path) -> str:
    """Text of a PDF, or nothing for a scan or a photo."""
    if path.suffix.lower() != ".pdf":
        return ""
    return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages[:READ_PAGES])


FIGURE = re.compile(r"(?<!\d)(?<!\d[.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?(?![\d]|[.,]\d)")


def figures(text: str) -> set[int]:
    """Every whole number and amount on the page, in cents. 16,500.00 is not 6,500.00."""
    return {cents(m) for m in FIGURE.findall(text)}


def largest(text: str) -> int | None:
    """The largest figure that looks like money: it has cents, a comma or a dollar sign."""
    found = [cents(m) for m in FIGURE.findall(text) if "." in m or "," in m] + [cents(m) for m in re.findall(r"\$\s?(\d+)(?![\d.,]*\d)", text)]
    return max(found, default=None)


MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
WRITTEN = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b|(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", re.I)


def dates(text: str) -> list[str]:
    """Every date on the page, in order, as 2026-02-28."""
    out = []
    for m in WRITTEN.finditer(text):
        a = m.groups()
        y, mo, d = a[:3] if a[0] else (a[5], a[3], a[4]) if a[3] else (a[8], MONTHS.index(a[6].lower()) + 1, a[7])
        out.append(f"{int(y) + (2000 if int(y) < 100 else 0):04d}-{int(mo):02d}-{int(d):02d}")
    return out


def has_number(text: str, number: str) -> bool:
    """The invoice number as a whole, not as a part of a longer one. Spaces and dashes do not count."""
    n = key(number)
    if not n:
        return False
    side = lambda c: r"\d" if c.isdigit() else "[a-z]"
    return re.search(rf"(?<!{side(n[0])})" + r"[\W_]*".join(map(re.escape, n)) + rf"(?!{side(n[-1])})", text.lower()) is not None


def drawing(path: Path) -> str:
    """A hash of what the pages print. It stays the same when a file is copied or renamed."""
    parts = [p.get_contents() for p in PdfReader(str(path)).pages]
    data = b"|".join(c.get_data() for c in parts if c is not None)  # an unread stream object counts as false, so test for None
    if not data:
        raise DrawError(f"{path.name}: the page is empty")
    return hashlib.sha256(data).hexdigest()


def mark_unsigned(path: Path):
    """Write that hash into a waiver form, so that the tool knows its own unsigned form again."""
    w = PdfWriter(clone_from=str(path))
    w.write(str(path))
    w = PdfWriter(clone_from=str(path))
    w.add_metadata({"/UnsignedForm": drawing(path)})
    w.write(str(path))


def marked(path: Path) -> bool:
    """True when something was put on the page that the tool did not print: a picture, a stamp or a signature field."""
    return any(p.get("/Annots") or len(p.images) for p in PdfReader(str(path)).pages)


def is_unsigned(path: Path) -> bool:
    r = PdfReader(str(path))
    mark = (r.metadata or {}).get("/UnsignedForm")
    return bool(mark) and not marked(path) and mark == drawing(path)


ESTIMATE = re.compile(r"(?i)\b(?:estimate only|this is (?:not an invoice|an estimate)|not an invoice|quotation|estimate|quote|proposal)\b")
JOB_SITE = re.compile(r"(?im)\b(?:job|job ?site|site|property|project|service|work|ship to|location)(?: (?:site|address|location|name))?\s*:[^\n]{0,60}?(?<![\d-])(\d{2,6})\s+(?:[NSEW]\.?\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+(?:st|street|ave|avenue|rd|road|dr|drive|ln|lane|blvd|way|ct|court|pl|place|pkwy|parkway|cir|circle|hwy|highway|ter|terrace)\b[^\n]*")


class Evidence:
    def __init__(self, folder: Path, number: int, project: dict, data: dict, history: list[dict], add, rows: list[dict]):
        self.base, self.n, self.project, self.data, self.history, self.add = (folder / "files").resolve(), number, project, data, history, add
        self.attach, self.checklist, self.excluded, self.hashes, self.texts = [], [], [], {}, {}
        self.same = {}  # what a file says: its words, or its bytes when it has no words
        self.named = []  # role, title, file, vendor
        self.rows = rows  # the same dicts that go into the closed record
        self.collect()
        self.open_files(folder)
        self.shared()
        self.earlier()
        self.wording()
        self.left_over()

    def find(self, name) -> Path:
        """Files stay inside the draw folder."""
        p = (self.base / str(name)).resolve()
        if not p.is_relative_to(self.base):
            raise DrawError(f"{name}: files must be inside {self.base}")
        return p

    def collect(self):
        put = lambda role, title, file, vendor=None: self.named.append((role, title, str(file), vendor))
        for x in self.rows:
            v = x.get("vendor")
            if x.get("file"):
                put("invoice", f"Invoice {x.get('invoice') or 'with no number'}, {v}", x["file"], v)
            for b in x.get("bids") or []:
                put("bid", f"Bid, {b['vendor']}, {b['amount']}", b["file"], b["vendor"])
            if x.get("photo"):
                put("photo", f"Photo, {x.get('description') or v}", x["photo"])
            if x.get("photo") and sum(not i.get("photo") for i in x.get("installations") or []) > 1:
                self.add("REVIEW", "shared-unit-photo", f"{x['photo']} covers several units. Verify every equipment ID and location against the sheet.")
            for item in x.get("installations") or []:
                self.checklist.append([f"Unit {item.get('unit')}, equipment {item.get('equipment_id')}", "Check photo", str(item.get("photo") or x.get("photo") or "Missing")])
                if item.get("photo"):
                    put("photo", f"Unit {item.get('unit')}, equipment {item.get('equipment_id')}", item["photo"])
            if (x.get("payment") or {}).get("file"):
                put("payment", f"Payment, {v}", x["payment"]["file"], v)
        for w in self.data.get("waivers", []):
            if flag(w, "signed", f"waiver, {w.get('vendor')}") and w.get("file"):
                put("waiver", f"Signed waiver, {w['vendor']}, {w['for']} draw", w["file"], w["vendor"])
        if self.data.get("lender_balance_file"):
            put("document", "Reserve account statement", self.data["lender_balance_file"])
        have = {key(d["name"]): d for d in self.data.get("documents", [])}
        for need in self.project.get("required_documents", []):
            if need.get("draws") and self.n not in need["draws"]:
                continue
            d = have.pop(key(need["name"]), None)
            if d and d.get("file"):
                # A line can supply the exact document also named on the lender checklist.
                role = {"invoice": "invoice", "completionphoto": "photo", "proofofpayment": "payment"}.get(key(need["name"]))
                if not any(r == role and file == d["file"] for r, _, file, _ in self.named):
                    put("document", need["name"], d["file"])
                self.checklist.append([need["name"], "Included", need.get("clause", "")])
            elif d and d.get("sent_by"):
                self.checklist.append([need["name"], "Sent by others, NOT SEEN", str(d["sent_by"])])
                self.add("REVIEW", "document-sent-by-others", f"{need['name']}: the project file says {d['sent_by']} sends it. The tool has not seen it. Ask the lender if it arrived.")
            else:
                self.checklist.append([need["name"], "MISSING", need.get("clause", "")])
                self.add("STOP", "document-missing", f"The lender requires {need['name']}. It is missing.")
        for d in have.values():
            if d.get("file"):
                put("document", d["name"], d["file"])

    def open_files(self, folder):
        done = {}
        self.unsigned = {sha(p) for o in ("out", "out_previous") for p in (folder / o / "waivers_to_sign").glob("*.pdf")}
        for role, title, name, _ in self.named:
            p = self.find(name)
            if p in done:  # the same file under a second spelling, such as ./a.pdf
                for seen in (self.hashes, self.texts, self.same):
                    if done[p] in seen:
                        seen[name] = seen[done[p]]
                continue
            done[p] = name
            if not p.is_file():
                self.add("STOP", "file-not-found", f"{title}: {name} is not in the files folder.")
                continue
            self.hashes[name] = sha(p)
            bad = unreadable(p)
            if bad:
                self.add("STOP", "file-unreadable", f"{title}: {name}: {bad}.")
                continue
            self.texts[name] = words_in(p)
            if p.suffix.lower() == ".pdf" and len(PdfReader(str(p)).pages) > READ_PAGES:
                self.add("REVIEW", "paper-too-long", f"{title}: {name} has more than {READ_PAGES} pages. The tool read only the first {READ_PAGES}. Read the rest, or save only the pages that belong to this draw.")
            words = " ".join(self.texts[name].split())
            self.same[name] = "text:" + hashlib.sha256(words.encode()).hexdigest() if len(words.split()) >= 8 else self.hashes[name]
            if role == "waiver" and p.suffix.lower() == ".pdf":
                if is_unsigned(p):
                    self.unsigned.add(self.hashes[name])
                elif not marked(p) and re.search(r"_{8,}", self.texts[name]):
                    self.add("REVIEW", "waiver-looks-unsigned", f"{title}: the text of {name} still has a blank line, and there is no picture of a signature. A typed signature can be good. Look at the page.")
            self.attach.append((title, p))
        for x in self.rows:
            if x.get("file") in self.hashes:
                x["file_sha"] = self.hashes[x["file"]]

    def shared(self):
        """One piece of paper cannot prove two different things."""
        by = {}
        for role, title, name, vendor in self.named:
            if name in self.hashes:
                by.setdefault(self.same.get(name, self.hashes[name]), []).append((role, title, vendor))
                if role == "waiver" and self.hashes[name] in self.unsigned:
                    self.add("STOP", "waiver-is-blank-form", f"{title}: {name} is the unsigned form that this tool wrote.")
        for uses in by.values():
            roles, vendors = {r for r, _, _ in uses}, {key(v) for _, _, v in uses if v}
            names = "; ".join(dict.fromkeys(t for _, t, _ in uses))
            if "waiver" in roles and len(roles) > 1:
                self.add("STOP", "waiver-file-wrong", f"The same file is used as a signed waiver and as something else: {names}.")
            elif len(roles) > 1 or len(vendors) > 1 or (roles <= {"waiver", "photo", "bid"} and len(uses) > 1):
                self.add("REVIEW", "file-used-twice", f"One file is used for: {names}. Make sure that it shows each one.")
        waivers = set()
        for n, x in enumerate(self.rows, 1):  # each advance needs three different papers. Two advances can share a paper
            names = [str(b["file"]) for b in x.get("bids") or [] if isinstance(b, dict) and str(b.get("file")) in self.hashes] if x.get("advance") is True else []
            if len(names) >= 3 and len({self.same.get(b, self.hashes[b]) for b in names}) < 3:
                self.add("STOP", "hud-three-bids", f"line {n}: {', '.join(names)} are not three different papers. HUD asks for three bids (Handbook 4350.1, 4-15).")
        for w in self.data.get("waivers", []):
            if w.get("file") in self.hashes:
                one = (self.same.get(w["file"], self.hashes[w["file"]]), key(w.get("vendor")), w.get("kind"), w.get("for"))
                if one in waivers:
                    self.add("STOP", "waiver-listed-twice", f"{w['file']}: the same signed waiver from {w['vendor']} is listed twice. One waiver counts once. List it once, with the amount that is on the paper.")
                waivers.add(one)
        numbers = {}
        for x in self.rows:
            if x.get("file_sha") and x.get("invoice"):
                numbers.setdefault(x["file_sha"], set()).add(str(x["invoice"]))
        for names in numbers.values():
            if len(names) > 1:
                self.add("REVIEW", "file-used-twice", f"One file is the paper for invoices {', '.join(sorted(names))}. Make sure that it holds each one.")

    def earlier(self):
        old = {c["file_sha"]: (h["number"], c) for h in self.history for c in h["costs"] if c.get("file_sha")}
        for x in self.rows:
            if x.get("file_sha") in old:
                n, c = old[x["file_sha"]]
                why = x.get("repeat_reason")
                self.add("REVIEW" if why else "STOP", "file-drawn-before", f"{x.get('vendor')}, invoice {x.get('invoice')}: the same file was the paper for invoice {c.get('invoice')} in draw {n}." + (f" Reason given: {why}" if why else " If it is a second part of the invoice, say so in repeat_reason."))

        used = {}
        for h in self.history:
            for digest, what in h.get("papers", {}).items():
                used.setdefault(digest, (h["number"], what))
        for x in self.rows:
            before = used.get(self.same.get(x.get("file")))
            if before and x.get("file_sha") not in old:
                why = x.get("repeat_reason")
                self.add("REVIEW" if why else "STOP", "file-drawn-before", f"{x.get('vendor')}, invoice {x.get('invoice')}: {x['file']} has the same words as a paper from draw {before[0]}: {before[1]}." + (f" Reason given: {why}" if why else " If it is a second part of the invoice, say so in repeat_reason."))
        for role, title, name, _ in self.named:
            exact = used.get(self.hashes.get(name))
            before = exact or used.get(self.same.get(name))
            if role == "invoice" or not before:
                continue  # an invoice is tested above
            text = f"{title}: {name} was already used in draw {before[0]} as: {before[1]}."
            if role == "waiver":
                w = next(w for w in self.data["waivers"] if str(w.get("file")) == name)
                if exact:
                    self.add("STOP", "paper-used-before", text + " A waiver covers one payment. Get a new one.")
                elif w.get("for") == "previous" or w.get("paper_reason"):  # some states print one form for both steps, so the words can be the same
                    self.add("REVIEW", "paper-used-before", f"{title}: {name} has the same words as a paper from draw {before[0]}: {before[1]}. Make sure that it was signed again, after the money arrived." + (f" Reason given: {w['paper_reason']}" if w.get("paper_reason") else ""))
                else:
                    self.add("STOP", "paper-used-before", f"{title}: {name} has the same words as a paper from draw {before[0]}: {before[1]}. A waiver covers one payment. Get a new one. If it is a new one, say so in paper_reason.")
            else:
                self.add("REVIEW", "paper-used-before", text + " Make sure that it belongs to this draw too.")

    def papers(self) -> dict:
        """What each file proved. It goes into the closed record."""
        out = {}
        for _, title, name, _ in self.named:
            if name in self.hashes:
                out.setdefault(self.hashes[name], title)
                out.setdefault(self.same.get(name, self.hashes[name]), title)
        return out

    def wording(self):
        """When a PDF has text, look for the figures in it. A scan has none, so nothing is said about it."""
        sums = {}
        for x in self.rows:
            if x.get("file") and x.get("invoice"):
                sums.setdefault((self.same.get(x["file"], x["file"]), key(str(x["invoice"]))), []).append(x)  # by what the paper says, so a copy with another name adds up
        for rows in sums.values():
            name, number = rows[0]["file"], str(rows[0]["invoice"])
            total = sum(cents(x.get("amount"), "amount") + cents(x.get("retainage") or 0, "retainage") for x in rows)
            text = self.texts.get(name, "")
            if len(text.split()) < 8:
                continue
            guess = ESTIMATE.search(" ".join(text.split()[:60]))
            if guess:
                self.add("REVIEW", "paper-is-estimate", f"{name} says {guess[0]!r}. A lender pays for a bill, not for a price that was offered. Read the paper.")
            here = str(self.project.get("address") or "") + " " + str((self.project.get("property") or {}).get("legal") or "")
            for site in JOB_SITE.finditer(text):
                if here.strip() and not re.search(rf"(?<!\d){site[1]}(?!\d)", here):
                    self.add("REVIEW", "other-property", f"{name} is for work at {' '.join(site[0].split(':', 1)[1].split())[:80]!r}. This project is at {self.project['address']}. Make sure that the bill is for this property.")
                    break
            if not has_number(text, number):
                self.add("REVIEW", "invoice-file-differs", f"{name} does not show the number {number}. Read the paper.")
            if total > 0 and re.search(r"(?i)\bcredit (?:memo|note|invoice)\b", text):
                self.add("REVIEW", "credit-on-paper", f"{name} says that it is a credit, but {money(total)} is added to this draw. A credit is entered with a minus sign and credit_for.")
            if not total:
                continue  # a correction: the lines cancel
            top = largest(text)
            if top is not None and total > top and total in figures(text):
                self.add("REVIEW", "invoice-file-differs", f"{name} shows {money(total)} for invoice {number} only as a plain number. Make sure that it is the amount.")
            elif top is not None and total > top:
                why = next((x["paper_reason"] for x in rows if x.get("paper_reason")), None)
                self.add("REVIEW" if why else "STOP", "more-than-the-paper", f"This draw has {money(total)} for invoice {number}. The largest amount on {name} is {money(top)}." + (f" Reason given: {why}" if why else " Correct the amount. If the paper prints no total, say so in paper_reason."))
            elif abs(total) not in figures(text):
                self.add("REVIEW", "invoice-file-differs", f"{name} does not show {money(total)} for invoice {number}. Read the paper.")
        for x in self.rows:
            pay = x.get("payment") or {}
            text = self.texts.get(pay.get("file"), "")
            if len(text.split()) < 8:
                continue
            paid = cents(pay.get("amount") or x.get("amount"), "payment amount")
            whole = sum(cents((y.get("payment") or {}).get("amount") or y.get("amount"), "amount") for y in self.rows if (y.get("payment") or {}).get("file") == pay["file"])
            costs = sum(cents(y.get("amount"), "amount") for y in self.rows if (y.get("payment") or {}).get("file") == pay["file"])  # one check for several costs
            name_ok, sum_ok = key(x.get("vendor")) in key(text) or has_number(text, x.get("invoice") or ""), bool({paid, whole, costs, paid + cents(x.get("retainage") or 0, "retainage")} & figures(text))
            if not (name_ok and sum_ok):
                why = pay.get("ref") and x.get("paper_reason")
                self.add("STOP" if not name_ok and not sum_ok and not why else "REVIEW", "payment-file-differs", f"{pay['file']} is the proof that {x.get('vendor')} was paid {money(paid)}. The paper does not show {'the vendor or the amount' if not name_ok and not sum_ok else 'the vendor' if not name_ok else 'that amount'}. " + (f"Reason given: {why}" if why else "Get the right paper, or correct the entry."))
        checks = {}
        for x in self.rows:
            pay = x.get("payment") or {}
            if pay.get("ref") and pay.get("file"):
                checks.setdefault((key(x.get("vendor")), key(pay["ref"]), self.same.get(pay["file"], pay["file"])), []).append(x)
        for rows in checks.values():
            name = rows[0]["payment"]["file"]
            text = self.texts.get(name, "")
            asked = sum(cents(x.get("amount"), "amount") for x in rows)
            whole = max(cents(x["payment"].get("amount") or 0, "payment amount") for x in rows)
            if len(rows) < 2 or len(text.split()) < 8 or asked in figures(text) or (whole >= asked and whole in figures(text)):
                continue
            top, why = largest(text), next((x["paper_reason"] for x in rows if x.get("paper_reason")), None)
            self.add("REVIEW" if why else "STOP", "payment-short", f"Payment {rows[0]['payment']['ref']} to {rows[0].get('vendor')} is the proof for {len(rows)} costs, {money(asked)} in all. {name} does not show that amount" + (f". The largest amount on it is {money(top)}" if top is not None else "") + "." + (f" Reason given: {why}" if why else " One check cannot pay the same money twice."))
        told = self.data.get("lender_balance_file")
        if told and self.data.get("lender_balance") is not None and len(self.texts.get(told, "").split()) >= 5:
            shown = cents(self.data["lender_balance"], "lender_balance")
            if shown not in figures(self.texts[told]):
                self.add("STOP", "balance-not-on-statement", f"lender_balance is {money(shown)}. {told} does not show that figure. Copy the balance from the statement.")
        scans = [n for role, _, n, _ in self.named if role in ("invoice", "waiver", "payment") or n == told]
        scans = [n for n in scans if n in self.hashes and len(self.texts.get(n, "").split()) < (5 if n == told else 8)]
        if scans:
            self.add("REVIEW", "paper-not-read", f"The tool cannot read these papers, because they are scans or pictures: {', '.join(dict.fromkeys(scans))}. Compare the name, number, date and amount on each one with the list.")
        for w in self.data.get("waivers", []):
            text = self.texts.get(w.get("file"), "")
            if w.get("signed") and len(text.split()) >= 8:
                why = w.get("paper_reason")
                level, tail = ("REVIEW", f" Reason given: {why}") if why else ("STOP", " Get the right paper. If the tool read the page wrongly, say so in paper_reason.")
                ends = [d for part in re.split(r"(?i)\b(?:through|thru|up to)\b", text)[1:] for d in dates(part[:60])[:1]]
                if ends and str(w.get("through")) not in ends:
                    self.add(level, "waiver-through-differs", f"{w['file']} is listed as through {w.get('through')}, but the paper says through {', '.join(dict.fromkeys(ends))}.{tail}")
                if cents(w.get("amount"), "waiver amount") not in figures(text) or key(w["vendor"]) not in key(text):
                    self.add("REVIEW", "waiver-file-differs", f"{w['file']} does not show {w['vendor']} and {money(cents(w['amount']))}. Some final forms print no amount. Read the paper.")

    def left_over(self):
        used = {self.find(n) for _, _, n, _ in self.named}
        for i, x in enumerate(self.data.get("excluded", []), 1):
            if not x.get("file") or not x.get("reason"):
                self.add("STOP", "excluded-no-reason", f"Left out item {i} needs a file and a reason.")
                continue
            p = self.find(x["file"])
            if p in used:
                self.add("STOP", "excluded-but-used", f"{x['file']} is on the left out list and is also used in this draw.")
            used.add(p)
            self.excluded.append([x["file"], x.get("vendor") or "", x.get("invoice") or "", money(cents(x["amount"], "excluded amount")) if x.get("amount") else "", x["reason"]])
        if self.base.is_dir():
            for p in sorted(self.base.rglob("*")):
                if p.is_file() and not p.name.startswith(".") and p.resolve() not in used:
                    self.add("REVIEW", "file-not-used", f"{p.relative_to(self.base)} is in the files folder but nothing uses it. Use it, or list it under excluded with a reason.")
