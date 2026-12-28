"""Borrower-only intake and a separate, allowlisted lender delivery."""
from pathlib import Path
import json
import re
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from openpyxl import load_workbook
from pypdf import PdfReader, PdfWriter

import documents as D
from engine import DrawError, money
from evidence import sha


def intake(job):
    lines = [f"PRIVATE REVIEW | {job.project['name']} | {job.n}", job.report(), "",
             "Check against the lender's instructions. A file on hand is not approval."]
    if job.reserve:
        r = job.reserve
        lines += ["Reserve agreement, eligible items, opening statement, prior requests, deposits and interest.",
                  f"Available {money(r.available)} less requested {money(r.total)} leaves {money(r.closing)}.",
                  f"Statement: {job.data.get('lender_balance_file') or 'MISSING'}",
                  f"Off-schedule costs this request: {money(r.off_list)}."]
    elif job.main is job.app:
        lines += ["Contract, schedule of values, retainage, stored goods, approved changes and prior certificates."]
    else:
        lines += ["Loan, budget, retainage, change approvals, prior funding, inspections and equity evidence.",
                  f"Funding remaining {money(job.main.sources_left)} | Undrawn budget {money(job.main.balance_to_fund)}."]
    if job.history:
        prior = job.history[-1]
        last = prior['total'] + prior.get('carried', 0)
        lines.append(f"Prior request {money(last)} | Current {money(job.total)} | Change {money(job.total-last)}.")
    else:
        lines.append("No prior closed request in this run. Confirm starting balances.")
    lines += ["", "INVOICE EVIDENCE"]
    for row in job.files.rows:
        pay = row.get("payment") or {}
        lines.append(f"{row.get('vendor')} | {row.get('invoice') or 'no invoice ID'} | {money(row['cents'])}")
        if row.get("advance"):
            lines.append(f"  Advance: {len(row.get('bids', []))} bid records. Compare scope and terms.")
        for label, name in (("invoice", row.get("file")), ("payment", pay.get("file")), ("photo", row.get("photo"))):
            status = "RECEIVED" if name in job.files.hashes else "MISSING" if name else "CHECK REQUIREMENT"
            lines.append(f"  {status} | {label} | {name or 'not supplied'}")
        lines.append(f"  Payment reference: {pay.get('ref') or 'not supplied'}")
    lines += ["", "DOCUMENTS AND FORMS"]
    lines += [" | ".join(map(str, row)) for row in job.checklist]
    for title, path in job.attach:
        lines.append(f"RECEIVED | {title} | {path.name}")
    for form in job.project.get("lender_forms") or []:
        name = "lender_" + Path(form["form"]).name
        lines.append(("FILLED" if name in job.lender_filled else "MISSING") + " | " + name)
    if not job.project.get("lender_forms"):
        lines.append("CHECK REQUIREMENT | Confirm whether a separate lender template is required.")
    lines += ["", "BEFORE SUBMISSION", *job.signers(),
              "Check each amount, approval, waiver type, date, signature and attachment. Confirm any calendar limits.",
              "A REVIEW still needs a decision. Resolve every STOP before delivery."]
    return "\n".join(lines)


def print_schedule(book, tmp):
    office = D.office_app()
    if not office:
        raise DrawError("Install LibreOffice to include lender worksheets in the combined PDF. The original build is unchanged.")
    if book.suffix.lower() != ".xlsx":
        raise DrawError("Automatic print delivery requires a macro-free .xlsx. Review and obtain a safe print copy.")
    try:
        subprocess.run([office, "-env:UserInstallation=" + (tmp / "profile").as_uri(), "--headless",
                        "--convert-to", "pdf", "--outdir", str(tmp), str(book)],
                       capture_output=True, timeout=120, check=True)
        pdf = tmp / (book.stem + ".pdf")
        pages = PdfReader(str(pdf)).pages
        if not pages or any(not (p.extract_text() or "").strip() or re.search(r"#{3,}|#(?:REF!|VALUE!|DIV/0!|NAME\?|N/A|NUM!|NULL!)", p.extract_text()) for p in pages):
            raise DrawError(f"{book.name}: blank print page, formula error or clipped number. Check print areas and widths.")
        return pdf
    except (OSError, subprocess.SubprocessError) as e:
        raise DrawError(f"Cannot print {book.name} with LibreOffice. No delivery prepared.") from e


def delivery(job):
    if not job.ok:
        raise DrawError("A draft cannot be packaged for delivery. Resolve the STOP items.")
    job.was_built()
    out = job.dir / "out"
    slug = f"draw_{job.n:02d}"
    name = slug + "_package.pdf"
    books = [n for n in job.lender_filled if not n.lower().endswith(".pdf")]
    selected = [name, slug + ".xlsx", *books]
    manifest = json.loads((out / ".build.json").read_text(encoding="utf-8"))
    if not all(n in manifest["outputs"] and not (out/n).is_symlink() for n in selected):
        raise DrawError("Missing or redirected output. Rebuild and check the package.")
    with tempfile.TemporaryDirectory(dir=job.dir) as t:
        tmp = Path(t)
        folder = tmp / "Lender"
        folder.mkdir()
        for filename in selected[1:]:
            shutil.copyfile(out / filename, folder / filename)
        if books:
            writer = PdfWriter()
            writer.append(str(out / name))
            for filename in books:
                path = folder / filename
                if path.suffix.lower() == ".xlsx":
                    D.no_errors(load_workbook(path, data_only=True))
                pdf = print_schedule(path, tmp)
                writer.append(str(pdf), outline_item="Lender schedule: " + filename)
            writer.write(str(folder / name))
        else:
            shutil.copyfile(out / name, folder / name)
        pages = len(PdfReader(str(folder / name)).pages)
        if not pages:
            raise DrawError("Empty package")
        checks = {n: sha(folder / n) for n in selected}
        archive = tmp / "Lender.zip"
        with ZipFile(archive, "x", compression=8) as z:
            for n in selected:
                z.write(folder / n, n)
        with ZipFile(archive) as z:
            if z.testzip() or z.namelist() != selected:
                raise DrawError("Delivery archive failed verification")
        job.was_built()
        target = Path(tempfile.mkdtemp(prefix="delivery_", dir=job.dir))
        (target / "files.json").write_text(json.dumps({"files": checks, "build": sha(out / ".build.json")}, indent=2), encoding="utf-8")
        archive.rename(target / archive.name)
        folder.rename(target / folder.name)
    return (f"Prepared {target} | {pages} PDF pages | {len(books)} lender workbook(s) printed.\n"
            "Review the PDF, signatures and print areas. Lender/ and Lender.zip contain the same files. Nothing was sent.")
