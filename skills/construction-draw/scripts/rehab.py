"""Internal reimbursement from a designated cash account. No lender or waiver assumptions."""
from __future__ import annotations

import csv
import re
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from engine import DrawError, cents, day, load, money
from evidence import has_number, sha, unreadable, words_in


def key(value):
    return re.sub(r"[\W_]", "", str(value or "").casefold())


def reference(value):
    return key(re.sub(r"^(?:check|chk)\s*#?\s*(?=\d)", "", str(value).strip(), flags=re.I))


def number(value):
    m = re.fullmatch(r"#?(\d+)#?", str(value).strip())
    if not m or int(m[1]) < 1:
        raise DrawError(f"Invalid draw number {value!r}")
    return int(m[1])


def when(value):
    if isinstance(value, datetime):
        return value.date()
    for pattern in ("%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m-%d-%y"):
        try:
            return datetime.strptime(str(value), pattern).date()
        except ValueError:
            pass
    return day(value, "payment date")


def local(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise DrawError(f"Missing or outside project: {name}")
    return path


FIELDS = {
    "id": ("id", "row", "rowid", "lineid"),
    "draw": ("draw", "drawrequest", "drawnumber"),
    "date": ("date", "paymentdate"),
    "vendor": ("vendor", "vendorname", "payee"),
    "ref": ("ref", "reference", "paymentreference", "pocontract", "pocheck", "check"),
    "code": ("code", "budgetcode", "rehabcode"),
    "invoice": ("invoice", "invoicenumber"),
    "ordered": ("ordered", "poamount"),
    "paid": ("paid", "amountpaid", "paymentamount"),
    "cleared": ("cleared", "clearedbank"),
    "file": ("file", "paymentfile"),
}


def records(root, spec, required):
    path = local(root, spec["file"])
    if path.suffix.lower() == ".xlsx":
        wb = load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            sheet = wb[spec["sheet"]] if spec.get("sheet") else wb.active
            rows = list(sheet.values)
        finally:
            wb.close()
    elif path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    else:
        raise DrawError("Use a CSV or a values-only XLSX export.")
    start = int(spec.get("header", 1))
    if not 1 <= start <= len(rows):
        raise DrawError("Invalid header row")
    headings = [str(v or "").strip() for v in rows[start - 1]]
    fields = {}
    for field, aliases in FIELDS.items():
        custom = spec.get("columns", {}).get(field)
        matches = [i for i, h in enumerate(headings) if (h == custom if custom else
                   key(h) in aliases or (field == "id" and h == "#"))]
        if len(matches) > 1:
            raise DrawError(f"Ambiguous {field} column in {path.name}")
        if matches:
            fields[field] = matches[0]
        elif custom or field in required:
            raise DrawError(f"Missing {field} column in {path.name}")
    if len(set(fields.values())) != len(fields):
        raise DrawError("Map each column only once")
    for i, values in enumerate(rows[start:], start + 1):
        row = {k: values[j] if j < len(values) else None for k, j in fields.items()}
        if any(str(v).startswith("=") for v in row.values()):
            raise DrawError(f"{path.name} row {i}: export calculated values first")
        yield {k: str(v).strip() if v is not None and not isinstance(v, date) else v for k, v in row.items()}


def payment(row):
    vendor, ref, code = key(row["vendor"]), reference(row["ref"]), key(row["code"])
    amount = cents(row["paid"])
    if not (vendor and ref and code and amount > 0):
        raise DrawError("Each payment needs a vendor, reference, code and positive amount")
    return when(row["date"]), vendor, ref, code, amount


def matched(text, role, vendor, ident, amount):
    if not amount or not has_number(text, vendor):
        return False
    label = r"(?:check|chk|payment|reference|ref|wire|ach)" if role == "payment" else r"(?:invoice|inv|receipt|order)"
    # Bare mentions in prose must not absorb the next line's quantity.
    if role == "invoice" and re.search(r"(?im)^[ \t]*(?:estimate|quotation|quote|proposal)\b", text):
        return False
    prefix = r"(?:^[ \t]*" + label + r"\b\s*|\b" + label + r"\b[ \t]*)"
    ids = re.findall(prefix + r"(?:(?:no\.?|number|id|[#:])[#:\s]*)?([A-Z0-9][\w-]*\d[\w-]*|\d)\b",
                     text, re.I | re.M)
    if ids:
        if {key(v) for v in ids} != {key(ident)}:
            return False
    elif role == "payment" or not has_number(text, ident):
        return False
    if re.search(r"(?:\(|[-−])\s*\$?\s*[\d,]+\.\d{2}|\bcredit memo\b", text, re.I):
        return False
    if re.search(r"\b(?:bill(?:ed)? to|customer|ship to)\s*:?\s*" +
                 re.escape(str(vendor)), text, re.I):
        return False
    party = r"vendor|supplier" if role == "invoice" else r"payee|pay to the order of"
    for label in re.findall(r"\b(?:"+party+r")\b[ \t:]+([^\n]+)", text, re.I):
        if not key(label).startswith(key(vendor)):
            return False
    amounts = re.findall(r"(?<![\d.,\-])(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?!\d)", text)
    totals = re.findall(r"\b(?:grand total|total|amount paid|payment amount|check amount)\s*:?\s*\$?\s*([\d,]+\.\d{2})(?!\d)", text, re.I)
    return {cents(v) for v in (totals or amounts)} == {amount}


class Rehab:
    def __init__(self, folder, n, sources=None):
        self.root = Path(folder).resolve()
        self.config = p = load(local(self.root, "rehab.json"))
        self.n = number(n)
        self.input_files = [self.root / "rehab.json"] + [
            local(self.root, p[k]["file"]) for k in ("log", "register", "bank") if p.get(k)]
        self.input_hashes = [sha(path) for path in self.input_files]
        self.asof = day(p["as_of"], "as_of")
        if self.n != number(p["draw"]) or not str(p["name"]).strip():
            raise DrawError("Confirm project name and draw number")
        self.issues, self.lines, self.attachments, self.index = [], [], [], []
        self.budget = {key(k): cents(v) for k, v in p["budget"].items()}
        if (not self.budget or "" in self.budget or len(self.budget) != len(p["budget"])
                or min(self.budget.values()) < 0):
            raise DrawError("Budget codes must be unique, named and nonnegative")
        self.spent, self.committed = Counter(), Counter()
        self.import_rows()
        self.compare_bank()
        self.reconcile()
        self.discovery = None
        if sources is not None:
            from discovery import Discovery
            self.discovery = Discovery(self.root, sources, self.n)
        self.collect()
        if self.discovery:
            self.discovery.save(self)

    @property
    def ok(self):
        return not self.issues

    def import_rows(self):
        p, ids, previous = self.config, set(), set()
        if local(self.root, p["log"]["file"]) == local(self.root, p["register"]["file"]) and (
                p["log"].get("sheet") == p["register"].get("sheet")):
            raise DrawError("Use a separate payment register or a different sheet")
        self.history, self.prior = Counter(), 0
        self.requests, self.checks, self.invoices = Counter(), Counter(), Counter()
        self.names, self.invoice_files, self.payment_files = {}, {}, {}
        self.faces, self.displays = {}, {}
        self.by_party = Counter()
        splits = set()
        overrides = p.get("allocations", {})
        used = set()
        for row in records(self.root, p["log"], {"id","draw","date","vendor","ref","code","invoice","ordered","paid"}):
            if not row["ordered"] and not row["paid"]:
                continue
            rid = row["id"]
            if not rid or rid in ids:
                raise DrawError(f"Missing or duplicate row ID {rid}")
            ids.add(rid)
            draw = number(row["draw"]) if row["draw"] else None
            if draw and draw > self.n:
                continue
            if when(row["date"]) > self.asof:
                if draw:
                    self.issues.append(f"Row {rid} dated after cutoff")
                continue
            code = key(row["code"])
            if code not in self.budget:
                self.issues.append(f"Row {rid} has an unknown budget code")
            if row["ordered"]:
                purchase = cents(row["ordered"])
                party = key(row["vendor"])
                if purchase < 0 or not party:
                    self.issues.append(f"Row {rid}: verify credit or missing PO vendor")
                self.committed[code] += purchase
                self.by_party[party, code] += purchase
            if not row["paid"] or not cents(row["paid"]):
                continue
            if not draw:
                raise DrawError(f"Row {rid}: payment has no draw number")
            stamp, vendor, ref, code, amount = payment(row)
            self.spent[code] += amount
            self.by_party[vendor, code] -= amount
            override = overrides.get(rid, {})
            if set(override) - {"invoice", "file", "payment_file", "total"}:
                raise DrawError(f"Unknown allocation field on row {rid}")
            if rid in overrides:
                used.add(rid)
            invoice = override.get("invoice") or row["invoice"]
            ident = (vendor, key(invoice))
            if draw < self.n:
                if not ident[1]:
                    self.issues.append(f"Prior row {rid}: missing invoice ID. Confirm earlier installments.")
                self.prior += amount
                self.history[ident] += amount
                previous.add(ref)
                continue
            if not ident[1]:
                raise DrawError(f"Row {rid} needs an invoice or receipt ID")
            split = (ident, ref, code, amount)
            if split in splits:
                self.issues.append(f"Row {rid}: indistinguishable repeated allocation on payment {ref}")
            splits.add(split)
            if self.names.setdefault(ref, (vendor, stamp)) != (vendor, stamp):
                self.issues.append(f"Payment {ref} has conflicting vendors or dates")
            self.requests[code] += amount
            self.checks[ref] += amount
            self.invoices[ident] += amount
            self.displays[ident] = (row["vendor"], str(invoice))
            for field, group, groupkey, parse in [
                ("total", self.faces, ident, cents), ("file", self.invoice_files, ident, str),
                ("payment_file", self.payment_files, ref, str)]:
                if field in override:
                    v = parse(override[field])
                    if group.setdefault(groupkey, v) != v:
                        raise DrawError(f"Row {rid}: conflicting {field}")
            self.lines.append((rid, stamp.isoformat(), row["vendor"], ref, str(invoice), row["code"], amount))
        if not self.lines or used != set(overrides):
            raise DrawError("No current payments or unmatched allocation IDs")
        for ref in previous.intersection(self.checks):
            self.issues.append(f"Payment {ref} already used on an earlier draw")
        self.total = sum(self.checks.values())
        self.uncleared = 0
        paid, status = Counter(), {}
        for r in records(self.root, p["register"], {"date","vendor","ref","code","paid","cleared"}):
            if not r["paid"] or (r.get("draw") and number(r["draw"]) != self.n):
                continue
            entry = payment(r)
            ref = entry[2]
            paid[entry] += 1
            flag = key(r["cleared"])
            if flag not in ("yes", "true", "cleared", "no", "false", "pending"):
                self.issues.append(f"Payment {ref}: confirm clearance")
            clear = flag in ("yes","true","cleared")
            if status.setdefault(ref, clear) != clear:
                self.issues.append(f"Payment {ref}: conflicting clearance flags")
            if not clear:
                self.uncleared += entry[-1]
            if r.get("file") and self.payment_files.setdefault(ref, r["file"]) != r["file"]:
                raise DrawError(f"Conflicting evidence for payment {ref}")
        expected = Counter((day(d, "date"),key(v),r,key(k),a) for _,d,v,r,_,k,a in self.lines)
        if expected != paid:
            self.issues.append(f"Register mismatch: {sum((expected-paid).values())} missing and {sum((paid-expected).values())} extra payment lines")
        if self.uncleared:
            self.issues.append(f"Uncleared payments {money(self.uncleared)}. Verify bank clearance before authorization.")
        if self.total != cents(p["requested"]):
            self.issues.append("Requested amount differs from payment detail")
        for ident, current in self.invoices.items():
            face = self.faces.get(ident)
            if not face or current + self.history[ident] > face:
                self.issues.append(f"Invoice {self.displays[ident][1]}: missing total or cumulative payments exceed face value")
        for name, value in p["budget"].items():
            excess = max(self.spent[key(name)], self.committed[key(name)]) - cents(value)
            if excess > 0:
                self.issues.append(f"{name} exceeds budget by {money(excess)}")

    def compare_bank(self):
        """Compare the full check once. The optional extract uses positive disbursements."""
        self.bank_rows = []
        spec = self.config.get("bank")
        if not spec:
            return
        for source in ("log", "register"):
            other = self.config[source]
            if (local(self.root, spec["file"]) == local(self.root, other["file"])
                    and (not spec.get("sheet") or not other.get("sheet") or spec["sheet"] == other["sheet"])):
                raise DrawError("Bank extract must be independent of the payment sources")
        aliases = {key(k): key(v) for k,v in self.config.get("bank_payees", {}).items()}
        found = {}
        for r in records(self.root, spec, {"ref","vendor","date","paid"}):
            ref = reference(r["ref"])
            if ref not in self.checks:
                continue
            if ref in found:
                raise DrawError(f"Duplicate bank record for payment {ref}")
            found[ref] = (r["vendor"], when(r["date"]), cents(r["paid"]))
        for ref, claimed in self.checks.items():
            name, issued = self.names[ref]
            payee, posted, debit = found.get(ref, ("", None, None))
            differences = []
            if debit is None:
                differences.append("No bank row")
            else:
                if not key(payee) or aliases.get(key(payee), key(payee)) != name:
                    differences.append("Payee differs")
                if posted < issued or posted > self.asof:
                    differences.append("Check date")
                if debit != claimed:
                    differences.append(f"Bank less requested {money(debit-claimed)}")
            status = ", ".join(differences) or "Tied"
            if differences:
                self.issues.append(f"Bank payment {ref}: {status}")
            self.bank_rows.append([ref, payee, posted.isoformat() if posted else "", status,
                                   claimed/100, debit/100 if debit is not None else None])

    def reconcile(self):
        p = self.config
        self.cap = sum(self.budget.values())
        self.orders = sum(self.committed.values())
        self.paid = self.prior + self.total
        self.net = self.orders - self.paid
        self.pending = sum(max(0,v) for v in self.by_party.values())
        self.offset = self.pending - self.net
        if self.offset:
            self.issues.append(f"Payments exceed commitments in {sum(v < 0 for v in self.by_party.values())} vendor and code groups. Reconcile {money(self.offset)} before relying on offsets.")
        self.schedule = p.get("outstanding", [])
        if self.schedule:
            amounts = [cents(r["amount"]) for r in self.schedule]
            if any(not str(r["item"]).strip() for r in self.schedule) or sum(amounts) != self.net:
                self.issues.append("Outstanding schedule does not tie to net commitments")
            else:
                self.pending = sum(max(0,v) for v in amounts)
                if any(a < 0 for a in amounts):
                    self.issues.append("Confirm outstanding credits before counting them as cash")
        self.advance = cents(p["advance"])
        self.cash = cents(p["cash_before"])
        self.fees = cents(p["uncommitted_fees"])
        if min(self.advance, self.fees, self.cash) < 0:
            raise DrawError("Advance, fees and starting cash cannot be negative")
        self.drawn = self.paid + self.advance
        self.after = self.cash - self.total
        self.left = self.after - self.pending - self.fees
        self.net_left = self.after - self.net - self.fees
        self.gap = self.after - (self.cap - self.drawn)
        for name, value in [("budget_total", self.cap), ("ordered_total", self.orders),
                            ("paid_total", self.paid), ("drawn_total", self.drawn)]:
            if cents(p[name]) != value:
                self.issues.append(f"{name} does not tie to the independent control")
        if self.net < 0 or min(self.left, self.after, self.cap-self.drawn, self.cap-self.orders, self.cap-self.paid-self.pending) < 0:
            self.issues.append("Check commitments, cash and budget limits before approval")
        if self.gap:
            self.issues.append(f"Reconcile cash less undrawn budget {money(self.gap)} to account activity")

    def collect(self):
        base = (self.root / "files").resolve()
        if not base.is_relative_to(self.root):
            raise DrawError("Evidence folder must be within project")
        hashes = set()
        for role, groups, paths in [("invoice", self.invoices, self.invoice_files),
                                     ("payment", self.checks, self.payment_files)]:
            folder = base / (role + "s")
            candidates = defaultdict(list)
            for f in folder.rglob("*") if folder.is_dir() else []:
                if f.is_file() and not f.name.startswith(".") and f.resolve().is_relative_to(base):
                    candidates[key(f.stem)].append(f.resolve())
            for group in groups:
                if role == "invoice":
                    vendor, ident = self.displays[group]
                    label, amount = f"{vendor} {ident}", self.faces.get(group)
                    match = key(vendor) + key(ident)
                else:
                    ident = label = group
                    vendor = self.names[group][0]
                    amount = self.checks[group]
                    match = key(ident)
                title = f"{role.title()} {label}"
                matches = candidates[match]
                if group in paths:
                    f = (base / paths[group]).resolve()
                    matches = [f] if f.is_relative_to(base) and f.is_file() else []
                if self.discovery:
                    matches = self.discovery.find(title, role, vendor, ident, amount, matches, group in paths)
                status, digest = "Missing or ambiguous", ""
                if self.discovery and not matches:
                    status = self.discovery.reason(title)
                if len(matches) == 1:
                    f = matches[0]
                    digest = sha(f)
                    if digest in hashes:
                        status = "Same file assigned twice"
                    elif unreadable(f):
                        status = "Unreadable"
                    else:
                        hashes.add(digest)
                        text = words_in(f)
                        if text.strip() and not self.discovery:
                            from scan_ocr import scan
                            from pypdf import PdfReader
                            from evidence import READ_PAGES
                            reader = PdfReader(str(f))
                            if len(reader.pages) > READ_PAGES or scan(f, reader, [0], detect_only=True)[1]:
                                text = ""
                        if not text.strip():
                            status = "Scan needs visual verification"
                        elif not matched(text, role, vendor, ident, amount):
                            status = "Confirm vendor, identifier and amount"
                        else:
                            status = "Matched"
                            self.attachments.append((title, f))
                if status != "Matched":
                    self.issues.append(f"{title}: {status}")
                self.index.append((title, status, digest))

    def build(self):
        from rehab_output import write
        target = Path(tempfile.mkdtemp(prefix=f".incomplete-review-{self.n:02d}-", dir=self.root))
        if hasattr(self, "review_log"):
            from review_scans import verify
            verify(self)
        write(self, target)
        if hasattr(self, "review_log"):
            verify(self)
            (target/"Scan decisions.jsonl").write_bytes(self.review_log.read_bytes())
        if self.discovery and self.discovery.scans:
            from shutil import copyfile
            copyfile(self.discovery.folder/"OCR review.txt", target/"OCR review.txt")
        completed = target.with_name(target.name.removeprefix(".incomplete-"))
        target.rename(completed)
        return completed
