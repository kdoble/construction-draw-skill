"""Fill the lender's own Excel or PDF form.

  python3 template.py inspect FORM            list every cell or field
  python3 template.py fill FORM MAP OUT       fill it, then read it back

MAP is JSON: {"cells": {"Sheet1!C5": "value"}, "fields": {"BorrowerName": "value"}}.
A formula cell, a merged cell that is not the anchor, or an unknown field is refused.
"""
import json
import sys
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from pypdf import PdfReader, PdfWriter

from engine import DrawError


def inspect(form: Path) -> list[str]:
    if form.suffix.lower() in (".xlsx", ".xlsm"):
        wb = load_workbook(form, keep_vba=form.suffix.lower() == ".xlsm")
        return [f"{ws.title}!{c.coordinate}\t{'FORMULA' if c.data_type == 'f' else 'text'}\t{c.value}"
                for ws in wb for row in ws.iter_rows() for c in row if c.value is not None]
    if form.suffix.lower() == ".pdf":
        fields = PdfReader(str(form)).get_fields() or {}
        if not fields:
            raise DrawError("This PDF has no fillable fields. Ask the lender for the Excel or fillable version.")
        return [f"{k}\t{v.get('/FT')}\t{v.get('/V') or ''}\t{v.get('/_States_') or ''}" for k, v in fields.items()]
    raise DrawError(f"{form.suffix} is not supported. Use .xlsx, .xlsm or a fillable .pdf.")


def fill(form: Path, mapping: dict, out: Path) -> int:
    if form.resolve() == out.resolve():
        raise DrawError("The output must not replace the blank form.")
    if form.suffix.lower() in (".xlsx", ".xlsm"):
        wb = load_workbook(form, keep_vba=form.suffix.lower() == ".xlsm")
        cells = mapping.get("cells") or {}
        if not cells:
            raise DrawError("The map has no cells.")
        for ref, value in cells.items():
            sheet, _, addr = ref.rpartition("!")
            if sheet not in wb.sheetnames:
                raise DrawError(f"{ref}: there is no sheet called {sheet!r}")
            cell = wb[sheet][addr]
            if isinstance(cell, MergedCell):
                raise DrawError(f"{ref}: this is inside a merged cell. Use its top left cell.")
            if cell.data_type == "f":
                raise DrawError(f"{ref}: this is the lender's formula. Do not write over it.")
            cell.value = float(value) if isinstance(value, Decimal) else value
            if isinstance(value, str):
                cell.data_type = "s"
        wb.save(out)
        back = load_workbook(out)
        for ref, value in cells.items():
            sheet, _, addr = ref.rpartition("!")
            got = back[sheet][addr].value
            if got != (float(value) if isinstance(value, Decimal) else value) and not (value == "" and got is None):
                raise DrawError(f"{ref}: wrote {value!r} but read back {got!r}")
        return len(cells)
    if form.suffix.lower() == ".pdf":
        want = {k: str(v) for k, v in (mapping.get("fields") or {}).items()}
        known = PdfReader(str(form)).get_fields() or {}
        unknown = sorted(set(want) - set(known))
        if unknown or not want:
            raise DrawError(f"These fields are not in the form: {', '.join(unknown)}" if unknown else "The map has no fields.")
        signed = [k for k in want if known[k].get("/FT") == "/Sig"]
        if signed:
            raise DrawError(f"{', '.join(signed)}: a person must sign. This tool does not fill signature fields.")
        w = PdfWriter(clone_from=str(form))
        w._root_object["/AcroForm"].get_object().pop("/XFA", None)  # else Acrobat shows the old empty copy
        for page in w.pages:
            w.update_page_form_field_values(page, want, auto_regenerate=False)
        w.set_need_appearances_writer(True)
        with open(out, "wb") as fh:
            w.write(fh)
        back = PdfReader(str(out)).get_fields()
        for k, v in want.items():
            if str(back[k].get("/V") or "") != v:
                raise DrawError(f"{k}: wrote {v!r} but read back {back[k].get('/V')!r}")
        return len(want)
    raise DrawError(f"{form.suffix} is not supported.")


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "inspect":
            print("\n".join(inspect(Path(sys.argv[2]))))
        elif len(sys.argv) == 5 and sys.argv[1] == "fill":
            with open(sys.argv[3], encoding="utf-8") as fh:
                n = fill(Path(sys.argv[2]), json.load(fh, parse_float=Decimal), Path(sys.argv[4]))
            print(f"Filled {n} places. Each one was read back and matches.")
        else:
            sys.exit(__doc__)
    except (DrawError, OSError, ValueError) as e:
        sys.exit(f"STOP: {e}")
