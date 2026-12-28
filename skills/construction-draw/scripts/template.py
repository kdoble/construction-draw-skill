"""Fill the lender's own Excel or PDF form.

  python3 template.py suggest FORM MAP      draft a map for review from common labels
  python3 template.py inspect FORM [MAP]      list every label, formula, empty cell or field. With MAP, write a map to start from
  python3 template.py fill FORM MAP OUT       fill it once, then read it back

For a draw, do not run fill. Put the form and its map in project.json under lender_forms. Then every build fills it
with the figures of that draw. See references/lender-forms.md.

MAP is JSON: {"form_sha256": "...", "cells": {"Sheet1!C5": "{borrower}"}, "fields": {"BorrowerName": "{borrower}"}}.
"""
from __future__ import annotations

import ready  # first: it stops with plain words when a part is missing

import difflib
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.utils import range_boundaries
from openpyxl.utils.exceptions import InvalidFileException
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from reportlab.pdfbase.pdfmetrics import stringWidth

from engine import DrawError, cents

SIGN = re.compile(r"(?i)signature|\bsigned\b|\bsign(ed)?[ _-]?(by|here|below|date|name)|\bsigner|signator|notar(?!\w*\s+(fee|cost|charge))|\bwitness(?! test)|sworn(?! statement (?:fee|cost))|\binitials\b|\binitial here"
                  r"|\bapproved by\b|(certified|executed|submitted|requested|received|completed|reviewed|accepted|acknowledged|prepared|attested|inspected|verified|recommended|endorsed|approved|authori[sz]ed)[ _-]?by(?![a-z])|\bapproval\b(?!\s*(no|num|#|ref|date))|\bauthori[sz]ed (by|agent|officer|representative)|\bprint(ed)? name"
                  r"|\battest\b|\baffiant\b|\backnowledged\s*:|\bagreed (?:and|&) accepted|\bhereby certif|^\s*(?:(?:borrower|owner|contractor|architect|lender|engineer|inspector)(?:'?s)? )?certification\s*:?[\s_]*$|^\s*x\s*_{2,}"
                  r"|^\s*(sign|initial|by|its)\s*:?[\s_]*$|(?-i:[a-z]Sign(?![a-z]))")
PERSON = re.compile(r"(?i)^\s*(name|title|name (and|&|/) title|dated?|owner|borrower|contractor|lender|architect|inspector)\s*:?[\s_]*$")  # part of a signature block when one is near


# PDF boxes have names such as "Architect sig", "SigDate" or "Sign[0].Printed[0]".
SIG_BOX = re.compile(r"(?i)(?<![a-z])(?:sig|sign|signer)(?![a-z])|(?-i:(?<![A-Za-z])[Ss]ig(?=[A-Z]))|signature|\bI(?:/we)? (?:hereby )?certify that|attest|^by\d* ")
PROMISE = re.compile(r"(?i)\bcertif(?:y|ies)\b|\bcertification (?:of|that|by)\b|\b(?:owner|borrower|contractor|architect)(?:'s)? certification\b|\battest|\b(?:swear|sworn|affirm)\b|\bI(?:/we)? (?:agree|acknowledge)\b|\bunder penalt")  # a box that a person must tick
PERSON_BOX = re.compile(r"(?i)(?<![a-z])(?:date|dated|name|title|printed|by|its)(?![a-z])")
THING = re.compile(r"(?i)project|property|loan|bank|depository|vendor|company|address")


