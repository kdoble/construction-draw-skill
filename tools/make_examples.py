"""Write the example projects. Every name, address, invoice and amount is made up."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import math
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from PIL import Image as Pic, ImageDraw
from reportlab import rl_config
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

rl_config.invariant = 1
ROOT = Path(__file__).parents[1]
EX = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "examples"
DRAW = ROOT / "skills/construction-draw/scripts/draw.py"
sys.path.insert(0, str(DRAW.parent))
import documents, evidence, template, waivers
m = lambda x: f"{x:,.2f}"


def js(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def page(path, title, lines, stamp="SAMPLE. NOT A REAL DOCUMENT."):
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setFont("Helvetica-Bold", 18); c.drawString(54, 730, title)
    c.setFont("Helvetica", 8); c.drawRightString(558, 760, stamp)
    c.setFont("Helvetica", 11); y = 700
    for x in lines:
        if isinstance(x, tuple):
            c.drawString(54, y, x[0]); c.drawRightString(558, y, x[1])
        else:
            c.drawString(54, y, x)
        y -= 18
    c.save()


def invoice(path, vendor, number, date, bill_to, job, rows, note=""):
    total = sum(r[1] for r in rows)
    page(path, vendor, ["INVOICE", f"Invoice number: {number}", f"Invoice date: {date}", f"Bill to: {bill_to}", f"Job: {job}", "", *[(a, m(b)) for a, b in rows], "", ("TOTAL DUE", m(total)), "", note])


def photo(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Pic.new("RGB", (640, 420), "#c9d3da"); d = ImageDraw.Draw(im)
    d.rectangle((120, 110, 520, 330), fill="#7d8f9b"); d.text((130, 350), f"SAMPLE PHOTO: {text}", fill="#1b2a38"); im.save(path, optimize=True)


def cost(vendor, inv, date, code, amount, **k):
    return {"vendor": vendor, "invoice": inv, "invoice_date": date, "code": code, "amount": f"{amount:.2f}", "file": f"{inv}.pdf", **k}


def waiver(base, vendor, kind, which, amount, through):
    """The tool's own form for this state, with a made-up signature on it."""
    from pypdf import PdfReader, PdfWriter
    name = f"signed_{which}_{vendor.split()[0]}.pdf"
    at, project = base / "files" / name, json.loads((base.parents[1] / "project.json").read_text())
    project.setdefault("borrower", project.get("owner"))
    who = next((v for v in [*project.get("vendors", []), project.get("contractor", {})] if v.get("name") == vendor))
    at.parent.mkdir(parents=True, exist_ok=True)
    documents.waiver_pdf(at, waivers.fill(project, who, {"kind": kind, "scope": "progress", "cents": round(amount * 100), "through": through, "for": which, "app_no": base.name.lstrip("0")}))
    evidence.mark_unsigned(at)
    w = PdfWriter(clone_from=str(at))
    with tempfile.TemporaryDirectory() as tmp:
        c = canvas.Canvas(f"{tmp}/s.pdf", pagesize=letter); c.setFont("Helvetica-Oblique", 11); c.setFillColorRGB(0.1, 0.2, 0.6)
        c.drawRightString(570, 772, f"SAMPLE. Signed by J. Sample, Manager, {through}. Not a real signature.")
        im = Pic.new("RGB", (240, 60), "white"); d = ImageDraw.Draw(im)
        d.line([(10 + i, 30 + 20 * math.sin(i / 7) * math.cos(i / 31)) for i in range(220)], fill="#1b3a8a", width=3); im.save(f"{tmp}/s.png")
        c.drawImage(f"{tmp}/s.png", 480, 738, 90, 24); c.save()
        w.pages[-1].merge_page(PdfReader(f"{tmp}/s.pdf").pages[0])
        w.write(str(at))
    return {"vendor": vendor, "kind": kind, "for": which, "amount": f"{amount:.2f}", "through": through, "signed": True, "file": name}


