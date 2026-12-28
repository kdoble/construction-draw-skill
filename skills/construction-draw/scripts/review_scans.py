"""One human review session. Decisions are receipts, never reusable approval inputs."""
from datetime import datetime, timezone
import json
import secrets
import sys

from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
import pypdfium2 as pdfium

from engine import DrawError, money
from evidence import sha


def preview(path, output):
    """Raster pages keep active content out of the review copy."""
    code = f"{secrets.randbelow(1000000):06d}"
    with pdfium.PdfDocument(path) as doc:
        pdf = Canvas(str(output))
        for i, page in enumerate(doc, 1):
            w, h = page.get_size()
            scale = min(2.5, 3000/max(w,h))
            bitmap = page.render(scale=scale)
            try:
                pdf.setPageSize((max(w,430), h+36))
                pdf.drawImage(ImageReader(bitmap.to_pil().convert("RGB")),0,36,w,h)
                suffix = f"    Review code {code}" if i == len(doc) else ""
                pdf.drawString(12,12,f"PRIVATE REVIEW    Page {i} of {len(doc)}{suffix}")
                pdf.showPage()
            finally:
                bitmap.close()
                page.close()
        pdf.save()
    return code


def verify(job):
    if job.input_hashes != [sha(p) for p in job.input_files]:
        raise DrawError("Financial inputs changed. Start a fresh review.")
    if sha(job.review_log) != job.log_hash:
        raise DrawError("Decision record changed. Start a fresh review.")
    for title, path in job.attachments:
        if path.is_symlink() or sha(path) != job.review_hashes[title]:
            raise DrawError("Evidence changed. Start a fresh review.")


def interactive(job):
    if not sys.stdin.isatty():
        raise DrawError("Run review-scans at an interactive terminal. No piped approvals.")
    print("The person reviewing each page must enter the decision. This never submits or pays.")
    run(job, input)


def run(job, ask):
    d = job.discovery
    if len(d.decisions) != len(job.index):
        raise DrawError("Duplicate document labels. Resolve before review.")
    reviewer = ask("Reviewer name (required): ").strip()
    if not reviewer or not reviewer.isprintable():
        raise DrawError("Reviewer name required")
    job.review_log = d.folder/"Scan decisions.jsonl"
    selected = dict(job.attachments)
    used = {digest for _,status,digest in job.index if status == "Matched"}
    with job.review_log.open("x", encoding="utf-8") as log:
        for i,(title,status,_) in enumerate(job.index):
            item = d.decisions[title]
            if status != "Scan needs visual verification" or not item["cents"] or item["candidates"]:
                continue
            for num, signal in enumerate(item["ocr"],1):
                digest = signal["sha256"]
                if (signal["conflict"] or digest in used or
                        item["pinned"] not in (None, [digest])):
                    continue
                path = d.docs[digest][0]
                if path.is_symlink() or sha(path) != digest:
                    raise DrawError("Candidate changed. Restart discovery.")
                pdf = d.folder/f"Inspect-{i+1}-{num}.pdf"
                code = preview(path, pdf)
                vendor = next((line[2] for line in job.lines if title == "Payment "+line[3]),item["vendor"])
                print(f"\n{job.config['name']!r} / Draw {job.n} / {title!r} / {vendor!r} / {money(item['cents'])}")
                print("Open", pdf)
                print("Verify all pages, property, vendor, ID, amount, date, and clearance where relevant.")
                answer = ask("Enter CONFIRM and the last page code, REJECT, or Enter to defer: ").strip()
                decision = {"CONFIRM "+code:"confirmed", "REJECT":"rejected", "":"deferred"}.get(answer)
                if decision is None:
                    raise DrawError("Unrecognized decision or incorrect review code. No package built.")
                if sha(path) != digest:
                    raise DrawError("Evidence changed while reviewing")
                event = dict(reviewer=reviewer, utc=datetime.now(timezone.utc).isoformat(),
                             project=job.config["name"], draw=job.n, title=title,
                             vendor=vendor, reference=item["reference"], cents=item["cents"],
                             inputs=job.input_hashes, sha256=digest, decision=decision)
                log.write(json.dumps(event)+"\n")
                log.flush()
                if decision == "confirmed":
                    selected[title] = path
                    used.add(digest)
                    job.index[i] = (title,"Visually confirmed",digest)
                    job.issues.remove(f"{title}: {status}")
                    break
    job.attachments = [(title,selected[title]) for title,_,_ in job.index if title in selected]
    job.review_hashes = {title:digest for title,_,digest in job.index if title in selected}
    job.log_hash = sha(job.review_log)
    verify(job)