def boxes_to_sign(form: Path, fields: dict) -> set:
    """The boxes that a person fills by hand: a signature, or a name, title or date close to one on the page."""
    says = lambda k: f"{k} {fields[k].get('/TU') or ''}"
    hand = {k for k, v in fields.items() if v.get("/FT") == "/Sig" or (v.get("/FT") == "/Tx" and (SIGN.search(says(k)) or SIG_BOX.search(says(k)))) or (v.get("/FT") == "/Btn" and PROMISE.search(says(k)))}
    for page in PdfReader(str(form)).pages:
        spots, words, ticks, said = {}, [], {}, []
        for a in page.get("/Annots") or []:
            a = a.get_object()
            up, names = a, []
            while up is not None:
                if up.get("/T"):
                    names.insert(0, str(up["/T"]))
                up = up["/Parent"].get_object() if up.get("/Parent") else None
            if a.get("/Rect") and fields.get(".".join(names), {}).get("/FT") in ("/Tx", "/Sig"):
                spots[".".join(names)] = [float(v) for v in a["/Rect"]]
            elif a.get("/Rect") and fields.get(".".join(names), {}).get("/FT") == "/Btn":
                ticks[".".join(names)] = [float(v) for v in a["/Rect"]]

        def text(t, cm, tm, font, size):
            if t.strip():
                said.append((tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[4] * cm[1] + tm[5] * cm[3] + cm[5], t.strip()))
            if t.strip() and len(t.strip()) < 60:
                words.append((tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[4] * cm[1] + tm[5] * cm[3] + cm[5], t.strip()))
        page.extract_text(visitor_text=text)
        for k, (x0, y0, x1, y1) in ticks.items():  # a box beside "I certify" is a promise, whatever its name is
            line = [(x, t) for x, y, t in said if y0 - 6 <= y <= y1 + 4]
            right = min(((x, t) for x, t in line if x >= x0), default=(0, ""))[1]
            left = max(((x, t) for x, t in line if x < x0), default=(0, ""))[1]
            if PROMISE.search(right or left):
                hand.add(k)
        person = {k for k in spots if PERSON_BOX.search(k) and not THING.search(k)}
        for k, (x0, y0, x1, y1) in spots.items():
            left = max(((x, t) for x, y, t in words if x < x0 and y0 - 6 <= y <= y1), default=(0, ""))[1]
            above = min(((y, t) for x, y, t in words if y1 - 2 <= y <= y1 + 12 and x0 - 8 <= x < x1), default=(0, ""))[1]
            near = [left] if left else [above]
            if any(SIGN.search(t) or re.search(r"(?i)^(?:by|x)\s*[:_]*$", t) for t in near):
                hand.add(k)
            elif any(re.search(r"(?i)^(?:print(?:ed)? )?(?:name|title|date)(?: \([mdy/]+\))?\s*[:_]*$", t) for t in near):
                person.add(k)
        # A signature block: each name, title and date box that is close to a box already in the block.
        middle, more = lambda k: (spots[k][1] + spots[k][3]) / 2, True
        block = {k for k in hand if k in spots}
        while more:
            more = {k for k in person - block if any(abs(middle(k) - middle(b)) <= 40 for b in block)}
            block |= more
        hand |= block
    return hand


def beside(ws, cell) -> list[str]:
    """The words in the cell, and the nearest words to the left and above: the labels of this cell."""
    left = next((ws.cell(cell.row, c).value for c in range(cell.column - 1, 0, -1) if ws.cell(cell.row, c).value is not None), "")
    above = ws.cell(cell.row - 1, cell.column).value if cell.row > 1 else ""
    below = ws.cell(cell.row + 1, cell.column).value or ""
    return [str(x) for x in (cell.value or "", left, above or "", below if SIGN.search(str(below)) else "") if x != ""]


def place_to_sign(ws, cell) -> str:
    """The label, if a person must fill this cell by hand. Otherwise empty."""
    labels = beside(ws, cell)
    hit = next((x for x in labels if SIGN.search(x)), "")
    person = next((x for x in labels if PERSON.search(x)), "")
    if not hit and person:
        block = (c.value for row in ws.iter_rows(min_row=max(1, cell.row - 6), max_row=cell.row + 2) for c in row)
        near = next((str(v) for v in block if isinstance(v, str) and SIGN.search(v)), "")
        hit = f"{person}, near {near}" if near else ""
    return hit


NAME = re.compile(r"\{([^{}]+)\}")
MONEY = re.compile(r"^\s*(?:\(\s*)?-?\$?\s*(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}\s*\)?\s*$")


def open_book(form: Path):
    try:
        return load_workbook(form, keep_vba=form.suffix.lower() == ".xlsm")
    except (zipfile.BadZipFile, InvalidFileException, KeyError):
        raise DrawError(f"{form.name} cannot be opened. It is damaged, or it has a password. Ask the lender for a copy with no password.") from None


def open_pdf(form: Path) -> dict:
    """The fields of the form."""
    try:
        r = PdfReader(str(form))
        if r.is_encrypted and not r.decrypt(""):
            raise DrawError(f"{form.name} has a password. Ask the lender for a copy with no password.")
        fields = r.get_fields() or {}
    except PyPdfError:
        raise DrawError(f"{form.name} cannot be opened. It is damaged, or it has a password. Ask the lender for a new copy.") from None
    if not fields:
        raise DrawError(f"{form.name} has no boxes that a program can fill. Ask the lender for the Excel or fillable version. If there is none, print it and copy the figures by hand from page 1 of the package.")
    return fields


