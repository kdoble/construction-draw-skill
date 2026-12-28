"""Owner review outputs. No network or mail client."""
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from documents import merge, recalc_check
from engine import DrawError, cents, money
from evidence import sha
from rehab import key


def metrics(job):
    return [
        ("Revised budget", job.cap), ("Prior reimbursements", job.prior),
        ("Current request", job.total), ("Payments to date", job.paid),
        ("Closing advance", job.advance), ("Total drawn", job.drawn),
        ("Undrawn budget", job.cap-job.drawn), ("PO commitments including paid", job.orders),
        ("Budget less recorded POs", job.cap-job.orders), ("Pending payments, net", job.net),
        ("Cash before transfer", job.cash), ("Estimated cash after transfer", job.after),
        ("Additional fees outside POs", job.fees), ("Projected cash with net offsets", job.net_left),
        ("Cash less undrawn budget", job.gap), ("Uncleared on register", job.uncleared),
        ("Gross pending before offsets", job.pending), ("Cash before offsets", job.left),
        ("Uncommitted before offsets", job.cap-job.paid-job.pending)
    ]


def workbook(job, path):
    wb = Workbook()
    summary = wb.active
    summary.title = "Reconciliation"
    summary.append([f"{job.config['name']} | Request {job.n}", "USD"])
    payments = wb.create_sheet("Payments")
    payments.append(["Line","Date","Vendor","Payment","Invoice","Code","Amount"])
    for row in job.lines:
        payments.append([*row[:-1], row[-1]/100])
    budget = wb.create_sheet("Budget")
    budget.append(["Code","Budget","Committed","Prior paid","Current","Paid to date","Uncommitted"])
    for name in job.config["budget"]:
        k, i = key(name), budget.max_row+1
        budget.append([name, job.budget[k]/100, job.committed[k]/100,
                       (job.spent[k]-job.requests[k])/100, job.requests[k]/100, f"=D{i}+E{i}", f"=B{i}-C{i}"])
    allocations = wb.create_sheet("Installments")
    allocations.append(["Vendor","Invoice","Face","Prior","Current","Open"])
    for k, value in job.invoices.items():
        i = allocations.max_row+1
        allocations.append([*job.displays[k], job.faces[k]/100 if k in job.faces else None,
                            job.history[k]/100,value/100,f"=C{i}-D{i}-E{i}" if k in job.faces else None])
    evidence = wb.create_sheet("Evidence")
    bank = wb.create_sheet("Payment tie-out")
    bank.append(["Reference","Bank payee","Date","Status","Requested","Bank amount"])
    for row in job.bank_rows:
        bank.append(row)
    if not job.bank_rows:
        bank.append(["","","","No independent bank extract supplied"])
    evidence.append(["Document","Status","SHA256"])
    for row in job.index:
        evidence.append(row)
    issues = wb.create_sheet("Review")
    issues.append(["Resolve before approval"])
    for item in job.issues:
        issues.append([item])
    end = budget.max_row
    formulas = {2:f"=SUM(Budget!B2:B{end})",3:f"=SUM(Budget!D2:D{end})",
                4:f"=SUM(Payments!G2:G{payments.max_row})",5:"=B3+B4",7:"=B5+B6",8:"=B2-B7",
                9:f"=SUM(Budget!C2:C{end})",10:"=B2-B9",11:"=B9-B5",13:"=B12-B4",
                15:"=B13-B11-B14",16:"=B13-B8",19:"=B13-B18-B14",20:"=B2-B5-B18"}
    expected = {}
    for i, (label, value) in enumerate(metrics(job), 2):
        summary.append([label, f"=ROUND({formulas[i][1:]},2)" if i in formulas else value/100])
        expected[(summary.title,f"B{i}")] = value
    for ws, widths, first in [(summary,[58,22],2),(payments,[12,16,33,16,20,34,19],7),
                              (budget,[36,19,19,19,19,19,19],2),(allocations,[32,20,18,18,18,18],3),
                              (bank,[18,38,18,54,18,18],5),(evidence,[48,38,76],4),(issues,[110],2)]:
        ws.freeze_panes = "B2"
        ws.sheet_view.showGridLines = False
        for j, width in enumerate(widths,1):
            ws.column_dimensions[get_column_letter(j)].width = width
        for row in ws:
            ws.row_dimensions[row[0].row].height = 34
            for cell in row:
                header = cell.row == 1
                numeric = not header and cell.column >= first
                if isinstance(cell.value, str) and not numeric:
                    cell.data_type = "s"
                if numeric:
                    cell.number_format = '#,##0.00;(#,##0.00);0.00'
                cell.font = Font(name="Calibri",bold=header,color="FFFFFF" if header else
                                 "154CB5" if numeric and cell.data_type != "f" else "113247")
                cell.alignment = Alignment(wrap_text=True,vertical="center")
                cell.fill = PatternFill("solid",fgColor="124752" if header else "EAF3F4" if cell.row%2==0 else "FFFFFF")
    wb.save(path)
    result = recalc_check(path, expected)
    if not result.startswith("CHECKED:"):
        issues.append([result])
        wb.save(path)
    return result