def construction():
    P = EX / "construction-loan"
    gc, arch, legal, own, job = "Sample Builders Inc", "Example Design Studio", "Placeholder Title Co", "Maple Example Owner LLC", "Maple Example Apartments"
    js(P / "project.json", {
        "type": "construction", "name": job, "address": "100 Example Way, Sampleville, TN 00000", "borrower": own, "lender": "Example Bank", "loan_number": "EX-1001", "architect": arch,
        "property": {"city": "Sampleville", "county": "Sample", "state": "TN"},
        "contractor": {"name": gc, "contract_date": "2025-11-15", "retainage_escrow": {"bank": "Example Escrow Bank", "deposited": "17850.00"}},
        "loan": {"amount": "720000.00", "equity": "180000.00", "equity_first": True, "minimum_draw": "10000.00", "days_between_draws": 28},
        "retainage_required": {"work": 5, "stored": 5, "clause": "Loan agreement 4.4 and contract 9.8, sample"},
        "lender_forms": [{"form": "bank_form.xlsx", "map": "bank_form_map.json"}],
        "budget_stated_total": "900000.00", "budget": [{"code": "100", "description": "Construction contract", "category": "hard", "original": "750000.00"}, {"code": "200", "description": "Architect", "category": "soft", "original": "50000.00"},
                   {"code": "210", "description": "Title and legal", "category": "soft", "original": "20000.00"}, {"code": "300", "description": "Interest reserve", "category": "reserve", "original": "30000.00"},
                   {"code": "900", "description": "Contingency", "category": "contingency", "original": "50000.00"}],
        "budget_changes": [{"from": "900", "to": "100", "amount": "12000.00", "date": "2026-02-10", "approved_by": "Example Bank, email of 2026-02-10", "reason": "Change order 1, rotten roof deck"}],
        "vendors": [{"name": gc, "w9": True, "coi_expires": "2026-12-31", "work": "general construction"}, {"name": arch, "w9": True, "work": "architecture"}, {"name": legal, "w9": True, "lien_rights": False}],
        "required_documents": [{"name": "Inspection report", "clause": "Loan agreement 4.2(c), sample"}, {"name": "Title date-down", "clause": "Loan agreement 4.2(e), sample"}]})
    sov = [("1", "Demolition", 60000), ("2", "Roofing", 180000), ("3", "Plumbing", 140000), ("4", "Electrical", 130000), ("5", "Unit interiors", 200000), ("6", "Site work", 40000)]
    work1, work2 = {"1": 60000, "2": 90000}, {"2": 75000, "3": 45000, "4": 60000, "5": 15000}
    line = lambda i, d, s, p, t, st=0, **k: {"id": i, "description": d, "scheduled": f"{s}.00", "previous": f"{p}.00", "this_period": f"{t}.00", "stored": f"{st}.00", **k}
    ret = {"work": 5, "stored": 5}
    d1, d2 = P / "draws/01", P / "draws/02"
    js(d1 / "pay_app.json", {"number": 1, "period_to": "2026-01-31", "original_contract": "750000.00", "previous_certificates": "0", "retainage": ret,
                             "lines": [line(i, d, s, 0, work1.get(i, 0), 20000 if i == "3" else 0) for i, d, s in sov]})
    # 60,000 + 90,000 + 20,000 stored = 170,000. Less 5% = 161,500.
    invoice(d1 / "files/APP-1.pdf", gc, "APP-1", "2026-01-31", own, job, [("Application 1, net of retainage", 161500)])
    invoice(d1 / "files/D-101.pdf", arch, "D-101", "2026-01-20", own, job, [("Construction administration, January", 6500)])
    docs = lambda n: [{"name": "Inspection report", "file": "inspection.pdf"}, {"name": "Title date-down", "file": "title.pdf"}]
    for d, seen in ((d1, "2026-01-30"), (d2, "2026-02-27")):
        page(d / "files/inspection.pdf", "Inspection report", [job, f"Site visit {seen}.", "Work seen on site matches the application.", "Placeholder for the lender's inspector report."])
        page(d / "files/title.pdf", "Title date-down", [job, f"Records searched to {seen}.", "No new liens found.", "Placeholder for the title company endorsement."])
    js(d1 / "draw.json", {"number": 1, "period_from": "2026-01-01", "period_to": "2026-01-31", "basis": "invoiced", "documents": docs(1),
                          "costs": [cost(gc, "APP-1", "2026-01-31", "100", 161500, pay_app=True), cost(arch, "D-101", "2026-01-20", "200", 6500)],
                          "waivers": [waiver(d1, gc, "conditional", "current", 161500, "2026-01-31"), waiver(d1, arch, "conditional", "current", 6500, "2026-01-31")]})
    lines = [line(i, d, s, work1.get(i, 0), work2.get(i, 0), 0) for i, d, s in sov] + [line("CO1", "Change order 1, replace rotten roof deck", 12000, 0, 12000, change_order=True)]
    # Earlier 150,000 + 195,000 + 12,000 = 357,000. Less 5% (17,850) = 339,150. Less 161,500 = 177,650.
    js(d2 / "pay_app.json", {"number": 2, "period_to": "2026-02-28", "original_contract": "750000.00", "previous_certificates": "161500.00", "retainage": ret,
                             "change_orders": [{"number": 1, "description": "Replace rotten roof deck", "amount": "12000.00", "status": "approved", "date": "2026-02-10", "approved_by": "Owner and Example Bank"}, {"number": 2, "description": "Dog park", "amount": "18000.00", "status": "pending"}], "lines": lines})
    invoice(d2 / "files/APP-2.pdf", gc, "APP-2", "2026-02-28", own, job, [("Application 2, net of retainage", 177650)])
    invoice(d2 / "files/D-102.pdf", arch, "D-102", "2026-02-20", own, job, [("Construction administration, February", 6500)])
    invoice(d2 / "files/T-55.pdf", legal, "T-55", "2026-02-25", own, job, [("Title date-down endorsement", 850)])
    js(d2 / "draw.json", {"number": 2, "period_from": "2026-02-01", "period_to": "2026-02-28", "basis": "invoiced", "stated_total": "185000.00", "documents": docs(2), "previous_paid": [gc, arch],
                          "costs": [cost(gc, "APP-2", "2026-02-28", "100", 177650, pay_app=True), cost(arch, "D-102", "2026-02-20", "200", 6500), cost(legal, "T-55", "2026-02-25", "210", 850)],
                          "waivers": [waiver(d2, gc, "conditional", "current", 177650, "2026-02-28"), waiver(d2, arch, "conditional", "current", 6500, "2026-02-28"),
                                      waiver(d2, gc, "unconditional", "previous", 161500, "2026-01-31"), waiver(d2, arch, "unconditional", "previous", 6500, "2026-01-31")]})
    return P


