# Construction Draw

**1.0.0 beta 1** · [Setup and troubleshooting](docs/troubleshooting.md) · [Cloud connections](docs/connections.md) · [Release checks](docs/release.md)

Build a construction loan draw, contractor pay application or replacement reserve request from the paperwork you already have. The skill reconciles invoices with the budget and prior draws, calculates retainage and flags missing documents before you submit.

[**Open the 16-page sample draw**](docs/samples/maple-draw.pdf) · [Excel workbook](docs/samples/maple-draw.xlsx) · [Quick start](#your-first-five-minutes)

**Follow the money after submission.** Ask your AI to record the approval and each cleared payment. The [private funding report](skills/construction-draw/references/funding.md) shows how much landed in your account, who was paid directly, how long it took and what remains unresolved. It also checks the next draw against recorded proceeds.

![Maple Example Apartments draw 2. The owner contributes $12,000 and requests $173,000 from the bank to cover $185,000 of costs.](docs/images/draw-guide.png)

> [!WARNING]
> **Before you sign a lien waiver**
>
> WARNING: Signing a lien waiver can give up your right to collect through a lien. Ask whether the lender requires its own form. If so, obtain that form instead of substituting this template. Check state law even when the lender supplies the form. Verify the amount, through date, unpaid retainage, exceptions and rights released. Check whether this is a progress or final waiver. Do not sign an unconditional waiver until the payment has cleared. No attorney has reviewed these templates. This tool does not give legal advice. If anything is unclear, consult your own attorney before signing or relying on a waiver.

## Follow the money through one draw

At Maple Example Apartments, the contractor has earned **$357,000** to date. Subtract $17,850 in retainage and $161,500 previously certified. That leaves **$177,650** due this month.

The owner adds a $6,500 design invoice and an $850 title update. That brings February costs to **$185,000**. The owner has $12,000 of required equity left to contribute, so the bank request is **$173,000**.

| Open a sample | What to check |
|---|---|
| [Draw summary](docs/samples/draw-guide.pdf) | See how three bills split between the owner and the bank. |
| [Complete draw package](docs/samples/maple-draw.pdf) | Pages 1 to 4 show the request, budget, costs and checklist. Pages 5 to 7 show the pay application. Pages 8 to 16 contain supporting papers. |
| [Design invoice D-102](docs/samples/design-invoice.pdf) | Follow the $6,500 charge from the invoice to budget code 200 on page 3. |
| [Excel workbook](docs/samples/maple-draw.xlsx) and [filled bank form](docs/samples/bank-form.xlsx) | Check the formulas and compare the funding split to the bank's own layout. |

![The borrower's request and contractor's continuation sheet from the sample draw.](docs/images/clean-package.png)

**One item still needs review.** The borrower should have proof of the $12,000 equity payment ready. The skill lists that in `READ_FIRST.txt`. It never signs, notarizes, submits or pays.

All examples are fictional. The draw summary is a guide to the example. The skill generated the package from the [construction loan example](examples/construction-loan) with redesigned sample invoices and reports. The sample signatures have no legal effect.

## Other ways to use it

**Find supporting documents for internal reimbursements.** Search project folders in Google Drive and Dropbox, Gmail attachments, or local PDF and email exports. The [document discovery guide](skills/construction-draw/references/discovery.md) shows how to scope a search and review missing evidence. Downloads stay in your private project directory. Local Tesseract OCR flags possible invoice and check matches. A person can [review the scans](skills/construction-draw/references/discovery.md#confirm-scans) and rebuild the package with a separate decision record.

**Internal rehab reimbursements.** Import the purchase log and payment register, match deposits and installments to each invoice, and collect supporting files into one PDF. The workbook separates cash, closing advances, unpaid commitments and budget authority. You also get an approval email draft. [See the workflow](skills/construction-draw/references/internal-rehab.md) and [fictional records](examples/internal-rehab).

```sh
python3 skills/construction-draw/scripts/draw.py rehab examples/internal-rehab 2
```

**Contractors** can [prepare a pay application](docs/samples/pay-application.pdf) without a loan file. The continuation sheet breaks down prior work, current work, stored materials and retainage by trade.

**Owners and asset managers** can [request $50,125 from a replacement reserve](docs/samples/reserve-request.pdf). In this example, roofing and HVAC account for $49,250. An $875 water heater falls outside the approved schedule and needs review. The projected balance after funding is $169,641.10.

For a HUD reserve request, the skill fills the HUD-9250 and leaves certification to the borrower.

<img src="docs/images/hud-9250.png" width="620" alt="HUD-9250 showing sample project details.">

## What stops a submission

The skill reconciles stored materials against purchases and installations, checks billed changes against approved scope and amounts, and matches unit replacements to equipment IDs and photos. The [field records guide](skills/construction-draw/references/data-format.md#stored-materials) shows what to collect.

The owner's forecast also shows what happens if pending work goes ahead. In the Maple example, $50,000 of contingency drops to $38,000 after the approved roof change. Funding the pending dog park from contingency would leave $20,000. The $18,000 proposal stays out of the lender request.

`examples/broken-draw` is a made-up $191,500 draw with mistakes planted in it. One invoice was already in the last draw. The stated total is $7,350 short. A waiver has the wrong amount, another one is missing, and a dog park got into the contract with no approval on record.

The checklist flags 14 STOP items and 8 REVIEW items.

![The checklist page of the broken sample draw, stamped DRAFT, OPEN ITEMS REMAIN, DO NOT SEND. It lists 14 STOP items and 8 REVIEW items.](docs/images/draft-checklist.png)

**STOP** keeps the package in draft. **REVIEW** calls for judgment and does not block the package. Read both before signing.

It also looks for a waiver of the wrong type, retainage that is too low or above a state limit, work billed past the contract, a loan with too little left to finish the job, and a form that is out of date. If an invoice names another job site, the tool asks you to look.

## Your first five minutes

Try a complete draw before connecting an account. Download and extract the repository. Open a terminal in that folder with [Python 3.10 or newer](https://www.python.org/downloads/). On Windows use `py` instead of `python3`.

```sh
python3 start.py
```

Choose 1 for setup. This installs Python dependencies in a private environment and checks the public form sources. Install LibreOffice Calc for verified Excel output. Tesseract with English is optional for scan suggestions. Then run the five-minute demo.

```sh
python3 start.py --demo
```

The demo copies fictional invoices, payment evidence, loan records and a lender spreadsheet into a fresh temporary folder. It prints the location. Expect $185,000 in costs, $12,000 in owner equity and a $173,000 lender request. Check the equity proof reminder. The delivery ZIP includes the spreadsheets and the PDF with the printed bank schedule. Nothing is sent. First-time downloads can take longer than five minutes.

### Work with an AI assistant

**1. Install.** In Claude Code, type these two lines:

```
/plugin marketplace add kdoble/construction-draw-skill
/plugin install construction-draw@construction-draw-skill
```

For another AI tool, open the extracted folder and select the construction draw skill. Keep live project files in a separate private directory.

**2. Put your papers in one folder.** Invoices, the budget, the loan terms, and the last draw if there was one.

**3. Say what you want.**

> Build draw 3 from this folder.

> Fill out the replacement reserve request for these invoices.

> Make my pay application for November.

The first time, the AI sets up the tool and checks every form. Then it reads your papers and asks about what it cannot find.

**4. Read `READ_FIRST.txt`.** It gives the total, what is missing, who must sign, and which waivers to get. Then look at every page of the PDF.

## From raw documents to one lender package

Start with the loan instructions, blank lender forms, approved budget or replacement schedule, prior draws, invoices and payment records. For reserves, include the servicer statement, deposits, interest, installation dates and locations. Add any required photos, inspections, approvals and releases.

Ask your AI to **show missing documents by invoice before building**. Review proposed field matches once per lender form. A changed template requires a new check. Compare the owner contribution and bank advance separately, or check the new reserve balance against the statement.

After reviewing the build, ask for **the lender delivery**. The delivery command appends a print copy of each lender Excel schedule to the PDF and keeps the native spreadsheets in a separate folder and ZIP. Internal review notes stay out of that folder. An optional owner-only Google Drive link requires separate approval. The lender gets no automatic access.

[Detailed delivery, form mapping and private links](skills/construction-draw/references/delivery.md)

## How the tool checks for form changes

At setup, the tool compares its forms with the official pages: 12 state lien waiver laws, 6 HUD forms, 1 Freddie Mac form and 3 rule pages. If its wording is no longer there, it blocks any package that uses that form. After 30 days it blocks the package until the check is run again, and it gives the command. It checks only that its own wording is still there, so it can miss a sentence added next to it.

Some sites do not let a program read them. Georgia and Mississippi are often like that. If you work there, the tool asks you to save the page from your browser. It then compares that page with its own copy. The page must be newly saved, and it counts for 30 days. If a form is gone from its official address, the tool blocks it until the new address is found. For those two states, the source is the code published by Justia.

## Try it on made-up papers

The examples are made up. No real people, companies or properties. Download [this repo](https://github.com/kdoble/construction-draw-skill), open a terminal in its folder, then run these. On Windows, write `py` for `python3`.

```
python3 skills/construction-draw/scripts/install.py
python3 skills/construction-draw/scripts/draw.py check examples/broken-draw 2
```

```
STOP   invoice-drawn-before: cost 4 (Example Design Studio) invoice d 101 had 6,500.00 in draw 1. This draw has 6,500.00. If it is a second part of the invoice, say so in repeat_reason.
...
STOP   stated-total: The stated total is 184,150.00. The costs add to 191,500.00.
...
STOP   waiver-missing: Sample Builders Inc, unconditional waiver, previous draw: missing. Amount 161,500.00.
...
14 STOP, 8 REVIEW. Not ready to send.
```

To make a full package, use `build` on a clean one. The files go to `examples/construction-loan/draws/02/out`:

```
python3 skills/construction-draw/scripts/draw.py build examples/construction-loan 2
```

| Example | Shows |
|---|---|
| `construction-loan` | Two draws, a pay application, a change order, waivers and a bank's own Excel form |
| `contractor-pay-app` | A contractor's application only |
| `reserve-fannie-mae` | Two reserve requests, one item off the list |
| `repair-escrow-freddie-mac` | Repairs, Georgia waiver. Stays DRAFT until you confirm the Georgia page |
| `reserve-hud` | HUD-9250, one finished item and one advance with three bids |
| `broken-draw` | Planted mistakes |
| `start-from-scratch` | Only a rehab schedule, invoices and loan terms, with the correct answer in EXPECTED.md |

## Limits

- **Not legal, accounting or lending advice.**
- **Not an AIA document, and not affiliated with or endorsed by AIA, HUD, Fannie Mae or Freddie Mac.** If your lender requires the AIA form, buy it from AIA and enter the figures.
- **The AI reads your invoices, and it can misread one.** Compare the cost list with the papers.
- **Scans require a person.** Internal reimbursement discovery uses local OCR to suggest matches. Only a person can confirm them. The construction loan and reserve workflows rely on PDF text for automatic checks. Inspect photos, handwriting, payment clearance and signatures yourself.
- **It cannot tell a real signature, a true photo or a forged invoice.** Look at each page.
- **It finds accidents, not fraud.** A person who sets out to rebuild every record can fool it. It also believes what is typed in a reason or an approval.
- It believes the loan terms that you enter for the first draw. After that, a change needs a lender approval on record.
- If you start mid-job, it can catch a repeat only of the earlier invoices that you list.
- Twelve states have a waiver form in their own law, and the tool uses it: AZ, CA, FL, GA, MA, MI, MO, MS, NV, TX, UT and WY. How strict each state is differs, and Missouri covers only a final residential waiver. Other cases get a general form, marked as general.
- It tests retainage limits in ten states and flags Texas for review. The limits come from one review in December 2026. The 30 day check does not cover them.
- HUD-9250 is filled for you. On other official and lender forms, the AI picks the boxes, so check them.
- The version check compares words. It does not tell you what a change means. For the three rule pages it looks for a few chosen phrases, not the whole rule.
- A lender's own Excel form can hold macros. The tool keeps them and does not run them. Use only a form that came from your lender.
- An invoice total is compared with the largest amount on the paper. If another, larger figure is printed there, too high an amount can pass as REVIEW.
- For a HUD advance it counts three different bids and compares prices. It does not read what each bid covers.
- It does not track waivers from subcontractors.

## Closing a draw

Keep generated files intact in `out`. Save signed or edited copies separately. Before closing, the command compares the original outputs with their recorded fingerprints. Older builds need a rebuild and comparison to the submitted package. This check cannot prove what someone sent.

A rebuild moves the last output to `out_previous` and keeps earlier versions under `out_archive_*`. These contain confidential papers and take disk space. Keep the entire project in private storage.

## Your files

The normal build runs locally. Setup downloads dependencies and public form pages. Optional discovery reads the folders and Gmail queries you select. It saves private copies, including unmatched PDFs and any review previews. A synced folder may upload those copies. See [security and storage](SECURITY.md). The optional private Drive command uploads the selected delivery only when explicitly invoked. Your AI provider sees what you give the AI. Do not put real projects in a public repo.

LibreOffice is free and required for automatic printing of lender spreadsheets. It is optional for a basic build. With it, the tool works out the Excel file a second time and compares the totals to the cent.

## Tests

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tests/run_all.py
```

This needs Python 3.10 or later. The `.venv` folder keeps the parts away from your other Python work. On Windows, write `py` for `python3` and `.venv\Scripts\python` for `.venv/bin/python`.

Each rule has a bad case that must trigger it. One test reads the code and fails if a rule has none. In December 2026 a second AI audited the code, and the code faults that held up are now tests, most of them in `tests/test_audit.py`.

## Who made this

Ken Doble, who buys and runs apartments.

## License

MIT, for the code and the documents written for this repo. See [LICENSE](LICENSE). The waiver wording comes from state statutes, and the HUD-9250 blank in `tests/fixtures` comes from HUD and is for tests only. The license does not claim either one. No Freddie Mac, Fannie Mae or AIA form is in this repo. Setup downloads the public HUD and Freddie Mac forms to your computer.
