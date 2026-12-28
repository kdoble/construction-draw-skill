"""Private funding register. No payments, signatures or lender delivery."""
import argparse
import re
import sys
from pathlib import Path

from engine import DrawError, cents, day, load, money, today


def fields(data, allowed):
    if not isinstance(data, dict) or set(data) - set(allowed.split()):
        raise DrawError(f"Expected an object with only these fields: {allowed}")


def label(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 240 or not text.isprintable():
        raise DrawError("Use 1 to 240 printable characters for each reason, reference and payee")
    return text.strip()


def read_register(root, kind, records):
    path = root / "funding.json"
    data = load(path) if path.exists() else {}
    if not isinstance(data, dict) or data.keys() - {str(h["number"]) for h in records}:
        raise DrawError("funding.json must be keyed by closed draw number, like 1 or 2")
    refs, rows = set(), {}
    for h in records:
        n = h["number"]
        request = h["loan" if kind == "construction" else "total"]
        if str(n) not in data:
            rows[n] = dict(request=request, status="Untracked" if request else "No funding due")
            continue
        x = data[str(n)]
        fields(x, "submitted approved_on approved receipts reason owner_reference withheld")
        if request <= 0:
            raise DrawError(f"Draw {n} has no positive funding request")
        submitted = day(x.get("submitted"), "submitted")
        if not day(h["period_to"], "period_to") <= submitted <= today():
            raise DrawError(f"Draw {n}: submission must be between period end and today")
        approved = decision = None
        if "approved" in x or "approved_on" in x:
            approved = cents(x.get("approved"), "approved")
            decision = day(x.get("approved_on"), "approved_on")
            if not submitted <= decision <= today() or not 0 <= approved <= request:
                raise DrawError(f"Draw {n}: check approval date or amount against request")
        payments = []
        if not isinstance(x.get("receipts", []), list):
            raise DrawError("receipts must be a list")
        for p in x.get("receipts", []):
            fields(p, "date amount reference direct_to")
            when, amount = day(p.get("date"), "receipt date"), cents(p.get("amount"))
            ref = label(p.get("reference"))
            key = re.sub(r"[\W_]", "", ref.casefold())
            if not key or key in refs:
                raise DrawError(f"Duplicate or invalid funding reference: {ref}")
            refs.add(key)
            if not decision or not decision <= when <= today() or amount <= 0:
                raise DrawError(f"Draw {n}: confirm approval, receipt date and positive amount")
            payments.append((when, amount, ref, label(p["direct_to"]) if "direct_to" in p else ""))
        payments.sort()
        received = sum(p[1] for p in payments)
        direct = sum(p[1] for p in payments if p[3])
        if received > (approved or 0):
            raise DrawError(f"Draw {n}: receipts exceed approval")
        reason = label(x["reason"]) if "reason" in x else ""
        gap = request - received
        if gap and not reason:
            raise DrawError(f"Draw {n}: record a reason for the open {money(gap)}")
        owner = label(x["owner_reference"]) if "owner_reference" in x else ""
        if owner and (kind != "construction" or not gap or approved != received):
            raise DrawError("Owner coverage requires a settled short construction loan payment")
        withheld = x.get("withheld", {})
        if not isinstance(withheld, dict) or ("withheld" in x and kind != "reserve"):
            raise DrawError("withheld is a reserve allocation by closed cost line")
        limits = {str(i): c["cents"] for i, c in enumerate(h["costs"], 1)}
        cuts = {k: cents(v) for k, v in withheld.items()}
        if any(not 0 < v <= limits.get(k, 0) for k, v in cuts.items()) or (cuts and sum(cuts.values()) != gap):
            raise DrawError(f"Draw {n}: withheld must allocate exactly {money(gap)} to valid lines")
        status = ("Funded" if not gap else "Awaiting approval" if approved is None else
                  "Owner covered" if owner else "Short approval" if approved == received else
                  "Part paid" if received else "Awaiting funds")
        rows[n] = dict(request=request, submitted=submitted, decision=decision, approved=approved,
                       payments=payments, received=received, direct=direct, gap=gap, reason=reason,
                       owner=owner, cuts=cuts, status=status)
    return rows


def cutoff(row, limit):
    if row.get("submitted") and max(row["submitted"], row["decision"] or row["submitted"],
                                    *(p[0] for p in row["payments"])) > limit:
        raise DrawError(f"Funding activity after {limit} cannot be rolled into this draw. Reconcile the dates.")


def reconcile(rows, last, data):
    """Tie a following construction request to the prior lender disbursement."""
    row = rows.get(last["number"], {})
    if "received" not in row:
        return
    if "period_to" in data:
        cutoff(row, rows.get(last["number"] + 1, {}).get("submitted") or day(data["period_to"], "period_to"))
    short = data.get("last_draw_paid") or {}
    if short and cents(short.get("loan_paid")) != row["received"]:
        raise DrawError("last_draw_paid.loan_paid disagrees with funding receipts")
    if row["gap"]:
        if row["approved"] != row["received"]:
            raise DrawError("Prior approval or payment still pending. Reconcile before rolling it forward.")
        if not short or short.get("ask_again") is not (not bool(row["owner"])):
            raise DrawError("Reconcile last_draw_paid: explicitly ask_again or document owner_reference and set ask_again false")
        if not row["owner"] and last["number"] + 1 in rows:
            row["status"] = f"Reasked in {last['number'] + 1}"
            row["reasked"] = True


def report(root, target):
    from draw import Job
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    root = root.resolve()
    numbers = [int(p.parent.name) for p in root.glob("draws/*/closed.json") if p.parent.name.isdigit()]
    if not numbers:
        raise DrawError("No closed draws to report")
    job = Job(root, max(numbers), report_only=True)
    rows = job.funding
    book = Workbook()
    summary = book.active
    summary.title = "Funding"
    detail = book.create_sheet("Receipts")
    summary.append(["Draw", "Status", "Submitted", "Requested", "Approved on", "Approved",
                    "Cash in", "Direct paid", "Approved unpaid", "Unapproved", "Request less paid",
                    "First paid", "Last paid", "Days to first", "Days to full", "Days open", "Reason", "Owner reference", "Open to resolve"])
    detail.append(["Draw", "Date", "Amount", "Reference", "Direct payee"])
    for n, r in rows.items():
        line = [n, r["status"]]
        if "received" in r:
            payments, start, approved = r["payments"], r["submitted"], r["approved"]
            first = payments[0][0] if payments else None
            last = payments[-1][0] if payments else None
            line.extend([start, r["request"], r["decision"], approved, r["received"] - r["direct"],
                         r["direct"], approved - r["received"] if approved is not None else None,
                         r["request"] - approved if approved is not None else None, r["gap"], first, last,
                         (first-start).days if first else None, (last-start).days if not r["gap"] else None,
                         (today()-start).days if r["gap"] and not r["owner"] and not r.get("reasked") else None,
                         r["reason"], r["owner"], 0 if r["owner"] or r.get("reasked") else r["gap"]])
            for payment in payments:
                detail.append([n, *payment])
        else:
            line.extend([None, r["request"]])
        summary.append(line)
    for sheet, amounts in [(summary, {4, 6, 7, 8, 9, 10, 11, 19}), (detail, {3})]:
        sheet.insert_rows(1)
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=sheet.max_column)
        sheet["A1"] = f"INTERNAL   |   {job.project['name']}   |   {today()}   |   {sheet.title}"
        sheet.freeze_panes = "C3"
        sheet.auto_filter.ref = f"A2:{get_column_letter(sheet.max_column)}{sheet.max_row}"
        sheet.sheet_view.showGridLines = False
        for i, cells in enumerate(sheet.rows, 1):
            sheet.row_dimensions[i].height = 30 if i <= 2 else 40
            for j, cell in enumerate(cells, 1):
                if i == 2:
                    sheet.column_dimensions[cell.column_letter].width = 48 if j >= 17 or (sheet == detail and j >= 4) else 20
                if i > 2 and j in amounts and cell.value is not None:
                    cell.value /= 100
                    cell.number_format = '"$"#,##0.00;("$"#,##0.00);"$0.00"'
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                cell.font = Font(name="Calibri", bold=i <= 2, color="FFFFFF" if i <= 2 else "133148")
                color = "15364D" if i == 1 else "136F70" if i == 2 else "EFF6F8" if i % 2 else "FFFFFF"
                if sheet == summary and i > 2 and j == 11 and cell.value:
                    color = "FFE4B5"
                cell.fill = PatternFill("solid", fgColor=color)
    if target.suffix.lower() != ".xlsx" or root / "draws" in target.resolve().parents:
        raise DrawError("Save a new private .xlsx outside draws")
    with target.open("xb") as stream:
        book.save(stream)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        for n, row in report(args.project.resolve(), args.output).items():
            print(f"Draw {n}: {row['status']}", money(row["gap"]) if "gap" in row else "", row.get("reason", ""))
    except (DrawError, OSError) as exc:
        sys.exit(f"Funding report stopped: {exc}")
