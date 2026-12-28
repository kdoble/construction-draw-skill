"""Private discovery inventory and conservative reimbursement matching."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import tempfile

from engine import DrawError
from evidence import has_number, sha, unreadable, words_in
from sources import READERS, LIMIT
from pypdf import PdfReader
from evidence import READ_PAGES
from scan_ocr import scan


def wrong_draw(text, draw):
    labels = re.findall(r"(?<![a-z0-9])draw(?:[\s_-]*(?:request|number|no\.?))?[\s_:#-]*(\d+)(?![a-z0-9])", text, re.I)
    return any(int(n) != draw for n in labels)


def inventory(root, config):
    if any((p/".git").exists() for p in (root, *root.parents)):
        raise DrawError("Use a private project outside version control")
    specs = json.loads(Path(config).read_text(encoding="utf-8"))
    if not isinstance(specs, list) or not 1 <= len(specs) <= 20:
        raise DrawError("Specify 1 to 20 discovery sources")
    folder = Path(tempfile.mkdtemp(prefix="discovery-", dir=root))
    catalog, documents, issues = [], {}, []
    size = 0
    scans, budget = {}, [120]
    for i, spec in enumerate(specs, 1):
        if not isinstance(spec, dict) or len(spec) != 1:
            raise DrawError("Use one provider per entry")
        provider, scope = next(iter(spec.items()))
        if provider not in READERS or not isinstance(scope, str) or not scope.strip():
            raise DrawError("Invalid source or empty scope")
        source = f"{provider} {i}"
        try:
            if provider == "local" and root.is_relative_to(Path(scope).resolve()):
                raise ValueError("Output inside input")
            for name, ref, data in READERS[provider](scope):
                if provider == "listing":
                    if len(catalog) >= 500:
                        raise ValueError("Limit")
                    catalog.append(dict(source=source, name=name, reference=ref, status="Original needed"))
                    continue
                if not data:
                    issues.append(f"{source} incomplete. Malformed email or empty document.")
                    continue
                size += len(data)
                if len(catalog) >= 500 or size > 500 * 1024**2 or len(data) > LIMIT:
                    raise ValueError("Limit")
                digest = hashlib.sha256(data).hexdigest()
                row = dict(source=source, name=name, reference=ref, sha256=digest)
                catalog.append(row)
                if digest not in documents:
                    path = folder/(digest+".pdf")
                    if not data.startswith(b"%PDF-") or path.exists():
                        issues.append(f"{source} incomplete. Invalid PDF.")
                        continue
                    with path.open("xb") as f:
                        f.write(data)
                    try:
                        if unreadable(path) or len(PdfReader(str(path)).pages) > READ_PAGES:
                            raise ValueError("Unreadable PDF")
                        native = words_in(path)
                        ocr, pages, failures = scan(path, PdfReader(str(path)), budget)
                        if pages:
                            scans[digest] = (ocr, pages, failures)
                        documents[digest] = (path, native, [])
                    except Exception:
                        issues.append(f"{source} incomplete. Check PDF {digest[:12]} manually.")
                        continue
                documents[digest][2].append(name)
                if digest in scans:
                    _, pages, failures = scans[digest]
                    row.update(status="Scan needs visual verification", ocr_pages=pages, warnings=failures)
        except Exception as exc:
            issues.append(f"{source} incomplete ({type(exc).__name__}). Check scope, access, file and limits.")
    return folder, catalog, documents, issues, scans, budget


class Discovery:
    def __init__(self, root, config, draw):
        self.folder, self.catalog, self.docs, self.errors, self.scans, self.budget = inventory(root, config)
        self.draw = draw
        self.decisions = {}
        self.selected = defaultdict(list)

    def find(self, title, role, vendor, ident, amount, existing, pinned):
        from rehab import matched
        hits, review, signals = {}, [], []
        for path in existing:
            digest = sha(path)
            if digest not in self.docs and path.suffix.lower() == ".pdf" and not unreadable(path):
                reader = PdfReader(str(path))
                if len(reader.pages) <= READ_PAGES:
                    result = scan(path, reader, self.budget)
                    if result[1]:
                        self.scans[digest] = result
                        self.docs[digest] = (path, words_in(path), [str(path.relative_to(self.folder.parent))])
        for digest, (path, text, names) in self.docs.items():
            hints = " ".join(names)
            conflict = wrong_draw(hints+" "+text, self.draw)
            if digest in self.scans:
                ocr, pages, warnings = self.scans[digest]
                id_seen = has_number(ocr, ident)
                vendor_seen = has_number(ocr, vendor)
                amounts = re.findall(r"(?<![\d.,])[\d,]+\.\d{2}(?!\d)", ocr)
                amount_seen = bool(amount and any(
                    v.replace(",", "") == f"{amount//100}.{amount%100:02d}" for v in amounts))
                named = has_number(hints, ident)
                # Repeated address numbers and cross-referenced checks are not document IDs.
                label = r"(?:check|chk|payment|ach|wire)" if role == "payment" else r"(?:invoice|inv|order|receipt)"
                labelled = re.search(r"\b"+label+r"\b[\s#:.]*(?:(?:no|number|id)[\s#:.]*)?"
                                     + re.escape(str(ident))+r"(?![\w-])", ocr, re.I)
                payment_name = re.search(r"(?i)(?<![a-z])(?:check|chk|payment)[\s_#-]*\d", hints)
                invoice_name = re.search(r"(?i)(?<![a-z])(?:inv|invoice|order|receipt)[\s_#-]*\d", hints)
                other_role = payment_name if role == "invoice" else invoice_name
                # Exported card references may include a prefix absent on the receipt.
                card = re.fullmatch(r"card[-_ ](\d{5,})", str(ident), re.I)
                receipt = bool(role == "invoice" and card and amount_seen and
                               re.search(r"\b(?:transaction|receipt)\s*(?:id|number|no\.?)?"
                                         r"[\s:#]*\d*"+card[1]+r"(?![\w.,])", ocr, re.I))
                if (path in existing or (not other_role and
                        (named or receipt or (labelled and (vendor_seen or amount_seen))))):
                    review.append(digest)
                    signals.append(dict(sha256=digest, pages=pages, warnings=warnings,
                                        filename_id=named, identifier=id_seen, receipt_suffix=receipt, vendor=vendor_seen,
                                        amount=amount_seen, conflict=conflict or wrong_draw(ocr, self.draw)))
                continue
            if text.strip() and matched(text, role, vendor, ident, amount):
                if conflict:
                    review.append(digest)
                else:
                    hits[digest] = path
            elif has_number(hints, ident):
                review.append(digest)
        for path in existing:
            digest = sha(path)
            if digest in self.scans:
                continue
            hits[digest] = path
            if (unreadable(path) or path.suffix.lower() != ".pdf"
                    or len(PdfReader(str(path)).pages) > READ_PAGES
                    or wrong_draw(str(path.relative_to(self.folder.parent))+" "+words_in(path), self.draw)):
                review.append(digest)
        self.decisions[title] = {"candidates": sorted(hits), "review_only": review, "ocr": signals,
                                 "vendor": vendor, "reference": ident, "cents": amount,
                                 "pinned": [sha(p) for p in existing] if pinned else None}
        self.decisions[title]["leads"] = [
            {"reference": row["reference"], "name": row["name"],
             "wrong_draw": wrong_draw(row["name"], self.draw)}
            for row in self.catalog if "sha256" not in row and has_number(row["name"], ident)]
        if pinned and any(sha(path) in self.scans for path in existing):
            return []
        if (pinned and not existing) or any(d in review for d in hits):
            return []
        if len(hits) == 1:
            self.selected[next(iter(hits))].append(title)
        return list(hits.values())

    def reason(self, title):
        entry = self.decisions[title]
        if any(s["conflict"] for s in entry["ocr"]):
            return "Check draw number"
        if entry["ocr"]:
            return "Scan needs visual verification"
        for digest in entry["review_only"]:
            if digest in self.docs:
                _, text, names = self.docs[digest]
                if wrong_draw(" ".join(names)+" "+text, self.draw):
                    return "Check draw number"
                if not text.strip():
                    return "Scan needs visual verification"
        if entry["review_only"]:
            return "Confirm vendor, identifier and amount"
        if any(x["wrong_draw"] for x in entry["leads"]):
            return "Listing conflicts with draw number"
        if entry["leads"]:
            return "Listed only. Obtain original"
        return "Missing or ambiguous"

    def save(self, job):
        for titles in self.selected.values():
            if len(titles) > 1:
                job.issues.append("Evidence matches multiple requests. Verify assignments.")
        job.issues.extend(self.errors)
        for title, status, _ in job.index:
            self.decisions[title]["status"] = status
        lines = ["OCR review only. Check originals before approval.",
                 "Signals show observed text, never confirmation of payment or signature.", ""]
        for title, entry in self.decisions.items():
            for signal in entry["ocr"]:
                seen = ", ".join(k for k in ("identifier", "receipt_suffix", "vendor", "amount") if signal[k]) or "none"
                note = " | DRAW CONFLICT" if signal["conflict"] else ""
                lines.append(f"{title} | {signal['sha256'][:12]} | {seen}{note}")
                lines.extend(signal["warnings"])
        (self.folder/"OCR review.txt").write_text("\n".join(lines), encoding="utf-8")
        report = dict(sources=self.catalog, errors=self.errors, decisions=self.decisions)
        (self.folder/"inventory.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
