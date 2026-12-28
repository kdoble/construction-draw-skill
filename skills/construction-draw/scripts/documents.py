"""Excel and PDF output. The layout and wording are our own, not AIA's."""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as col
import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from engine import DrawError, cents, money

FMT = '#,##0.00_);(#,##0.00)'
INK, HEAD, RULE = colors.HexColor("#1b2a38"), colors.HexColor("#e6ebf0"), colors.HexColor("#9aa7b3")
INPUT, BOLD, THIN = Font(color="0000FF"), Font(bold=True), Side(style="thin", color="9AA7B3")
STY = getSampleStyleSheet()
SMALL = ParagraphStyle("small", parent=STY["Normal"], fontSize=7.5, leading=9)
RIGHT = ParagraphStyle("right", parent=SMALL, alignment=2)
BODY = ParagraphStyle("body", parent=STY["Normal"], fontSize=9.5, leading=13)
H1 = ParagraphStyle("h1", parent=STY["Heading1"], fontSize=16, leading=20, textColor=INK, spaceAfter=4)
H2 = ParagraphStyle("h2", parent=STY["Heading2"], fontSize=11, leading=14, textColor=INK, spaceBefore=10)

PAY_CERT = ("The contractor states that, to the best of its knowledge, the work billed here was done as the contract "
            "requires, the amounts are correct, and earlier payments received were used to pay for work billed earlier.")
DRAW_CERT = ("The borrower states that, to the best of its knowledge, the costs listed here are for this project, the amounts "
             "are correct, none was funded in an earlier draw except as noted, and the budget shown is current.")


# ---------- Excel, with live formulas ----------

def _sheet(wb, title, headers, widths):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for i, w in enumerate(widths, 1):
        c = ws.cell(1, i)
        c.font, c.fill = BOLD, PatternFill("solid", fgColor="E6EBF0")
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[col(i)].width = w
    ws.freeze_panes = "A2"
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:1"
    ws.oddHeader.center.text, ws.oddFooter.center.text = getattr(wb, "label", ""), "&A, page &P of &N"
    return ws


def _put(ws, ref, value, fmt=FMT):
    c = ws[ref]
    c.value = value
    if fmt:
        c.number_format = fmt
    if not (isinstance(value, str) and value.startswith("=")):
        c.font = INPUT
    return c


def _text(ws, row, column, value):
    """User text. Never let it become a formula."""
    c = ws.cell(row, column, "" if value is None else str(value))
    c.data_type = "s"
    c.alignment = Alignment(wrap_text=True, vertical="top")


def pay_app_sheets(wb, app):
    ws = _sheet(wb, "Continuation", ["Item", "Description", "Scheduled value", "Earlier work", "Work this period", "Stored now",
                                     "Completed and stored", "Percent", "Balance to finish", "Retainage", "Work rate", "Stored rate"],
                [8, 38, 16, 16, 16, 14, 18, 9, 16, 14, 9, 9])
    for r, x in enumerate(app.lines, 2):
        _text(ws, r, 1, x.id); _text(ws, r, 2, x.description)
        for c, v in zip("CDEF", (x.scheduled, x.previous, x.this_period, x.stored)):
            _put(ws, f"{c}{r}", v / 100)
        _put(ws, f"K{r}", float(x.rate_work) / 100, "0.00%"); _put(ws, f"L{r}", float(x.rate_stored) / 100, "0.00%")
        _put(ws, f"G{r}", f"=D{r}+E{r}+F{r}"); _put(ws, f"H{r}", f"=IF(C{r}=0,0,G{r}/C{r})", "0.0%")
        _put(ws, f"I{r}", f"=C{r}-G{r}"); _put(ws, f"J{r}", f"=ROUND((D{r}+E{r})*K{r},2)+ROUND(F{r}*L{r},2)")
    n = len(app.lines) + 2
    ws[f"B{n}"] = "Total"
    for c in "CDEFGIJ":
        _put(ws, f"{c}{n}", f"=SUM({c}2:{c}{n - 1})")
    _put(ws, f"H{n}", f"=IF(C{n}=0,0,G{n}/C{n})", "0.0%")
    for c in range(1, 13):
        ws.cell(n, c).font, ws.cell(n, c).border = BOLD, Border(top=THIN)
    s = _sheet(wb, "Pay application", ["Line", "Application for payment", "Amount"], [8, 52, 20])
    rows = [("1", "Original contract", app.original_contract / 100), ("2", "Approved change orders", app.change_orders / 100),
            ("3", "Contract to date", "=C2+C3"), ("4", "Completed and stored to date", f"=Continuation!G{n}"),
            ("5", "Retainage", f"=Continuation!J{n}"), ("6", "Earned less retainage", "=C5-C6"),
            ("7", "Earlier certificates", app.previous_certificates / 100), ("8", "Payment due now", "=C7-C8"),
            ("9", "Balance to finish, with retainage", "=C4-C7")]
    for r, (a, b, v) in enumerate(rows, 2):
        s[f"A{r}"], s[f"B{r}"] = a, b
        _put(s, f"C{r}", v)
    s["B9"].font = s["C9"].font = BOLD
    return {("Pay application", "C4"): app.contract_to_date, ("Pay application", "C5"): app.completed_and_stored,
            ("Pay application", "C6"): app.retainage, ("Pay application", "C9"): app.payment_due,
            ("Pay application", "C10"): app.balance_to_finish}


