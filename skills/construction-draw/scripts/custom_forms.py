"""Conservative label suggestions and reviewed, point-based static PDF placement."""
import io
import re
from decimal import Decimal

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

from engine import DrawError
import template as T

LABELS = {
    "loan": "loan_number", "loannumber": "loan_number", "loanid": "loan_number",
    "borrower": "borrower", "borrowername": "borrower", "project": "project",
    "propertyname": "project", "projectname": "project", "address": "address",
    "lender": "lender", "servicer": "lender", "requestdate": "date",
    "drawnumber": "number", "requestnumber": "number", "requestamount": "total",
    "amountrequested": "total", "requestedamount": "total",
    "availablebalance": "available", "closing": "closing", "closingbalance": "closing",
    "balanceafterfunding": "closing", "openingbalance": "opening",
    "paidbyloan": "loan.this_draw", "paidbyborrower": "equity.this_draw",
    "hardcosts": "budget_hard.this_draw", "softcosts": "budget_soft.this_draw"
}


def suggest(form, single_reserve=False):
    m = T.starter(form)
    m.update(review_required=True, unresolved=[], by_hand=[])
    group = T.kind(form)

    labels = LABELS.copy()
    if single_reserve:
        labels.update(invoice="line.1.invoice", invoicenumber="line.1.invoice", vendor="line.1.vendor",
                      amount="line.1.amount", requestamount="line.1.amount", requestedamount="line.1.amount",
                      amountrequested="line.1.amount", date="date")

    def suggest_entry(dest, label, hand=False):
        key = re.sub("[^a-z0-9]", "", label.lower())
        if hand:
            m["by_hand"].append(dest)
        elif key in labels:
            m[group][dest] = "{" + labels[key] + "}"
        else:
            m["unresolved"].append(dest)

    if group == "fields":
        reader = PdfReader(str(form))
        if reader.is_encrypted:
            raise DrawError("Request an unlocked copy")
        fields = reader.get_fields()
        if not fields:
            m["positions"] = {}
            m["pages"] = [{"page": i, "width": float(p.mediabox.width), "height": float(p.mediabox.height)}
                          for i, p in enumerate(reader.pages, 1)]
            m["note"] = "Static PDF. Review page images and specify fields plus positions in points from the lower left."
            return m
        hand = T.boxes_to_sign(form, fields)
        for name, field in fields.items():
            if field.get("/FT") != "/Tx" or field.get("/V") or field.get("/Ff", 0) & 1:
                m["by_hand"].append(name)
            else:
                suggest_entry(name, str(field.get("/TU") or name), name in hand)
    else:
        for ws in T.open_book(form):
            if ws.sheet_state != "visible":
                continue
            for row in ws.iter_rows():
                for cell in row:
                    if cell.data_type != "s" or not isinstance(cell.value, str) or cell.column >= 16384:
                        continue
                    if cell.row == 1 and re.search(r"[|]|\b(?:sample|example|form)\b", cell.value, re.I):
                        continue
                    dest = ws.cell(cell.row, cell.column + 1)
                    if dest.value is None and not isinstance(dest, T.MergedCell):
                        suggest_entry(ws.title + "!" + dest.coordinate, cell.value, bool(T.place_to_sign(ws, dest)))
    return m


def overlay(form, mapping, out):
    reader = PdfReader(str(form))
    if reader.is_encrypted or reader.get_fields() or reader.trailer["/Root"].get("/AcroForm"):
        raise DrawError("Use an unsigned, static PDF without interactive boxes for positioned entries")
    fields, boxes = mapping["fields"], mapping["positions"]
    if not fields or set(fields) != set(boxes):
        raise DrawError("Every named entry must have exactly one position")
    writer = PdfWriter()
    for name, box in boxes.items():
        if T.SIGN.search(name) or T.SIG_BOX.search(name) or T.PROMISE.search(name):
            raise DrawError(f"{name}: signatures and certifications must stay blank")
        if not isinstance(box, list) or len(box) != 5 or type(box[0]) is not int or not 1 <= box[0] <= len(reader.pages):
            raise DrawError(f"{name}: expected [page, left, baseline, width, font_size]")
    for i, page in enumerate(reader.pages, 1):
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        if page.rotation or tuple(page.cropbox) != tuple(page.mediabox) or tuple(page.mediabox.lower_left) != (0, 0):
            raise DrawError("Normalize page rotation and crop before positioning entries")
        buffer = io.BytesIO()
        canvas = Canvas(buffer, pagesize=(w, h))
        used = []
        for name, (pg, left, baseline, width, size) in boxes.items():
            if pg != i:
                continue
            x, y, span, pt = map(float, (left, baseline, width, size))
            if not (0 <= x < x + span <= w and 7 <= pt <= 18 and pt <= y <= h-pt):
                raise DrawError(f"{name}: invalid size or position on page {i}")
            if any(x < b and x+span > a and y+pt > c and y-pt*.3 < d for a,b,c,d in used):
                raise DrawError(f"{name}: overlapping entries on page {i}")
            used.append((x,x+span,y-pt*.3,y+pt))
            value = fields[name]
            text = f"{value:,.2f}" if isinstance(value, Decimal) else str(value)
            if not text.strip() or not text.isprintable() or not text.isascii() or stringWidth(text, "Helvetica", pt) > span:
                raise DrawError(f"{name}: blank, unsupported characters or text too wide")
            canvas.setFont("Helvetica", pt)
            canvas.drawString(x, y, text)
        canvas.showPage()
        canvas.save()
        target = writer.add_page(page)
        target.merge_page(PdfReader(buffer).pages[0])
    writer.write(str(out))
    check = PdfReader(str(out))
    for name, value in fields.items():
        expected = f"{value:,.2f}" if isinstance(value, Decimal) else str(value)
        if expected not in check.pages[boxes[name][0]-1].extract_text():
            raise DrawError(f"{name}: could not verify printed text")
    return len(fields)