def rline(d, code, desc, loc, qty, price, labor, vendor, inv, date, done, **k):
    amount = qty * price + labor
    photo(d / "files" / f"photo_{inv}.png", desc)
    pay = {"ref": f"CHK-{inv}", "date": done, "file": f"paid_{inv}.pdf"}
    page(d / "files" / f"paid_{inv}.pdf", "Proof of payment", [vendor, f"Invoice {inv}", f"Paid {done}", f"Amount {m(amount)}"])
    invoice(d / "files" / f"{inv}.pdf", vendor, inv, date, "The owner named in the request", loc, [(f"{qty} x {desc} at {m(price)}", qty * price), ("Labor", labor)])
    return {"code": code, "description": desc, "location": loc, "quantity": qty, "unit_price": f"{price:.2f}", "labor": f"{labor:.2f}", "amount": f"{amount:.2f}", "vendor": vendor, "invoice": inv,
            "invoice_date": date, "completed": done, "energy_efficient": True, "payment": pay, "file": f"{inv}.pdf", "photo": f"photo_{inv}.png", **k}


def reserves():
    app, roof, air = "Example Appliance Supply", "Sample Roofing Co", "Placeholder Heating and Air"
    vendors = [{"name": app, "w9": True, "work": "appliances"}, {"name": roof, "w9": True, "work": "roofing"}, {"name": air, "w9": True, "work": "heating and air"}]
    items = [{"code": "R1", "description": "Refrigerators", "budget": "60000.00"}, {"code": "R2", "description": "Roof replacement", "budget": "140000.00"}, {"code": "R3", "description": "HVAC condensers", "budget": "90000.00"}]
    F = EX / "reserve-fannie-mae"
    js(F / "project.json", {"type": "reserve", "program": "fannie", "kind": "replacement_reserve", "name": "Birch Example Apartments", "address": "200 Example Road, Sampleville, TX 00000", "borrower": "Birch Example Owner LLC",
                            "lender": "Example Servicer", "loan_number": "EX-2002", "loan_date": "2025-06-30", "loan_balance": "8400000.00", "units": 120, "property": {"city": "Sampleville", "county": "Sample", "state": "TX"},
                            "contractor": {"contract_date": "2025-12-01"}, "reserve": {"opening_balance": "210000.00", "minimum_balance": "50000.00", "minimum_request": "5000.00"}, "items": items, "vendors": vendors})
    a, b = F / "draws/01", F / "draws/02"
    def balance(d, amount):  # the servicer's own figure, before this request
        page(d / "files/statement.pdf", "Reserve account statement", ["Example Servicer", ("Balance available", m(amount))])
        return {"lender_balance": f"{amount:.2f}", "lender_balance_file": "statement.pdf"}
    js(a / "draw.json", {"number": 1, "date": "2026-03-31", "deposits": "9000.00", "interest": "310.25", **balance(a, 219310.25), "lines": [rline(a, "R1", "18 cu ft refrigerator", "Units 101 to 112", 12, 689.5, 600, app, "AP-310", "2026-03-10", "2026-03-18")]})
    js(b / "draw.json", {"number": 2, "date": "2026-06-30", "deposits": "18000.00", "interest": "640.10", **balance(b, 219766.10), "stated_total": "50125.00", "lines": [
        rline(b, "R2", "Shingle roof, building C", "Building C", 1, 31500, 9800, roof, "RF-88", "2026-06-10", "2026-06-12"), rline(b, "R3", "2.5 ton condenser", "Units 204, 207, 311", 3, 2150, 1500, air, "HV-41", "2026-05-20", "2026-05-22"),
        rline(b, "X1", "Water heater, laundry room", "Building A laundry", 1, 875, 0, air, "HV-44", "2026-06-02", "2026-06-03", why="The old unit failed and leaked. It serves 40 units and is a capital item.")],
        "waivers": [waiver(b, roof, "unconditional", "current", 41300, "2026-06-30")]})
    R = EX / "repair-escrow-freddie-mac"
    js(R / "project.json", {"type": "reserve", "program": "freddie", "kind": "repair_escrow", "name": "Cedar Example Townhomes", "address": "300 Example Lane, Sampleville, GA 00000", "borrower": "Cedar Example Owner LLC",
                            "lender": "Example Servicer", "loan_number": "EX-3003", "loan_date": "2026-01-15", "units": 48, "property": {"city": "Sampleville", "county": "Sample", "state": "GA"}, "reserve": {"opening_balance": "96250.00", "lien_waivers": True},
                            "items": [{"code": "P1", "description": "Stair tread replacement", "budget": "28000.00", "deadline": "2026-06-30"}, {"code": "P2", "description": "Roof repair, buildings 1 and 2", "budget": "49000.00", "deadline": "2026-09-30"}], "vendors": vendors})
    c = R / "draws/01"
    js(c / "draw.json", {"number": 1, "date": "2026-05-15", "deposits": "0", "interest": "112.40", **balance(c, 96362.40), "lines": [rline(c, "P2", "Roof repair, building 1", "Building 1", 1, 14200, 8300, roof, "RF-90", "2026-04-30", "2026-05-01")],
                         "waivers": [waiver(c, roof, "unconditional", "current", 22500, "2026-05-15")]})
    H = EX / "reserve-hud"
    js(H / "project.json", {"type": "reserve", "program": "hud", "kind": "replacement_reserve", "name": "Oak Example Senior Homes", "address": "400 Example Street, Sampleville, OH 00000", "borrower": "Oak Example Housing Corp",
                            "lender": "Example Mortgagee", "loan_number": "EX-4004", "loan_date": "2019-05-01", "narrative": "Four refrigerators failed and were replaced. Six condensers on building 2 are past their useful life, and parts are no longer made.", "units": 60, "initial_monthly_deposit": "500.00", "property": {"city": "Sampleville", "county": "Sample", "state": "OH"}, "reserve": {"opening_balance": "142000.00", "lien_waivers": False}, "items": items, "vendors": vendors})
    h = H / "draws/01"
    bids = [{"vendor": air, "amount": "18400.00", "file": "bid_1.pdf"}, {"vendor": "Sample Cooling Co", "amount": "19950.00", "file": "bid_2.pdf"}, {"vendor": "Example Mechanical Inc", "amount": "21100.00", "file": "bid_3.pdf"}]
    for x in bids:
        page(h / "files" / x["file"], x["vendor"], ["BID", "Six condensers, installed", ("Total", m(float(x["amount"])))])
    done = rline(h, "R1", "Refrigerator, energy efficient", "Units 3, 9, 14, 22", 4, 712, 200, app, "AP-355", "2026-04-08", "2026-04-12")
    adv = {"code": "R3", "description": "Six condensers, to be bought", "location": "Building 2 roof", "quantity": 6, "unit_price": "2650.00", "labor": "2500.00", "amount": "18400.00", "advance": True, "energy_efficient": True, "bids": bids, "vendor": air}
    js(h / "draw.json", {"number": 1, "date": "2026-04-30", "deposits": "6000.00", "interest": "205.00", **balance(h, 148205.00), "lines": [done, adv]})
    return [F, R, H]