def kind(form: Path) -> str:
    k = form.suffix.lower()
    if not form.is_file():
        raise DrawError(f"{form} is not there")
    if k in (".xlsx", ".xlsm"):
        return "cells"
    if k == ".pdf":
        return "fields"
    raise DrawError(f"{form.name}: {k} is not supported." + (" Open it in Excel, choose Save As, and pick .xlsx." if k == ".xls" else " Use .xlsx, .xlsm or a fillable .pdf."))


def fingerprint(form: Path) -> str:
    return hashlib.sha256(form.read_bytes()).hexdigest()


def label(ws, c) -> str:
    """The words that say what an empty cell is for: to the left, or the heading above."""
    left = next((ws.cell(c.row, k).value for k in range(c.column - 1, 0, -1) if ws.cell(c.row, k).value is not None), None)
    above = next((ws.cell(k, c.column).value for k in range(c.row - 1, 0, -1) if isinstance(ws.cell(k, c.column).value, str) and not ws.cell(k, c.column).value.startswith("=")), None)
    return " / ".join(str(x) for x in (left, above) if x is not None)


def states(field) -> list[str]:
    return [str(x) for x in field.get("/_States_") or []]


def inspect(form: Path) -> list[str]:
    if kind(form) == "cells":
        out = []
        for ws in open_book(form):
            for row in ws.iter_rows(max_col=(ws.max_column or 1) + 1):
                for c in row:
                    if isinstance(c, MergedCell):
                        continue
                    at = f"{ws.title}!{c.coordinate}"
                    if c.value is not None:
                        out.append(f"{at}\t{'FORMULA' if c.data_type == 'f' else 'text'}\t{c.value}")
                    elif label(ws, c):
                        out.append(f"{at}\t{'SIGN BY HAND' if place_to_sign(ws, c) else 'EMPTY'}\tbeside: {label(ws, c)}")
        return out
    out = []
    known = open_pdf(form)
    hand = boxes_to_sign(form, known)
    for k, v in known.items():
        what = "SIGN BY HAND" if k in hand else {"/Tx": "text", "/Btn": "check box, write true or false", "/Ch": "list", "/Sig": "SIGN BY HAND"}.get(v.get("/FT"), "group")
        out.append(f"{k}\t{what}\t{v.get('/TU') or ''}\t{v.get('/V') or ''}\t{' '.join(states(v))}")
    return out


def starter(form: Path) -> dict:
    return {"form_sha256": fingerprint(form), "note": "Put a name from draw.py values in curly brackets, for example {borrower}.", kind(form): {}}


def resolve(mapping: dict, values: dict | None) -> tuple[dict, list[str]]:
    """Put the figures of the draw in the map. Returns the filled map, and the places where money was typed in by hand."""
    out, typed, used, priced, group, amounts = {}, [], set(), set(), "", []

    def one(where, v):
        if not isinstance(v, str) or not NAME.search(v):
            if (isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)) or (isinstance(v, str) and MONEY.match(v)):
                typed.append(where)
            return v
        if values is None:
            raise DrawError(f"{where}: {v} takes its value from a draw. Put the form in project.json under lender_forms, then build the draw")

        def get(name):
            row = re.fullmatch(r"(cost|line)\.(\d+)\.(\w+)", name)
            if row:
                used.add((group, row[1], int(row[2])))
                if row[3] in ("amount", "invoice_total"):
                    amounts.append(where)
                    priced.add((group, row[1], int(row[2])))
                if name not in values and values.get(f"{row[1]}.count") is not None and int(row[2]) > values[f"{row[1]}.count"]:
                    return ""  # the form has more rows than this draw
            if name not in values:
                near = difflib.get_close_matches(name, values, 3)
                raise DrawError(f"{where}: there is no value called {{{name}}}." + (f" Did you mean {', '.join('{' + n + '}' for n in near)}?" if near else "") + " Run draw.py values to see the names")
            return values[name]
        whole = NAME.fullmatch(v)
        if whole:
            return get(whole[1])
        return NAME.sub(lambda m: f"{x:,.2f}" if isinstance(x := get(m[1]), Decimal) else str(x), v)
    for group in ("cells", "fields"):
        if mapping.get(group):
            out[group] = {k: one(k, v) for k, v in mapping[group].items()}
    for group, what in ((g, w) for g in out for w in ("cost", "line")):
        rows = {n for g, w, n in used if (g, w) == (group, what)}
        have = (values or {}).get(f"{what}.count") or 0
        lost = sorted(set(range(1, have + 1)) - rows)
        if rows and lost:
            raise DrawError(f"This draw has {have} {what}s. The map has no row for number {', '.join(map(str, lost))}. If the form has free rows, add them to the map. If it is full, ask the lender for a second page, or write \"See attached schedule\" and use {{total}}")
        bare = sorted(n for n in rows if n <= have and (group, what, n) not in priced)
        if bare:
            raise DrawError(f"The map shows {what} {', '.join(map(str, bare))} with no amount, so the lender would see the name and not the money. Add {{{what}.{bare[0]}.amount}} beside it")
    if mapping.get("review_required") or mapping.get("unresolved"):
        raise DrawError("Confirm the suggested field map first. Resolve or document each unresolved field, clear unresolved and set review_required to false.")
    return {**{k: v for k, v in mapping.items() if k not in out}, **out, "row_amounts": amounts}, typed