def draw_sheets(wb, draw):
    ws = _sheet(wb, "Draw summary", ["Code", "Budget line", "Type", "Original budget", "Approved changes", "Revised budget", "Earlier draws",
                                     "This draw", "Drawn to date", "Balance to fund", "Percent drawn"], [9, 32, 12, 16, 16, 16, 16, 16, 16, 16, 9])
    last = max(len(draw.costs) + 1, 2)
    for r, b in enumerate(draw.budget, 2):
        _text(ws, r, 1, b.code); _text(ws, r, 2, b.description); _text(ws, r, 3, b.category)
        for c, v in zip("DEG", (b.original, b.changes, b.previous)):
            _put(ws, f"{c}{r}", v / 100)
        _put(ws, f"F{r}", f"=D{r}+E{r}")
        _put(ws, f"H{r}", f"=SUMIF('Cost detail'!$E$2:$E${last},A{r},'Cost detail'!$F$2:$F${last})")
        _put(ws, f"I{r}", f"=G{r}+H{r}"); _put(ws, f"J{r}", f"=F{r}-I{r}"); _put(ws, f"K{r}", f"=IF(F{r}=0,0,I{r}/F{r})", "0.0%")
    n = len(draw.budget) + 2
    ws[f"B{n}"] = "Total"
    for c in "DEFGHIJ":
        _put(ws, f"{c}{n}", f"=SUM({c}2:{c}{n - 1})")
    _put(ws, f"K{n}", f"=IF(F{n}=0,0,I{n}/F{n})", "0.0%")
    for c in range(1, 12):
        ws.cell(n, c).font, ws.cell(n, c).border = BOLD, Border(top=THIN)
    d = _sheet(wb, "Cost detail", ["No.", "Vendor", "Invoice", "Invoice date", "Code", "Amount", "Payment ref", "Paid on", "Cleared", "File", "Retainage held"],
               [6, 34, 18, 13, 9, 16, 16, 13, 13, 36, 16])
    for r, c in enumerate(draw.costs, 2):
        p = c.get("payment") or {}
        d[f"A{r}"] = r - 1
        for i, v in ((2, c.get("vendor")), (3, c.get("invoice")), (4, c.get("invoice_date")), (5, c["code"]),
                     (7, p.get("ref")), (8, p.get("date")), (9, p.get("cleared")), (10, c.get("file"))):
            _text(d, r, i, v)
        _put(d, f"F{r}", c["cents"] / 100); _put(d, f"K{r}", c.get("held", 0) / 100)
    m = len(draw.costs) + 2
    d[f"B{m}"] = "Total"
    _put(d, f"F{m}", f"=SUM(F2:F{m - 1})"); _put(d, f"K{m}", f"=SUM(K2:K{m - 1})")
    d[f"B{m}"].font = d[f"F{m}"].font = BOLD
    s = _sheet(wb, "Sources", ["Source", "Total", "Earlier draws", "This draw", "Left"], [22, 18, 18, 18, 18])
    extra, t = draw.above_equity, 5 if draw.above_equity else 4
    s["A2"], s["A3"], s[f"A{t}"] = "Borrower equity", "Loan", "Total"
    if extra:
        s["A4"] = "Borrower, past its equity"; _put(s, "B4", extra / 100); _put(s, "C4", extra / 100); _put(s, "D4", 0); _put(s, "E4", "=B4-C4-D4")
    for r, (v, before) in enumerate(((draw.equity, draw.equity_previous - extra), (draw.loan, draw.loan_previous)), 2):
        _put(s, f"B{r}", v / 100); _put(s, f"C{r}", before / 100)
    _put(s, "D2", f"=MAX(0,MIN('Draw summary'!H{n},B2-C2))" if draw.equity_first else 0); _put(s, "D3", f"='Draw summary'!H{n}-D2" + (f"+{draw.carried / 100}" if draw.carried else ""))
    _put(s, "E2", "=MAX(0,B2-C2-D2)"); _put(s, "E3", "=B3-C3-D3")
    for c in "BCDE":
        _put(s, f"{c}{t}", f"=SUM({c}2:{c}{t - 1})")
    for c in "ABCDE":
        s[f"{c}{t}"].font = BOLD
    return {("Cost detail", f"K{m}"): draw.held, ("Sources", "D2"): draw.equity_this_draw, ("Sources", "D3"): draw.loan_this_draw, ("Sources", f"E{t}"): draw.sources_left, ("Draw summary", f"F{n}"): draw.revised_budget, ("Draw summary", f"H{n}"): draw.total,
            ("Draw summary", f"J{n}"): draw.balance_to_fund, ("Cost detail", f"F{m}"): draw.total}


def findings_sheet(wb, findings):
    if not findings:
        return
    ws = _sheet(wb, "Open items", ["Level", "Rule", "What to fix"], [10, 28, 100])
    for r, f in enumerate(findings, 2):
        for i, k in enumerate(("level", "rule", "text"), 1):
            _text(ws, r, i, f[k])


