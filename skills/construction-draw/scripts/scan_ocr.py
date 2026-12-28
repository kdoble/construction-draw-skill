"""Local OCR for review only. Use pipes, never write raw OCR or bank data into reports."""
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess

import pypdfium2 as pdfium
from PIL import ImageOps


def engine():
    exe = shutil.which("tesseract")
    if not exe and os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))/"Tesseract-OCR/tesseract.exe"
        if candidate.is_file():
            exe = str(candidate)
    return exe


def recognize(page, exe):
    w, h = page.get_size()
    if min(w,h) <= 0:
        raise ValueError("Invalid page")
    bitmap = page.render(scale=min(300/72, 3600/max(w,h)), grayscale=True)
    try:
        image = ImageOps.autocontrast(bitmap.to_pil().convert("L"))
        data = BytesIO()
        image.save(data, "PNG")
    finally:
        bitmap.close()
    result = subprocess.run([exe, "stdin", "stdout", "-l", "eng", "--psm", "11"],
                            input=data.getvalue(), capture_output=True, timeout=35, check=True,
                            env=dict(os.environ, OMP_THREAD_LIMIT="1"))
    return result.stdout.decode("utf-8", errors="replace").strip()


def substantial(image, area):
    left, bottom, right, top = image.get_bounds()
    width, height = image.get_px_size()
    return (abs((right-left)*(top-bottom)) >= area*0.05 or
            (max(width,height) >= 400 and min(width,height) >= 200))


def scan(path, reader, budget, detect_only=False):
    """Also inspect browser printouts with tiny native headers over check images."""
    results, pages, errors = [], [], []
    exe = None if detect_only else engine()
    with pdfium.PdfDocument(path) as doc:
        if len(doc) != len(reader.pages):
            raise ValueError("Page count mismatch")
        for i, original in enumerate(reader.pages):
            page = doc[i]
            try:
                w, h = page.get_size()
                text = (original.extract_text() or "").strip()
                images = page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE])
                if text and not any(substantial(image, w*h) for image in images):
                    continue
                pages.append(i+1)
                if detect_only:
                    break
                if not exe:
                    errors.append("Tesseract unavailable")
                elif budget[0] <= 0:
                    errors.append("OCR page limit reached")
                else:
                    budget[0] -= 1
                    try:
                        line = recognize(page, exe)
                        if not line:
                            errors.append("No readable text")
                        results.append(line)
                    except Exception:
                        errors.append("OCR failed")
            finally:
                page.close()
    return "\n".join(results), pages, sorted(set(errors))