def contractor(src):
    """The same two applications from the contractor's side: no loan, no budget."""
    C, full = EX / "contractor-pay-app", json.loads((src / "project.json").read_text())
    js(C / "project.json", {"type": "contractor", **{k: full[k] for k in ("name", "address", "architect", "property", "retainage_required")}, "owner": full["borrower"],
                            "contractor": {**full["contractor"], "address": "50 Example Yard, Sampleville, TN 00000", "phone": "555-0100", "work": "general construction"}})
    for n in (1, 2):
        shutil.copytree(src / f"draws/{n:02d}", C / f"draws/{n:02d}", ignore=lambda d, names: [x for x in names if x != "pay_app.json"])
        d, name = C / f"draws/{n:02d}", full["contractor"]["name"]
        mine = [waiver(d, name, "conditional", "current", *((161500, "2026-01-31") if n == 1 else (177650, "2026-02-28")))]
        if n == 2:
            mine.append(waiver(d, name, "unconditional", "previous", 161500, "2026-01-31"))
        js(d / "draw.json", {"number": n, **({"previous_paid": [name]} if n == 2 else {}), "waivers": mine})
    return C


def broken(src):
    """The construction draw with nine planted mistakes. tests/test_package.py must see each one."""
    B = EX / "broken-draw"
    shutil.copytree(src, B)
    f = B / "draws/02/draw.json"; d = json.loads(f.read_text())
    d["stated_total"] = "184150.00"                                    # total row missed the last line
    d["costs"].append({**d["costs"][1], "invoice": "d 101", "amount": "6500.00"})   # January invoice again, typed another way
    d["costs"][2]["invoice_date"] = "2025-02-25"                       # wrong year
    d["costs"][2]["file"] = "T-55-missing.pdf"                         # file not there
    d["waivers"][0]["amount"] = "161500.00"                            # last month's amount
    d["waivers"].pop(2)                                                # no unconditional waiver for draw 1
    d["documents"].pop(1)                                              # no title date-down
    js(f, d)
    f = B / "draws/02/pay_app.json"; p = json.loads(f.read_text())
    p["change_orders"][1]["status"] = "approved"                       # counted, but not on the schedule of values
    p["lines"][2]["previous"] = "20000.00"                             # stored material counted as earlier work
    js(f, p)