def about_sheet(wb, pairs):
    ws = _sheet(wb, "About", ["", ""], [26, 70])
    ws["A1"] = "About this file"
    for r, (a, b) in enumerate(((a, b) for a, b in pairs if b), 2):
        _text(ws, r, 1, a); _text(ws, r, 2, b)


def write_workbook(path: Path, app=None, draw=None, reserve=None, findings=(), about=()) -> str:
    wb = Workbook(); wb.remove(wb.active)
    expected, wb.label = {}, ", ".join(str(b) for a, b in about if b and a in ("Project", "Request")).replace("&", "&&")[:200]
    about_sheet(wb, about)
    if draw:
        expected.update(draw_sheets(wb, draw))
    if reserve:
        expected.update(reserve_sheets(wb, reserve))
    if app:
        expected.update(pay_app_sheets(wb, app))
    findings_sheet(wb, findings)
    wb.save(path)
    return recalc_check(path, expected)


def office_app():
    return shutil.which("soffice") or shutil.which("libreoffice") or next((p for p in ("/Applications/LibreOffice.app/Contents/MacOS/soffice", r"C:\Program Files\LibreOffice\program\soffice.com", r"C:\Program Files\LibreOffice\program\soffice.exe") if os.path.exists(p)), None)


def recalculated(path: Path):
    """The same workbook with every formula worked out by LibreOffice. None when it is not installed."""
    office = office_app()
    if not office:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run([office, f"-env:UserInstallation={Path(tmp, 'profile').as_uri()}", "--headless", "--convert-to", "xlsx",
                            "--outdir", tmp, str(path)], check=True, capture_output=True, timeout=120)
        except subprocess.SubprocessError as e:
            raise OSError(f"LibreOffice did not finish ({type(e).__name__})") from e
        return load_workbook(Path(tmp, Path(path).with_suffix(".xlsx").name), data_only=True)


def store_values(path: Path, wb):
    """Write the results beside the formulas, so that a phone or a mail preview shows the totals and not blanks."""
    fd, side = tempfile.mkstemp(suffix=".xlsx", dir=Path(path).parent)
    os.close(fd)
    side = Path(side)
    with zipfile.ZipFile(path) as old:
        rels = dict(re.findall(r'Target="/?(?:xl/)?(worksheets/[^"]+)"[^>]*?Id="([^"]+)"', old.read("xl/_rels/workbook.xml.rels").decode()))
        rels.update({t: i for i, t in re.findall(r'Id="([^"]+)"[^>]*?Target="/?(?:xl/)?(worksheets/[^"]+)"', old.read("xl/_rels/workbook.xml.rels").decode())})
        ids = {}
        for tag in re.findall(r"<sheet [^>]+>", old.read("xl/workbook.xml").decode()):
            ids[re.search(r'r:id="([^"]+)"', tag)[1]] = len(ids)
        with zipfile.ZipFile(side, "w", zipfile.ZIP_DEFLATED) as new:
            for item in old.infolist():
                data = old.read(item.filename)
                part = item.filename.removeprefix("xl/")
                if part in rels and rels[part] in ids:
                    ws = wb.worksheets[ids[rels[part]]]

                    def put(m):
                        v = ws[m[1]].value
                        return f'<c r="{m[1]}"{m[2]}>{m[3]}<v>{v!r}</v></c>' if isinstance(v, (int, float)) and not isinstance(v, bool) else m[0]
                    data = re.sub(r'<c r="([A-Z]+\d+)"([^>]*)>(<f>[^<]*</f>)<v\s*(?:/>|></v>)</c>', put, data.decode("utf-8")).encode("utf-8")
                new.writestr(item, data)
    side.replace(path)


def no_errors(wb):
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "e" or isinstance(c.value, str) and re.fullmatch(r"#(REF!|VALUE!|DIV/0!|NAME\?|N/A|NUM!|NULL!)", c.value):
                    raise DrawError(f"Excel error {c.value} at {ws.title}!{c.coordinate}")


def recalc_check(path: Path, expected: dict) -> str:
    """Recalculate in LibreOffice and compare with the engine to the cent."""
    try:
        wb = recalculated(path)
    except OSError:
        return "NOT CHECKED: LibreOffice could not work out the Excel formulas. Open the Excel file, look at the totals, and save it before you send it."
    if wb is None:
        return "NOT CHECKED: LibreOffice is not installed, so the Excel formulas were not recalculated. Open the Excel file once and save it before you send it. Until then, a phone or a mail preview can show the totals as blanks."
    no_errors(wb)
    for (sheet, ref), want in expected.items():
        got = wb[sheet][ref].value
        if not isinstance(got, (int, float)) or round(got * 100) != want:
            raise DrawError(f"Excel shows {got} at {sheet}!{ref}. The engine says {money(want)}.")
    store_values(path, wb)
    return f"CHECKED: {len(expected)} Excel totals match the engine to the cent."


# ---------- PDF ----------

def P(text, style=SMALL):
    return Paragraph(escape(str(text if text is not None else "")).replace("\n", "<br/>"), style)


