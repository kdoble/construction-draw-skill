"""First pass over a raw folder, before project.json exists. Never marks a filename as verified."""
from pathlib import Path
import re
import sys

COMMON = {
    "Loan terms and submission checklist": r"loan|agreement|terms|instructions|checklist",
    "Blank lender forms": r"hud-|fha-|form|request|template|schedule",
    "Prior request and actual funding, unless first": r"prior|previous|closed|funded",
    "Itemized bills": r"^(?!(?:hud|fha|paid|payment|photo|proof|receipt|wire|check)[-_. ])(?:.*(?:invoice|bill)|[a-z]{2,4}[-_]\d+)",
    "Payment evidence and references when required": r"paid|wire|check|payment|register|receipt",
    "Completion evidence and location": r"photo|inspection|completion|\.jpe?g$|\.png$",
    "Waivers and releases if required": r"waiver|release",
    "Approvals for changes or exceptions": r"approval|change|exception"
}
EXTRA = {
    "reserve": {"Replacement schedule and eligibility": r"schedule|eligible|agreement|terms",
                "Reserve balance, deposits and interest": r"statement|balance|account",
                "Bids for advances if applicable": r"bid|proposal|quote"},
    "construction": {"Budget and equity records": r"budget|equity|schedule",
                     "Contract, pay app, SOV and retainage": r"contract|pay.?app|sov|g70[23]|retainage",
                     "Insurance, W-9 and title if required": r"insurance|coi|w.?9|title"},
    "contractor": {"Owner contract, pay app, SOV and retainage": r"contract|pay.?app|sov|g70[23]|retainage"}
}


def inventory(folder, mode):
    if not folder.is_dir() or mode not in EXTRA:
        raise ValueError("Expected a document folder and reserve, construction or contractor")
    paths = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                   if p.is_file() and not p.is_symlink() and
                   not any(s.startswith((".", "out_", "delivery_")) or s == "out" for s in p.relative_to(folder).parts))
    rows = ["PRIVATE | Initial " + mode + " intake", "Candidate names only. Read each paper and confirm the lender requirements."]
    seen = set()
    for item, pattern in {**COMMON, **EXTRA[mode]}.items():
        if mode == "contractor" and item.startswith(("Loan", "Blank lender")):
            continue
        matches = [p for p in paths if re.search(pattern, Path(p).name, re.I)]
        seen.update(matches)
        rows.append(("VERIFY" if matches else "LOCATE OR CONFIRM NOT REQUIRED") + " | " + item + " | " + ", ".join(matches))
    rows.extend("UNCLASSIFIED | " + p for p in paths if p not in seen)
    return "\n".join(rows)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: inventory.py reserve|construction|contractor FOLDER")
    try:
        print(inventory(Path(sys.argv[2]), sys.argv[1]))
    except (OSError, ValueError) as e:
        sys.exit(str(e))
