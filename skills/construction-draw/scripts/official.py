"""Fill the official government forms from the draw. The blank comes from the agency, never from this repo."""
from __future__ import annotations

import hashlib
from pathlib import Path

import forms
from engine import DrawError, money
from template import fill


def needed(project: dict) -> list[str]:
    """Forms and rule pages this project depends on, apart from lien waivers."""
    out = list(project.get("official_forms", []))
    if project.get("type") == "reserve":
        out += {"fannie": ["FANNIE-408.04"], "freddie": ["FREDDIE-39"], "hud": ["HUD-4350.1-4", "HUD-9250"]}.get(project.get("program"), [])
    return list(dict.fromkeys(out))


def hud_9250(project: dict, d) -> dict:
    """Owner's part only. Signatures, dates and the lender and HUD blocks stay blank."""
    lines = [(f"{x['description']}, {x.get('location') or ''}".rstrip(", "), x["cents"]) for x in d.lines]
    if len(lines) > 7:
        lines = lines[:6] + [("Other items, see the attached schedule", sum(c for _, c in lines[6:]))]
    parts = [x.strip() for x in str(project.get("address") or "").split(",")]
    advance, paid = any(x.get("advance") for x in d.lines), any(not x.get("advance") for x in d.lines)
    energy = [f"{x['description']}: {'energy efficient' if x['energy_efficient'] else 'not energy efficient, ' + str(x.get('energy_reason') or 'REASON NEEDED')}." for x in d.lines if "energy_efficient" in x]
    f = {"PROJECT #": project.get("fha_number") or project.get("loan_number"), "PROJECT NAME": project.get("name"), "ADDRESS": parts[0], "CITY, STATE, ZIP": ", ".join(parts[1:]),
         "Reserve for Replacements": "/On", "Textfield-1": " ".join([project.get("narrative") or "See the attached schedule, invoices and proof of payment.", *energy]),
         "Textfield-2": money(d.available), "Textfield-3": d.date, "DOLLAR AMOUNT": money(d.total)}
    if paid:
        f["A reimbursement request for goods materials equipm"] = "/On"
    if advance:
        f["An advance of RfR or RR funds for goods materials"] = "/On"
    for i, (text, c) in enumerate(lines):
        tail = "" if i == 0 else f"-{i - 1}"
        f[f"Purpose{tail}"], f[f"Amount{tail}"] = text, money(c)
    return {k: str(v or "") for k, v in f.items()}


def write(form_id: str, fields: dict, out: Path) -> Path:
    blank, seen = forms.blank(form_id), forms.read_status().get(form_id, {})
    if not blank.exists() or hashlib.sha256(blank.read_bytes()).hexdigest() != seen.get("source_sha"):
        raise DrawError(f"The official blank of {form_id} is not on this computer. Run: forms.py check {form_id}")
    fill(blank, {"fields": fields}, out)
    return out
