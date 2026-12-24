"""Fill the official government forms from the draw. The blank comes from the agency, never from this repo."""
from __future__ import annotations

import hashlib
from pathlib import Path

import forms
from reportlab.pdfbase.pdfmetrics import stringWidth

from engine import DrawError, money
from template import fill


def needed(project: dict, typed=()) -> list[str]:
    """Forms and rule pages this project depends on, apart from lien waivers."""
    out = list(project.get("official_forms", [])) + list(typed)
    if project.get("type") == "reserve":
        out += {"fannie": ["FANNIE-408.04"], "freddie": ["FREDDIE-39"], "hud": ["HUD-4350.1-4", "HUD-9250"]}.get(project.get("program"), [])
    return list(dict.fromkeys(out))


def fits(text: str, width: int, rows: int = 1) -> bool:
    """HUD-9250 prints these boxes in 12 point Helvetica and cuts off the rest."""
    count, line = 1, ""
    for w in str(text).split():
        trial = f"{line} {w}".strip()
        if stringWidth(trial, "Helvetica", 12) > width:
            count, trial = count + 1, w
            if stringWidth(w, "Helvetica", 12) > width:
                return False
        line = trial
    return count <= rows


def cut(text: str, width: int, tail: str) -> str:
    """Short text for a small box. The whole text is on the attached schedule."""
    if fits(text, width):
        return text
    words = text.split()
    while words and not fits(" ".join(words) + tail, width):
        words.pop()
    return " ".join(words) + tail if words else tail.strip(" ,")


def hud_9250(project: dict, d) -> dict:
    """Owner's part only. Signatures, dates and the lender and HUD blocks stay blank."""
    lines = [(cut(f"{x['description']}, {x.get('location') or ''}".rstrip(", "), 445, f", see line {n}"), x["cents"]) for n, x in enumerate(d.lines, 1)]
    if len(lines) > 7:
        lines = lines[:6] + [("Other items, see the attached schedule", sum(c for _, c in lines[6:]))]
    parts = [x.strip() for x in str(project.get("address") or "").split(",")]
    advance, paid = any(x.get("advance") for x in d.lines), any(not x.get("advance") for x in d.lines)
    good = [x["description"] for x in d.lines if x.get("energy_efficient") is True]
    bad = [f"{x['description']} ({x.get('energy_reason') or 'REASON NEEDED'})" for x in d.lines if x.get("energy_efficient") is False]
    energy = ([f"Energy efficient: {'; '.join(good)}."] if good else []) + ([f"Not energy efficient: {'; '.join(bad)}."] if bad else [])
    remarks = " ".join([project.get("narrative") or "See the attached schedule, invoices and proof of payment.", *energy])
    if not fits(remarks, 525, 7):
        remarks = "See the attached schedule, invoices and proof of payment. The schedule holds the narrative and says for each item if it is energy efficient, with the reason if it is not."
    f = {"PROJECT #": project.get("fha_number") or project.get("loan_number"), "PROJECT NAME": project.get("name"), "ADDRESS": parts[0], "CITY, STATE, ZIP": ", ".join(parts[1:]),
         "Reserve for Replacements": "/On", "Textfield-1": remarks,
         "Textfield-2": money(d.available), "Textfield-3": d.balance_date or d.date, "DOLLAR AMOUNT": money(d.total)}
    if paid:
        f["A reimbursement request for goods materials equipm"] = "/On"
    if advance:
        f["An advance of RfR or RR funds for goods materials"] = "/On"
    for i, (text, c) in enumerate(lines):
        tail = "" if i == 0 else f"-{i - 1}"
        f[f"Purpose{tail}"], f[f"Amount{tail}"] = text, money(c)
    for k in ("PROJECT #", "PROJECT NAME", "ADDRESS", "CITY, STATE, ZIP"):
        if not fits(f[k] or "", 262):
            raise DrawError(f"{f[k]!r} is too long for the {k} box on HUD-9250. Use a shorter form of it in project.json")
    return {k: str(v or "") for k, v in f.items()}


# Boxes of a signer whose names do not say so. Read from the forms themselves.
BY_HAND = {
    "HUD-92448": {"x", "Text13", "Director Housing Development", "Date"},
    "HUD-2328": {"By", "By0", "Date0", "Date1", "Date2", "Date3", "Date4", "FHA Processing Analyst", "FHA Chief Cost Branch or Cost Analyst", "FHA Chief Underwriter"},
    "HUD-92403": {"162", "163", "204", "205"},
    "HUD-9746-A": {"any work that is not yet completed in a", "the completed work"},
}


def write(form_id: str, fields: dict, out: Path) -> Path:
    blank, seen = forms.blank(form_id), forms.read_status().get(form_id, {})
    if not blank.exists() or hashlib.sha256(blank.read_bytes()).hexdigest() != seen.get("source_sha"):
        raise DrawError(f"The official blank of {form_id} is not on this computer. Run: forms.py check {form_id}")
    hand = sorted(k for k, v in fields.items() if str(v or "").strip() and any(k == h or k.startswith(h + " ") and len(h) > 25 for h in BY_HAND.get(form_id, ())))
    if hand:
        raise DrawError(f"{', '.join(hand)}: a person must sign. This tool does not fill signature fields.")
    fill(blank, {"fields": fields}, out)
    return out
