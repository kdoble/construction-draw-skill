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
                        documents[digest] = (path, words_in(path), [])
                    except Exception:
                        issues.append(f"{source} incomplete. Check PDF {digest[:12]} manually.")
                        continue
                documents[digest][2].append(name)
                if not documents[digest][1].strip():
                    row["status"] = "Scan needs visual verification"
        except Exception as exc:
            issues.append(f"{source} incomplete ({type(exc).__name__}). Check scope, access, file and limits.")
    return folder, catalog, documents, issues


class Discovery:
    def __init__(self, root, config, draw):
        self.folder, self.catalog, self.docs, self.errors = inventory(root, config)
        self.draw = draw
        self.decisions = {}
        self.selected = defaultdict(list)

    def find(self, title, role, vendor, ident, amount, existing, pinned):
        from rehab import matched
        hits, review = {}, []
        for digest, (path, text, names) in self.docs.items():
            hints = " ".join(names)
            conflict = wrong_draw(hints+" "+text, self.draw)
            if text.strip() and matched(text, role, vendor, ident, amount):
                if conflict:
                    review.append(digest)
                else:
                    hits[digest] = path
            elif has_number(hints, ident):
                review.append(digest)
        for path in existing:
            digest = sha(path)
            hits[digest] = path
            if (unreadable(path) or path.suffix.lower() != ".pdf"
                    or len(PdfReader(str(path)).pages) > READ_PAGES
                    or wrong_draw(str(path.relative_to(self.folder.parent))+" "+words_in(path), self.draw)):
                review.append(digest)
        self.decisions[title] = {"candidates": sorted(hits), "review_only": review}
        self.decisions[title]["leads"] = [
            {"reference": row["reference"], "name": row["name"],
             "wrong_draw": wrong_draw(row["name"], self.draw)}
            for row in self.catalog if "sha256" not in row and has_number(row["name"], ident)]
        if (pinned and not existing) or any(d in review for d in hits):
            return []
        if len(hits) == 1:
            self.selected[next(iter(hits))].append(title)
        return list(hits.values())

    def reason(self, title):
        entry = self.decisions[title]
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
        report = dict(sources=self.catalog, errors=self.errors, decisions=self.decisions)
        (self.folder/"inventory.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
