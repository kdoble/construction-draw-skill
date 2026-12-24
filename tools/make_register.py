"""Write forms.json from the waiver sources and the official PDFs. Needs the network. Maintainers only."""
import hashlib, json, re, sys
from datetime import date
from pathlib import Path
ROOT = Path(__file__).parents[1] / "skills/construction-draw"
sys.path.insert(0, str(ROOT / "scripts"))
from forms import fetch
HUD = "https://www.hud.gov/sites/default/files/"
PDFS = [("HUD-9250", "HUD-9250, Funds Authorizations (reserve withdrawals)", HUD + "OCHCO/documents/9250.pdf", "printed expiry 10/31/2027", None),
 ("HUD-92403", "HUD-92403, Application for Insurance of Advance of Mortgage Proceeds", HUD + "documents/92403.pdf", "edition 5/2001, printed expiry 2/29/2020", "the printed expiry date has passed, but this is the file HUD posts. Ask the lender which edition HUD accepts."),
 ("HUD-92448", "HUD-92448, Contractor's Requisition", HUD + "OCHCO/documents/92448.pdf", "printed expiry 09/30/2022", "the printed expiry date has passed, but this is the file HUD posts. Ask the lender which edition HUD accepts."),
 ("HUD-2328", "HUD-2328, Cost Breakdown", HUD + "OCHCO/documents/2328.pdf", "edition 5/95", None),
 ("HUD-92464M", "HUD-92464M, Request for Approval of Advance of Escrow Funds", HUD + "OCHCO/documents/92464M.pdf", "printed expiry 12/31/2027", "for firm commitments from 2026-04-01. The PDF has no fillable fields."),
 ("HUD-9746-A", "HUD-9746-A, 203(k) Draw Request", HUD + "OCHCO/documents/9746-A.pdf", "edition 8/2021, printed expiry 8/31/2024", "the printed expiry date has passed, but this is the file HUD posts. Ask the lender which edition HUD accepts."),
 ("FREDDIE-961M", "Freddie Mac Form 961M, Completion of Repairs", "https://mf.freddiemac.com/docs/borrower_certification_of_completion.pdf", "10/2025", None)]
RULES = [("FANNIE-408.04", "Fannie Mae Multifamily Guide 408.04, Replacement Reserve", "https://mfguide.fanniemae.com/node/6826", ["$25,000", "routine maintenance", "release from each contractor, subcontractor"]),
 ("FREDDIE-39", "Freddie Mac Multifamily Guide, Chapter 39, reserves", "https://mf.freddiemac.com/docs/chapters/mf_guide_ch_39.pdf", ["canceled checks", "lien waivers", "fully paid for"]),
 ("HUD-4350.1-4", "HUD Handbook 4350.1, Chapter 4, Reserve Fund for Replacements", "https://www.hud.gov/sites/default/files/documents/doc_35335.pdf", ["more often than quarterly", "three formal or informal bids"])]
NAMES = dict(AZ="Arizona", CA="California", FL="Florida", GA="Georgia", MA="Massachusetts", MI="Michigan", MS="Mississippi", MO="Missouri", NV="Nevada", TX="Texas", UT="Utah", WY="Wyoming")
CODE = {"GA": "https://law.justia.com/codes/georgia/title-44/chapter-14/article-8/part-3/section-44-14-366/", "MS": "https://law.justia.com/codes/mississippi/title-85/chapter-7/article-21/section-85-7-433/"}
# Justia runs these two title lines together with other text. The official 2020 act carries them.
TITLES = {"GA": ["waiver and release of lien", "and payment bond rights upon final payment", "affidavit of nonpayment under o c g a"]}
out = []
for st, name in NAMES.items():
    files = sorted(p.stem for p in (ROOT / "waivers/source").glob(f"{st}_*.txt"))
    urls = [re.search(r"Source URL: (\S+)", (ROOT / "waivers/source" / f"{f}.txt").read_text()).group(1).split("#")[0] for f in files]
    if st == "UT": urls = ["https://le.utah.gov/xcode/Title38/Chapter1A/C38-1a-S802_1800010118000101.html"]
    e = {"id": f"WAIVER-{st}", "name": f"{name} lien waiver forms", "check": "text", "files": files}
    e.update({"urls": urls} if len(set(urls)) > 1 else {"url": urls[0]})
    if st in CODE: e = {k: v for k, v in e.items() if k != "urls"} | {"url": CODE[st], "check": "page", "skip": TITLES.get(st, []), "publisher": "Justia copy of the current code. It blocks scripts, so the agent opens it in a browser."}
    out.append(e)
for i, n, u, ed, note in PDFS:
    raw = fetch(u); assert raw[:5] == b"%PDF-", i
    out.append({"id": i, "name": n, "check": "sha256", "url": u, "edition": ed, "sha256": hashlib.sha256(raw).hexdigest(), **({"note": note} if note else {})})
out += [{"id": i, "name": n, "check": "phrases", "url": u, "phrases": ph} for i, n, u, ph in RULES]
(ROOT / "forms.json").write_text(json.dumps({"built": str(date.today()), "forms": out}, indent=1) + "\n")
print(len(out), "entries")