def usd(value):
    return f"(${money(-value)})" if value < 0 else f"${money(value)}"


def request(job, path, status):
    styles = getSampleStyleSheet()
    def para(s, style="BodyText"):
        return Paragraph(escape(str(s)), styles[style])
    def table(rows, widths):
        data = [[para(x,"Normal") for x in row] for row in rows]
        t = Table(data,colWidths=widths,repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#B7DADA")),
                               ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F0F6F6")]),
                               ("VALIGN",(0,0),(-1,-1),"TOP"),("TOPPADDING",(0,0),(-1,-1),5),
                               ("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        return t
    def footer(canvas, doc):
        canvas.setFont("Helvetica-Bold",9)
        canvas.drawString(36,23,f"{status}   /   Internal reimbursement   /   {job.asof}   /   {doc.page}")
    flow = [para(job.config["name"],"Heading1"),para(f"{status} | Internal rehab request {job.n}","Heading2"),
            para(f"Requested transfer {usd(job.total)} for {len(job.lines)} lines across {len(job.checks)} payments. No funds have been moved by this report."),
            Spacer(1,12), table([("Account reconciliation","Amount")]+[(k,usd(v)) for k,v in metrics(job)],[365,145]),
            para(f"{len(job.issues)} items require resolution. Matched documents follow the register. Inspect every page before approval."),
            para("Payments","Heading2"),
            table([("Date","Vendor","Reference","Invoice","Amount")]+[
                (d,v,r,i,usd(a)) for _,d,v,r,i,_,a in job.lines],[78,150,77,103,102])]
    if job.issues:
        flow.append(para("Open items","Heading2"))
        flow.extend(para(item) for item in job.issues)
    if job.schedule:
        flow.extend([para("Outstanding commitments","Heading2"),
                     table([("Item","Amount")]+[(r["item"],usd(cents(r["amount"]))) for r in job.schedule],[355,155])])
    flow.extend([para("Document index","Heading2"),
                 table([("Expected document","Check")]+[(t,s) for t,s,_ in job.index],[308,202])])
    SimpleDocTemplate(str(path),pagesize=letter,leftMargin=40,rightMargin=40,topMargin=36,bottomMargin=44).build(
        flow,onFirstPage=footer,onLaterPages=footer)


def write(job, folder):
    book = folder / "Reconciliation.xlsx"
    checked = workbook(job, book)
    if not checked.startswith("CHECKED:"):
        job.issues.append(checked)
    status = "DRAFT" if job.issues else "FOR REVIEW"
    book.rename(folder / f"{status} - Reconciliation.xlsx")
    summary = folder / f"{status} - Request.pdf"
    request(job, summary, status)
    included = [x for x in job.index if x[1] in ("Matched", "Visually confirmed")]
    for (title, src), (expected, _, digest) in zip(job.attachments, included, strict=True):
        if title != expected:
            raise DrawError("Evidence order changed")
        if sha(src) != digest:
            raise DrawError(f"{title} changed during assembly")
    merge(folder / f"{status} - Package.pdf", [("Request and evidence index",summary),*job.attachments])
    intro = (f"HOLD. Resolve {len(job.issues)} open items before requesting approval." if job.issues else
             "Please approve the following transfer from the rehab account.")
    body = (f"Subject: {status} | {job.config['name']} | Rehab request {job.n} | {usd(job.total)}\n\n"
            f"{intro}\n\nThe proposed reimbursement is {usd(job.total)} for {len(job.lines)} lines "
            f"across {len(job.checks)} payments through {job.asof}. The register shows {usd(job.uncleared)} uncleared.\n\n"
            f"Cash would move from {usd(job.cash)} to {usd(job.after)}. After {usd(job.pending)} of gross "
            f"commitments and {usd(job.fees)} of additional fees, projected cash is {usd(job.left)}. "
            f"With net commitments of {usd(job.net)}, projected cash is {usd(job.net_left)}.\n\n"
            f"The revised budget is {usd(job.cap)}. Draws including the {usd(job.advance)} closing advance "
            f"would total {usd(job.drawn)}. Uncommitted budget before offsets is {usd(job.cap-job.paid-job.pending)}. "
            f"Cash less undrawn budget is {usd(job.gap)}.\n\n"
            f"The package includes {len(job.attachments)} of {len(job.index)} expected supporting documents. "
            "See the reconciliation workbook and request for details.\n")
    (folder / "Approval email draft.txt").write_text(body,encoding="utf-8")
    (folder / "Review.txt").write_text("\n".join(dict.fromkeys([status,checked,*job.issues])),encoding="utf-8")