def table(headers, rows, widths, right=(), total=False):
    data = [[P(h, RIGHT if i in right else SMALL) for i, h in enumerate(headers)]] if headers else []
    data += [[P(v, RIGHT if i in right else SMALL) for i, v in enumerate(r)] for r in rows]
    t = Table(data, colWidths=[w * inch for w in widths], repeatRows=1 if headers else 0, hAlign="LEFT")
    style = [("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if headers:
        style.append(("BACKGROUND", (0, 0), (-1, 0), HEAD))
    if total:
        style += [("LINEABOVE", (0, -1), (-1, -1), 1, INK), ("BACKGROUND", (0, -1), (-1, -1), HEAD)]
    t.setStyle(TableStyle(style))
    return t


def signature(who, extra=(), wide=3.8):
    rows = [["Company", who or ""], ["Signed by", ""], ["Name and title", ""], ["Date", ""], *[[e, ""] for e in extra]]
    t = Table([[P(a), P(b)] for a, b in rows], colWidths=[1.4 * inch, wide * inch], rowHeights=[21] * len(rows), hAlign="LEFT")
    t.setStyle(TableStyle([("LINEBELOW", (1, 0), (1, -1), 0.6, INK), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
    return t


def render(path: Path, story, label, draft, wide=False):
    def page(c, doc):
        c.saveState()
        w, h = doc.pagesize
        c.setFont("Helvetica", 7); c.setFillColor(INK)
        c.drawString(0.5 * inch, 0.32 * inch, label); c.drawRightString(w - 0.5 * inch, 0.32 * inch, f"Page {doc.page}")
        if draft:
            c.setFont("Helvetica-Bold", 9); c.setFillColor(colors.HexColor("#a32020"))
            c.drawRightString(w - 0.5 * inch, h - 0.35 * inch, "DRAFT. OPEN ITEMS REMAIN. DO NOT SEND.")
        c.restoreState()
    SimpleDocTemplate(str(path), pagesize=landscape(letter) if wide else letter, leftMargin=0.5 * inch, rightMargin=0.5 * inch,
                      topMargin=0.55 * inch, bottomMargin=0.55 * inch, title=label).build(story, onFirstPage=page, onLaterPages=page)


def facts(pairs):
    must = ("Borrower", "Owner", "Contractor", "Lender", "Lender or servicer", "Project", "Property")
    return table(None, [[a, b or "NOT GIVEN"] for a, b in pairs if b or a in must], [1.8, 5.2])


def back_pages(checklist, findings, excluded, draft=True):
    """What is in the package, what was left out, and what is open."""
    story = [PageBreak(), P("Package Checklist", H1)]
    story.append(table(["Item", "Status", "Note"], checklist, [3.2, 1.6, 5.1]) if checklist else P("The project file lists no other papers.", BODY))
    if excluded:
        story += [P("Left out of this request", H2), table(["File", "Vendor", "Invoice", "Amount", "Why"], excluded, [2.2, 2.0, 1.1, 1.0, 3.6], right=(3,))]
    if findings:
        story += [P("Open items" if draft else "Notes", H2), table(["Level", "What to fix"] if draft else ["No.", "Note"], [[f["level"] if draft else i, f["text"]] for i, f in enumerate(findings, 1)], [0.8, 9.1])]
    return story


def pay_app_pdf(path, project, app, draft, notices=(), extra=None):
    m = money
    label = f"Application for payment {app.number}, {project.get('name', '')}"
    lines = [("1", "Original contract", app.original_contract), ("2", "Approved change orders", app.change_orders),
             ("3", "Contract to date (1 + 2)", app.contract_to_date), ("4", "Completed and stored to date", app.completed_and_stored),
             ("5", "Retainage", app.retainage), ("6", "Earned less retainage (4 - 5)", app.earned_less_retainage),
             ("7", "Earlier certificates", app.previous_certificates), ("8", "PAYMENT DUE NOW (6 - 7)", app.payment_due),
             ("9", "Balance to finish, with retainage (3 - 6)", app.balance_to_finish)]
    c = project.get("contractor", {})
    story = [P("Application for Payment", H1),
             facts([("Project", project.get("name")), ("Property", project.get("address")), ("Owner", project.get("borrower")),
                    ("Contractor", c.get("name")), ("Architect", project.get("architect")), ("Contract date", c.get("contract_date")),
                    ("Application number", str(app.number)), ("Work through", app.period_to)]), Spacer(1, 10),
             table(["Line", "", "Amount"], [[a, b, m(v)] for a, b, v in lines], [0.5, 4.7, 1.8], right=(2,))]
    waiting = [c for c in app.other_changes if c["status"] == "pending"]
    if waiting:
        notices = [*notices, "Change orders that are waiting for approval. They are not in the figures above: " + "; ".join(f"{c.get('number')}, {c.get('description') or 'no description'}, {m(cents(c.get('amount') or 0))}" for c in waiting) + "."]
    ok = app.rate_change
    if all(ok.get(k) for k in ("approved_by", "date", "reason")):
        notices = [*notices, f"Change in retainage, approved by {ok['approved_by']} on {ok['date']}: {ok['reason']}."]
    for n in notices:
        story += [Spacer(1, 6), P(n, BODY)]
    left = [P("Contractor statement", H2), P(PAY_CERT, BODY), signature(c.get("name"), ("Notary, if the contract requires it",), 3.4)]
    right = [P("Architect or owner review", H2), P("Amount approved: $ ____________________ If this differs from line 8, attach the reason.", BODY), signature(project.get("architect"), wide=3.4)]
    both = Table([[left, right]], colWidths=[5 * inch, 5 * inch], hAlign="LEFT")
    both.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story += [both, PageBreak(), P("Continuation Sheet", H1)]
    rows = [[x.id, x.description, m(x.scheduled), m(x.previous), m(x.this_period), m(x.stored), m(x.completed), f"{x.percent}%", m(x.balance), m(x.retainage)] for x in app.lines]
    tot = lambda k: m(sum(getattr(x, k) for x in app.lines))
    rows.append(["", "Total", tot("scheduled"), tot("previous"), tot("this_period"), tot("stored"), tot("completed"), "", tot("balance"), tot("retainage")])
    story.append(table(["Item", "Description", "Scheduled value", "Earlier work", "This period", "Stored now", "Completed and stored", "%", "Balance", "Retainage"],
                       rows, [0.5, 2.1, 1.05, 1.0, 1.0, 0.9, 1.05, 0.6, 1.0, 0.8], right=range(2, 10), total=True))
    signed = [c for c in app.other_changes if c["status"] == "approved"]
    if signed:
        story += [P("Approved change orders", H2), table(["No.", "Description", "Amount", "Approved by", "Date"], [[c.get("number"), c.get("description"), m(cents(c["amount"])), c.get("approved_by") or "NOT GIVEN", c.get("date") or "NOT GIVEN"] for c in signed], [0.6, 4.2, 1.3, 2.8, 1.0], right=(2,))]
    if extra:
        story += back_pages(**extra, draft=draft)
    render(path, story, label, draft, wide=True)


def draw_pdf(path, project, draw, draft, checklist, findings, excluded=()):
    m = money
    label = f"Draw request {draw.number}, {project.get('name', '')}"
    story = [P(f"Draw Request {draw.number}", H1),
             facts([("Borrower", project.get("borrower")), ("Lender", project.get("lender")), ("Loan number", project.get("loan_number")),
                    ("Project", project.get("name")), ("Property", project.get("address")), ("Period", f"{draw.period_from} to {draw.period_to}"),
                    ("Costs are", {"invoiced": "Invoiced, not yet paid", "paid": "Paid by the borrower", "cleared": "Paid and cleared"}[draw.basis])]),
             P("Amount requested", H2),
             table(["Source", "Total", "Earlier", "This draw", "Left"],
                   [["Borrower equity", m(draw.equity), m(draw.equity_previous - draw.above_equity), m(draw.equity_this_draw), m(draw.equity_left)],
                    ["Loan", m(draw.loan), m(draw.loan_previous), m(draw.loan_this_draw), m(draw.loan - draw.loan_previous - draw.loan_this_draw)],
                    *([["Borrower, past its equity", m(draw.above_equity), m(draw.above_equity), m(0), m(0)]] if draw.above_equity else []),
                    ["Total", m(draw.equity + draw.loan + draw.above_equity), m(draw.equity_previous + draw.loan_previous), m(draw.requested), m(draw.sources_left)]],
                   [2.6, 1.4, 1.4, 1.4, 1.4], right=range(1, 5), total=True),
             *([P(f"The lender paid {m(draw.short)} less than the last draw asked for. " + (f"The loan figure for this draw includes that amount again, for {draw.carry_vendor}. The cost itself is in the last draw." if draw.carried else "The borrower paid that part. The loan figures above count only what the lender paid."), BODY)] if draw.short else []),
             P("Is the loan in balance?", H2),
             P(f"Funds left after this draw: {m(draw.sources_left)}. Budget left to fund: {m(draw.balance_to_fund)}.", BODY),
             KeepTogether([P("Borrower statement", H2), P(DRAW_CERT + (" Budget changes that are not approved are listed under the budget and are not counted." if draw.uncounted else ""), BODY), signature(project.get("borrower"))]), PageBreak(), P("Budget Summary", H1)]
    rows = [[b.code, b.description, m(b.original), m(b.changes), m(b.revised), m(b.previous), m(b.this_draw), m(b.drawn), m(b.balance)] for b in draw.budget]
    tot = lambda k: m(sum(getattr(b, k) for b in draw.budget))
    rows.append(["", "Total", *[tot(k) for k in ("original", "changes", "revised", "previous", "this_draw", "drawn", "balance")]])
    story += [table(["Code", "Budget line", "Original", "Changes", "Revised", "Earlier draws", "This draw", "Drawn to date", "Balance to fund"], rows,
                    [0.6, 2.2, 1.05, 0.95, 1.05, 1.05, 1.05, 1.05, 1.0], right=range(2, 9), total=True),
              *([P("Not counted in this budget", H2), P("These changes have no approver or date. The figures above do not include them.", BODY), *[P("- " + x, BODY) for x in draw.uncounted]] if draw.uncounted else []),
              *([P("Approved budget changes", H2), table(["From", "To", "Amount", "Approved by", "Date", "Reason"], [[x["from"], x["to"], m(x["cents"]), x["by"], x["date"], x["why"]] for x in draw.changes], [0.9, 0.6, 1.1, 2.9, 0.9, 3.5], right=(2,))] if draw.changes else []),
              PageBreak(), P("Cost Detail", H1)]
    hold = draw.held > 0
    rows = [[i, c["vendor"], c.get("invoice"), c.get("invoice_date"), c["code"], m(c["cents"]), (c.get("payment") or {}).get("ref"), (c.get("payment") or {}).get("date"), (c.get("payment") or {}).get("cleared"), *([m(c["cents"] + c["held"]), m(c["held"])] if hold else [])]
            for i, c in enumerate(draw.costs, 1)] + [["", "Total", "", "", "", m(draw.total), "", "", "", *([m(draw.total + draw.held), m(draw.held)] if hold else [])]]
    story += [table(["No.", "Vendor", "Invoice", "Date", "Code", "Amount", "Payment ref", "Paid on", "Cleared", *(["Invoice total", "Retainage held"] if hold else [])], rows, [0.4, 2.0, 1.0, 0.8, 0.5, 1.1, 1.0, 0.8, 0.8, 0.9, 0.7] if hold else [0.4, 2.8, 1.2, 0.9, 0.6, 1.2, 1.2, 0.85, 0.85], right=(5, 9, 10), total=True),
              *back_pages(checklist, findings, excluded, draft)]
    render(path, story, label, draft, wide=True)


def waiver_pdf(path: Path, w: dict):
    """The form alone, 12 point, as Georgia requires. Notes go in the instructions, not on the form."""
    form = ParagraphStyle("form", parent=STY["Normal"], fontSize=12, leading=14, spaceAfter=6)
    bold = ParagraphStyle("formb", parent=form, fontName="Helvetica-Bold")
    story, title = [], True
    for text in w["paragraphs"]:
        title = title and len(text) < 90 and ":" not in text
        notice = text.startswith(("NOTICE", "Notice", "This document waives rights unconditionally", "DO NOT SIGN", "Note to lien"))
        heading = text.isupper() and len(text) < 90 and "_" not in text
        story.append(P(text, bold if title or notice or heading else form))
    def foot(c, doc):
        c.setFont("Helvetica", 7)
        c.drawString(0.8 * inch, 0.4 * inch, f"For signature by {w['vendor']}. " + (f"Form text: {w['cite']}." if w["cite"] else "General form. Not a state form."))
    SimpleDocTemplate(str(path), pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch, topMargin=0.6 * inch, bottomMargin=0.6 * inch,
                      title=f"Lien waiver, {w['vendor']}").build(story, onFirstPage=foot, onLaterPages=foot)


def reserve_sheets(wb, d):
    ws = _sheet(wb, "Request", ["Line", "Item", "Work or goods", "Unit or building", "Quantity", "Unit price", "Labor", "Tax and freight", "Amount", "Vendor", "Invoice", "Invoice date", "Finished", "Payment ref", "File"],
                [6, 8, 34, 18, 10, 13, 13, 11, 15, 28, 14, 12, 12, 14, 26])
    for r, x in enumerate(d.lines, 2):
        ws[f"A{r}"] = r - 1
        for i, v in ((2, x["code"]), (3, x.get("description")), (4, x.get("location")), (10, x.get("vendor")), (11, x.get("invoice")), (12, x.get("invoice_date")),
                     (13, x.get("completed")), (14, (x.get("payment") or {}).get("ref")), (15, x.get("file"))):
            _text(ws, r, i, v)
        _put(ws, f"E{r}", float(x.get("quantity", 1)), "#,##0.##")
        for c, k in zip("FG", ("unit_price", "labor")):
            _put(ws, f"{c}{r}", cents(x.get(k, 0)) / 100)
        _put(ws, f"H{r}", (cents(x.get("tax", 0)) + cents(x.get("freight", 0))) / 100)
        # When the parts do not make the amount, show the amount asked for. The open items say what is wrong.
        _put(ws, f"I{r}", f"=ROUND(E{r}*F{r},2)+G{r}+H{r}" if x["worked"] == x["cents"] else x["cents"] / 100)
    n = len(d.lines) + 2
    ws[f"C{n}"] = "Total"; _put(ws, f"I{n}", f"=SUM(I2:I{n - 1})"); ws[f"C{n}"].font = ws[f"I{n}"].font = BOLD
    a = _sheet(wb, "Reserve account", ["", "Account", "Amount"], [4, 44, 18])
    for r, (k, v) in enumerate([("Opening balance", d.opening / 100), ("Deposits", d.deposits / 100), ("Interest", d.interest / 100), ("Earlier requests", -d.previous / 100),
                                ("Available", "=SUM(C2:C5)"), ("This request", f"=-Request!I{n}"), ("Balance after this request", "=C6+C7")], 2):
        a[f"B{r}"] = k; _put(a, f"C{r}", v)
    b = _sheet(wb, "Item schedule", ["Item", "Description", "Budget", "Earlier requests", "This request", "Left"], [8, 38, 16, 16, 16, 16])
    for r, (code, i) in enumerate(d.items.items(), 2):
        _text(b, r, 1, code); _text(b, r, 2, i["description"])
        _put(b, f"C{r}", i["budget"] / 100); _put(b, f"D{r}", i["previous"] / 100)
        _put(b, f"E{r}", f"=SUMIF(Request!$B$2:$B${n - 1},A{r},Request!$I$2:$I${n - 1})"); _put(b, f"F{r}", f"=C{r}-D{r}-E{r}")
    k = len(d.items) + 2
    b[f"B{k}"] = "Not on the list"; _put(b, f"D{k}", d.off_list_before / 100); _put(b, f"E{k}", f"=Request!I{n}-SUM(E2:E{k - 1})")
    b[f"B{k + 1}"] = "Total"
    for c in "CDEF":
        _put(b, f"{c}{k + 1}", f"=SUM({c}2:{c}{k})")
    for c in "BCDEF":
        b[f"{c}{k + 1}"].font = BOLD
    return {("Item schedule", f"E{k}"): d.off_list, ("Item schedule", f"E{k + 1}"): d.total, ("Item schedule", f"D{k + 1}"): d.previous, ("Request", f"I{n}"): d.total, ("Reserve account", "C6"): d.available, ("Reserve account", "C8"): d.closing}


RESERVE_CERT = {
    "fannie": "The borrower states that the items listed are finished, and that the work follows the laws, codes and rules that apply to the property.",
    "freddie": "The borrower states that the items listed are finished and fully paid for, and that the attached invoices and proof of payment are true copies.",
    "hud": "The owner states that the funds were or will be used for the work listed. Form HUD-9250 carries HUD's own certification. The owner must read and sign that form.",
    "other": "The borrower states that the items listed are finished, are paid for unless noted, and are allowed under the loan documents."}


def reserve_pdf(path, project, d, draft, checklist, findings, excluded=()):
    m, name = money, {"replacement_reserve": "Replacement Reserve Request", "repair_escrow": "Repair Escrow Request"}[d.kind]
    label = f"{name} {d.number}, {project.get('name', '')}"
    story = [P(f"{name} {d.number}", H1),
             facts([("Borrower", project.get("borrower")), ("Lender or servicer", project.get("lender")), ("Loan number", project.get("loan_number")),
                    ("Property", f"{project.get('name')}, {project.get('address')}"), ("Units", str(project.get("units") or "")), ("Request date", d.date)]),
             P("Account", H2), table(None, [["Opening balance", m(d.opening)], ["Deposits", m(d.deposits)], ["Interest", m(d.interest)], ["Earlier requests", m(-d.previous)], ["Available", m(d.available)],
                                            ["THIS REQUEST", m(-d.total)], ["Balance after this request", m(d.closing)]], [4, 1.8], right=(1,), total=True),
             KeepTogether([P("Borrower statement", H2), P(RESERVE_CERT[d.program], BODY), signature(project.get("borrower"))]), PageBreak(), P("Work and Goods", H1)]
    rows = [[i, x["code"], x["description"], x.get("location"), str(x.get("quantity", 1)), m(cents(x.get("unit_price", 0))), m(cents(x.get("labor") or 0)), m(cents(x.get("tax") or 0) + cents(x.get("freight") or 0)), m(x["cents"]), x.get("vendor"), x.get("invoice"), x.get("completed") or "Not yet"]
            for i, x in enumerate(d.lines, 1)] + [["", "", "Total", "", "", "", "", "", m(d.total), "", "", ""]]
    story += [table(["No.", "Item", "Work or goods", "Unit or building", "Qty", "Unit price", "Labor", "Tax and freight", "Amount", "Vendor", "Invoice", "Finished"], rows,
                    [0.35, 0.5, 1.85, 1.0, 0.4, 0.85, 0.8, 0.7, 0.9, 1.25, 0.7, 0.7], right=(4, 5, 6, 7, 8), total=True)]
    paid = [[i, x.get("vendor"), x.get("invoice"), x.get("invoice_date"), m(x["cents"]), (x.get("payment") or {}).get("ref"), (x.get("payment") or {}).get("date")] if not x.get("advance")
            else [i, x.get("vendor"), "Advance, not billed yet", "", m(x["cents"]), "Not paid", ""] for i, x in enumerate(d.lines, 1)]
    story += [P("Invoices and payment", H2), table(["No.", "Vendor", "Invoice", "Invoice date", "Amount", "Payment ref", "Paid on"], paid, [0.4, 3.2, 1.6, 1.1, 1.2, 1.5, 1.0], right=(4,))]
    why = [[x["description"], x["why"]] for x in d.lines if x.get("why")]
    if why:
        story += [P("Why items not on the list should be paid", H2), table(["Item", "Reason"], why, [3, 6.9])]
    energy = [[str(n), x["description"], "Yes" if x["energy_efficient"] else "No", x.get("energy_reason") or ("" if x["energy_efficient"] else "REASON NEEDED")] for n, x in enumerate(d.lines, 1) if x.get("energy_efficient") is not None]
    if project.get("narrative"):
        story += [P("Narrative", H2), P(project["narrative"], BODY)]
    if d.program == "hud" and energy:
        story += [P("Energy efficient products", H2), table(["No.", "Item", "Efficient", "Reason if not"], energy, [0.4, 3.6, 0.8, 5.1])]
    rows = [[c, i["description"], m(i["budget"]), m(i["previous"]), m(i["this"]), m(i["budget"] - i["previous"] - i["this"])] for c, i in d.items.items()]
    rows.append(["", "Not on the list", "", m(d.off_list_before), m(d.off_list), ""])
    add = lambda k: sum(i[k] for i in d.items.values())
    rows.append(["", "Total", m(add("budget")), m(d.previous), m(d.total), m(add("budget") - add("previous") - add("this"))])
    story += [P("Item schedule", H2), table(["Item", "Description", "Budget", "Earlier", "This request", "Left"], rows, [0.6, 3.6, 1.4, 1.4, 1.4, 1.4], right=range(2, 6), total=True),
              *back_pages(checklist, findings, excluded, draft)]
    render(path, story, label, draft, wide=True)


def stamp(path: Path, text="DRAFT. OPEN ITEMS REMAIN. DO NOT SIGN OR SEND."):
    """Print a red line at the top and across every page of a form."""
    w = PdfWriter(clone_from=str(path))
    for page in w.pages:
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(width, height)); c.setFillColor(colors.HexColor("#a32020"))
        c.setFont("Helvetica-Bold", 9); c.drawRightString(width - 0.5 * inch, height - 0.3 * inch, text)
        c.setFillAlpha(0.14); c.translate(width / 2, height / 2); c.rotate(50); c.setFont("Helvetica-Bold", 120); c.drawCentredString(0, -40, "DRAFT"); c.save()
        page.merge_page(PdfReader(buf).pages[0])
    w.write(str(path))


def mark_book(path: Path):
    """A workbook that must not be sent: red tabs, and DRAFT at the top of each printed page."""
    wb = load_workbook(path, keep_vba=path.suffix.lower() == ".xlsm")
    for ws in wb.worksheets:
        ws.sheet_properties.tabColor = "FF0000"
        for h in (ws.oddHeader, ws.evenHeader, ws.firstHeader):
            h.center.text = "DRAFT. OPEN ITEMS REMAIN. DO NOT SIGN OR SEND."
    wb.save(path)


def flatten(src: Path, out: Path) -> Path:
    """Print form values onto the page. Without this, a filled form turns blank when PDFs are joined."""
    doc = pdfium.PdfDocument(str(src))
    doc.init_forms()
    for i in range(len(doc)):
        page = doc[i]
        if pdfium.raw.FPDFPage_Flatten(page, pdfium.raw.FLAT_PRINT) == pdfium.raw.FLATTEN_FAIL:
            raise DrawError(f"{src.name}: the form values could not be printed onto page {i + 1}. Print it to PDF first.")
        page.close()
    doc.save(str(out))
    doc.close()
    return out


RUNS = {"/JavaScript", "/Launch", "/SubmitForm", "/ImportData", "/GoToR", "/GoToE", "/RichMediaExecute"}


def quiet(page):
    """A paper from outside can carry a script. Take out what runs. What the page shows stays."""
    page.pop("/AA", None)
    for a in page.get("/Annots") or []:
        a = a.get_object()
        a.pop("/AA", None)
        act = a.get("/A")
        if act is not None and (act.get_object().get("/S") in RUNS or act.get_object().get("/Next") is not None):
            a.pop("/A")
    return page


def merge(path: Path, parts: list[tuple[str, Path]]):
    """One PDF with a bookmark per document. Refuses anything it cannot include."""
    out = PdfWriter()
    with tempfile.TemporaryDirectory() as tmp:
        for i, (title, src) in enumerate(parts):
            if src.suffix.lower() in (".jpg", ".jpeg", ".png"):
                img = Image(str(src)); k = min(7 * inch / img.imageWidth, 9.4 * inch / img.imageHeight)
                img.drawWidth, img.drawHeight = img.imageWidth * k, img.imageHeight * k
                page = Path(tmp, f"{i}.pdf"); SimpleDocTemplate(str(page), pagesize=letter, topMargin=36, bottomMargin=36).build([img]); src = page
            elif src.suffix.lower() != ".pdf":
                raise DrawError(f"{src.name}: only PDF, JPG and PNG can go in the package. Save it as PDF.")
            try:
                reader = PdfReader(str(src))
                if reader.trailer["/Root"].get("/AcroForm") is not None:
                    reader = PdfReader(flatten(src, Path(tmp, f"flat{i}.pdf")))
                pages = list(reader.pages)
            except Exception as exc:
                raise DrawError(f"{src.name}: this PDF cannot be opened ({type(exc).__name__}).") from None
            start = len(out.pages)
            for p in pages:
                out.add_page(quiet(p))
            out.add_outline_item(title=title, page_number=start)
    with open(path, "wb") as fh:
        out.write(fh)
    return len(out.pages)