def check_reserve_balances(form, mapping, values):
    """Only check unambiguous named balances. Arbitrary field names still need human review."""
    expected = {"closing": "closing", "closingbalance": "closing",
                "reserveafterfunding": "closing", "balanceafterfunding": "closing",
                "openingbalance": "opening", "availablebalance": "available"}
    fields = open_pdf(form)
    for name, field in fields.items():
        key = re.sub("[^a-z]", "", name.lower())
        if key not in expected or field.get("/FT") != "/Tx" or field.get("/Ff", 0) & 1:
            continue
        source = expected[key]
        value = mapping.get("fields", {}).get(name)
        if value != values[source]:
            raise DrawError(f"Reserve field {name} must match {{{source}}}. Check the field map and the balance.")


def summed(wb) -> dict:
    """For each sheet, the columns that a SUM adds, as (column, first row, last row, row of the total, single cells that the total also names)."""
    out = {ws.title: [] for ws in wb}
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "f" and "SUM(" in str(c.value).upper():
                    for a in re.findall(r"(?<![!A-Za-z0-9])\$?[A-Z]{1,3}\$?\d+:\$?[A-Z]{1,3}\$?\d+", str(c.value)):
                        c1, r1, c2, r2 = range_boundaries(a.replace("$", ""))
                        if c1 == c2 == c.column and r2 < c.row:
                            out[ws.title].append((c1, r1, r2, c.row, set(re.findall(r"(?<![:A-Z0-9])[A-Z]{1,3}\d+(?![:\d])", str(c.value).upper().replace("$", "")))))
    return out


def named_by(wb) -> dict:
    """For each sheet, the cells and ranges that any formula uses."""
    out = {ws.title: [] for ws in wb}
    for ws in wb:
        for c in (c for row in ws.iter_rows() for c in row if c.data_type == "f"):
            for a in re.findall(r"(?<![!A-Za-z0-9$])\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?", str(c.value).upper()):
                out[ws.title].append(range_boundaries(a.replace("$", "")))
    return out