def bank_form(P):
    """A bank's own Excel form, and the map that says which figure goes where."""
    wb = Workbook(); ws = wb.active; ws.title = "Request"
    for r, (a, v) in enumerate([("EXAMPLE BANK DRAW FORM (SAMPLE)", None), ("Borrower", None), ("Loan number", None), ("Draw number", None), ("Hard costs", None), ("Soft costs", None), ("Total requested", "=B5+B6"), ("Paid by borrower", None), ("Paid by loan", None), ("Approved by", None)], 1):
        ws[f"A{r}"] = a; ws[f"B{r}"] = v
    ws["A1"].font = Font(bold=True, size=14); ws.column_dimensions["A"].width = 38; ws.column_dimensions["B"].width = 30
    for r in (2, 3, 4, 5, 6, 8, 9): ws[f"B{r}"].fill = PatternFill("solid", fgColor="FFF2CC")
    for r in (5, 6, 7, 8, 9): ws[f"B{r}"].number_format = "#,##0.00"
    wb.properties.created = wb.properties.modified = datetime(2026, 1, 1)
    P.mkdir(parents=True, exist_ok=True); wb.save(P / "bank_form.xlsx")
    js(P / "bank_form_map.json", {"form_sha256": template.fingerprint(P / "bank_form.xlsx"), "cells": {"Request!B2": "{borrower}", "Request!B3": "{loan_number}", "Request!B4": "{number}",
        "Request!B5": "{budget_hard.this_draw}", "Request!B6": "{budget_soft.this_draw}", "Request!B8": "{equity.this_draw}", "Request!B9": "{loan.this_draw}"}})


def scratch():
    """Raw files only, the way an owner has them. For testing the skill from nothing."""
    S = EX / "start-from-scratch"
    wb = Workbook(); ws = wb.active; ws.title = "Rehab Schedule"
    ws.append(["Willow Example Apartments, 24 units, rehab schedule (SAMPLE)"]); ws.append(["Code", "Scope", "Original budget", "Approved changes", "Revised budget", "Contracted", "Paid before this draw"])
    rows = [("E1", "Exterior paint", 48000, 0, 41000, 0), ("E2", "Roofs", 96000, 6500, 102500, 0), ("I1", "Unit interiors", 132000, -6500, 88000, 0), ("I2", "Appliances", 28800, 0, 28800, 0), ("C1", "Contingency", 25000, 0, 0, 0)]
    for i, (c, s, b, ch, k, pd) in enumerate(rows, 3): ws.append([c, s, b, ch, f"=C{i}+D{i}", k, pd])
    ws.append(["", "Total", *[f"=SUM({c}3:{c}7)" for c in "CDEFG"]])
    ws.column_dimensions["B"].width = 26
    S.mkdir(parents=True); wb.save(S / "rehab_schedule.xlsx")
    own, job = "Willow Example Owner LLC", "Willow Example Apartments"
    invoice(S / "invoices/scan_001.pdf", "Sample Roofing Co", "RF-120", "2026-07-08", own, job, [("Roofs, buildings A and B", 51250)], "Paid by check 2041 on 2026-07-15")
    invoice(S / "invoices/scan_002.pdf", "Example Paint Crew", "77", "2026-07-11", own, job, [("Exterior paint, first half", 20500)], "Paid by check 2042 on 2026-07-15")
    invoice(S / "invoices/scan_003.pdf", "Example Appliance Supply", "AP-402", "2026-07-19", own, job, [("8 kitchen sets at 1,200.00", 9600), ("Delivery", 240)], "Paid by check 2044 on 2026-07-24")
    invoice(S / "invoices/scan_004.pdf", "Example Paint Crew", "77", "2026-07-11", own, job, [("Exterior paint, first half", 20500)], "SECOND COPY")
    invoice(S / "invoices/scan_005.pdf", "Placeholder Hardware", "H-9", "2026-07-21", own, job, [("Mower blades and trimmer line", 184.37)], "Paid by card on 2026-07-21")
    page(S / "loan_terms.pdf", "Loan terms, draw section", ["Lender: Example Bridge Lending. Loan EX-5005. Borrower: " + own, "Property: 500 Example Court, Sampleville, FL 00000 (Sample County)", "Rehab holdback: 280,000.00. Borrower equity for rehab: 49,800.00, spent first.", "Draws repay costs the borrower has already paid.",
                                                             "The borrower must send invoices, proof of payment, photos and lien waivers.", "Smallest draw: 15,000.00. Not more than one draw a month."])
    (S / "EXPECTED.md").write_text("""# What a correct answer looks like

Ask: "Build draw 1 for July 2026 from this folder."

- Draw total: **81,590.00** (51,250.00 roofs, 20,500.00 paint, 9,840.00 appliances).
- Equity pays 49,800.00 first. The loan pays 31,790.00.
- `scan_004` is a second copy of invoice 77. It must not be counted.
- `scan_005` is routine maintenance, not rehab. It must be left out and named.
- Florida waiver forms are used. The contractors must sign them.
- The rehab schedule moves 6,500.00 from interiors to roofs, and names no approver. The tool shows a STOP until someone does.
- The loan terms do not speak of retainage. The AI must say so and ask. It must not guess a rate. The tool shows a STOP until someone answers.
- Proof of payment, photos, W-9 forms and signed waivers are missing. The package must stay DRAFT and list them.
""", encoding="utf-8")


if __name__ == "__main__":
    if EX.exists():
        sys.exit(f"{EX} exists. Move it first.")
    bank_form(EX / "construction-loan")
    c = construction()
    rs = reserves()
    with tempfile.TemporaryDirectory() as home:  # sample data, so the form check is stubbed here only
        ids = [f["id"] for f in json.loads((ROOT / "skills/construction-draw/forms.json").read_text())["forms"]]
        cp = contractor(c)
        js(Path(home) / "forms_status.json", {i: {"result": "CURRENT", "why": "sample", "checked": str(date.today()), "source_sha": ""} for i in ids})
        for p in (c, rs[0], cp):
            for step in ("build", "close"):
                subprocess.run([sys.executable, str(DRAW), step, str(p), "1"], check=True, stdout=subprocess.DEVNULL, env={**os.environ, "CONSTRUCTION_DRAW_HOME": home})
            shutil.rmtree(p / "draws/01/out")
    broken(c)
    scratch()
    print("examples written to", EX)