def fill_book(form: Path, cells: dict, out: Path, replace=(), row_amounts=(), not_in_total=()) -> int:
    """row_amounts: the places that hold the amount of one cost, so the total must add them. not_in_total: places that a person says are not part of it."""
    wb = open_book(form)
    if not cells:
        raise DrawError("The map has no cells.")
    sums, used, want = summed(wb), named_by(wb), {}
    for ref, value in cells.items():
        sheet, _, addr = ref.rpartition("!")
        if sheet not in wb.sheetnames:
            raise DrawError(f"{ref}: there is no sheet called {sheet!r}. The sheets are {', '.join(wb.sheetnames)}")
        if not re.fullmatch(r"[A-Za-z]{1,3}[1-9]\d{0,6}", addr):
            raise DrawError(f"{ref}: {addr!r} is not a cell. Write it like C5")
        ws = wb[sheet]
        try:
            cell = ws[addr]
        except ValueError:
            raise DrawError(f"{ref}: there is no such cell") from None
        if isinstance(cell, MergedCell):
            raise DrawError(f"{ref}: this is inside a merged cell. Use its top left cell.")
        if cell.data_type == "f":
            raise DrawError(f"{ref}: this is the lender's formula. Do not write over it.")
        sign = place_to_sign(ws, cell) if value != "" else ""
        if sign:
            raise DrawError(f"{ref}: this looks like a place to sign ({sign}). A person must fill it by hand.")
        if cell.value is not None and ref not in replace:
            raise DrawError(f"{ref}: the form already has {str(cell.value)[:60]!r} there. Pick the empty cell beside it. To write over a sample value, list the cell in the map under replace")
        if isinstance(value, str) and (MONEY.match(value) or (re.fullmatch(r"\s*\$?[\d,]+\s*", value) and re.search(r"[#0]", cell.number_format or "") and cell.number_format != "General")):
            value = Decimal(cents(value, ref)) / 100  # text in a money cell is not added by the lender's formulas
        if isinstance(value, Decimal):
            value = float(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            mine = [s for s in sums[sheet] if s[0] == cell.column]
            cost = ref in row_amounts
            if ref in not_in_total or (not cost and any(a <= cell.column <= c and b <= cell.row <= d for a, b, c, d in used[sheet])):
                mine = []  # another formula of the form uses this place, or a person looked at it
            last, tell = max((s[3] for s in mine), default=0), " If this place is not a cost, list it in the map under not_in_total"
            joined = all(f"{sheet}!{cell.column_letter}{r}" in cells for r in range(last + 1, cell.row))  # rows that run on under the total
            if mine and last < cell.row <= last + 5 and (cost or joined):
                raise DrawError(f"{ref}: this is below the total in row {last}, so the lender's total would not count it. Use a row above the total." + ("" if cost else tell))
            near = lambda s: s[3] <= s[2] + 6 or all(f"{sheet}!{cell.column_letter}{r}" in cells for r in range(s[2] + 1, cell.row))  # right under the rows that it adds
            here = [s for s in mine if s[2] < cell.row < s[3] and addr.upper() not in s[4] and near(s)]
            if here and not any(s[1] <= cell.row <= s[2] for s in mine):
                raise DrawError(f"{ref}: the lender's total in row {here[0][3]} adds rows {here[0][1]} to {here[0][2]}, so it would not count this row. Use a row that it adds, or ask the lender for a form with more rows." + ("" if cost else tell))
        want[ref] = value
    for ref, value in want.items():
        sheet, _, addr = ref.rpartition("!")
        cell = wb[sheet][addr]
        cell.value = None if value == "" else value
        if isinstance(value, str) and value != "":
            cell.data_type = "s"
    wb.save(out)
    back = load_workbook(out)
    for ref, value in want.items():
        sheet, _, addr = ref.rpartition("!")
        got = back[sheet][addr].value
        if got != value and not (value == "" and got is None):
            raise DrawError(f"{ref}: wrote {value!r} but read back {got!r}")
    return len(want)


def check_room(w: PdfWriter, want: dict):
    """A PDF box cuts off text that does not fit, and says nothing."""
    for page in w.pages:
        for a in page.get("/Annots") or []:
            a = a.get_object()
            up, names = a, []
            while up is not None:  # the full name and the settings can sit on a parent
                if up.get("/T"):
                    names.insert(0, str(up["/T"]))
                up = up["/Parent"].get_object() if up.get("/Parent") else None
            name = ".".join(names)
            text = want.get(name)
            if not text:
                continue

            def look(k, box=a):
                while box is not None:
                    if box.get(k) is not None:
                        return box[k]
                    box = box["/Parent"].get_object() if box.get("/Parent") else None
            if look("/FT") != "/Tx":
                continue
            most = look("/MaxLen")
            if most and len(text) > int(most):
                raise DrawError(f"{name}: the box takes {most} characters. {text!r} has {len(text)} and would be cut off. Use a shorter form of it")
            x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
            size = re.search(r"([\d.]+)\s+Tf", str(look("/DA") or ""))
            size = float(size[1]) if size and float(size[1]) else 6.0  # 0 means that the box picks a size. 6 is the smallest that can be read
            rows = max(1, int(abs(y1 - y0) // (size * 1.15))) if int(look("/Ff") or 0) & 4096 else 1
            if stringWidth(text, "Helvetica", size) > (abs(x1 - x0) - 3) * rows:
                raise DrawError(f"{name}: {text[:60]!r} is too long for its box and would be cut off. Use a shorter form of it")


def fill_pdf(form: Path, fields: dict, out: Path) -> int:
    known = open_pdf(form)
    unknown = sorted(set(fields) - set(known))
    if unknown or not fields:
        raise DrawError(f"These fields are not in the form: {', '.join(unknown)}. Run template.py inspect to see the names" if unknown else "The map has no fields.")
    signed = sorted(boxes_to_sign(form, known) & {k for k, v in fields.items() if str(v or "").strip()})
    if signed:
        raise DrawError(f"{', '.join(signed)}: a person must sign. This tool does not fill signature fields.")
    want = {}
    for k, v in fields.items():
        if known[k].get("/FT") == "/Btn":
            on = [s for s in states(known[k]) if s != "/Off"]
            if isinstance(v, bool) or str(v).strip().lower() in ("true", "yes", "x", "on", "checked", "false", "no", "off", ""):
                yes = v is True or (not isinstance(v, bool) and str(v).strip().lower() in ("true", "yes", "x", "on", "checked"))
                if yes and len(on) != 1:
                    raise DrawError(f"{k}: this box has the choices {', '.join(on) or 'none'}. Write one of them")
                v = on[0] if yes else "/Off"
            elif states(known[k]) and str(v) not in states(known[k]):
                raise DrawError(f"{k}: write true or false, or one of {', '.join(states(known[k]))}")
        elif isinstance(v, (Decimal, float)):
            v = f"{v:,.2f}"
        want[k] = str(v)
    w = PdfWriter(clone_from=str(form))
    w._root_object["/AcroForm"].get_object().pop("/XFA", None)  # else Acrobat shows the old empty copy
    check_room(w, want)
    for page in w.pages:
        w.update_page_form_field_values(page, want, auto_regenerate=False)
    w.set_need_appearances_writer(True)
    with open(out, "wb") as fh:
        w.write(fh)
    back = PdfReader(str(out)).get_fields()
    for k, v in want.items():
        got = str(back[k].get("/V") or "")
        if got != v and not (v == "/Off" and not got):
            raise DrawError(f"{k}: wrote {v!r} but read back {got!r}")
    return len(want)


def fill(form: Path, mapping: dict, out: Path, locked=False) -> int:
    """Write to a side file first, so that a failure leaves nothing behind. locked: the map must name the form it was made for."""
    form, out = Path(form), Path(out)
    if form.resolve() == out.resolve():
        raise DrawError("The output must not replace the blank form.")
    group, now, made_for = kind(form), fingerprint(form), mapping.get("form_sha256")
    if locked and not made_for:
        raise DrawError(f'The map does not say which version of the form it was made for. Compare each place in the map with {form.name}. Then add "form_sha256": "{now}" to the map')
    if made_for and made_for != now:
        raise DrawError(f'{form.name} is not the file that this map was made for. The lender may have sent a new version, and places can move. Run template.py inspect, correct the map, then set form_sha256 to "{now}"')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        side = Path(tmp) / out.name
        if mapping.get("positions"):
            from custom_forms import overlay
            if group != "fields":
                raise DrawError("Positions are only for static PDFs")
            n = overlay(form, mapping, side)
        else:
            n = fill_book(form, mapping.get("cells") or {}, side, mapping.get("replace") or (), mapping.get("row_amounts") or (), mapping.get("not_in_total") or ()) if group == "cells" else fill_pdf(form, mapping.get("fields") or {}, side)
        side.replace(out)
        return n


if __name__ == "__main__":
    try:
        a = sys.argv[1:]
        if (len(a) == 3 or len(a) == 4 and a[3] == "--single-reserve") and a[0] == "suggest":
            from custom_forms import suggest
            draft = suggest(Path(a[1]), single_reserve=len(a) == 4)
            with open(a[2], "x", encoding="utf-8") as target:
                json.dump(draft, target, indent=2)
            print("Draft only. Review matching fields, blank fields and signature areas before use.")
        elif len(a) in (2, 3) and a[0] == "inspect":
            print("\n".join(inspect(Path(a[1]))))
            if len(a) == 3:
                if Path(a[2]).exists():
                    raise DrawError(f"{a[2]} exists. Pick another name, so that nothing is lost")
                Path(a[2]).write_text(json.dumps(starter(Path(a[1])), indent=2) + "\n", encoding="utf-8")
                print(f"\nWrote {a[2]}. Fill in the places.")
        elif len(a) == 4 and a[0] == "fill":
            with open(a[2], encoding="utf-8") as fh:
                ready_map, _ = resolve(json.load(fh, parse_float=Decimal), None)
            n = fill(Path(a[1]), ready_map, Path(a[3]), locked=True)
            print(f"Filled {n} places. Each one was read back and matches.")
        else:
            sys.exit(__doc__)
    except (DrawError, OSError, ValueError) as e:
        sys.exit(f"STOP: {e}")
