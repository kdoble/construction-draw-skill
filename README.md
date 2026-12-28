# Construction Draw

**Turn a folder of construction paperwork into a draw request your lender can review.**

Give your AI the invoices, budget, loan terms, prior draws and lender forms. Get back a completed Excel workbook, a formal request and one PDF with the supporting documents. The skill checks for duplicate charges, missing waivers and amounts that don’t add up. You review, sign and submit.

[**View a completed draw**](docs/samples/maple-delivery.pdf) · [**Try the five-minute demo**](#your-first-five-minutes) · [**Install the skill**](#install-the-skill)

[![Automated tests](https://github.com/kdoble/construction-draw-skill/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/kdoble/construction-draw-skill/actions/workflows/tests.yml)
[![Windows, macOS and Linux](docs/images/platforms.svg)](docs/troubleshooting.md)
[![MIT license](docs/images/license.svg)](LICENSE)
[![1.0.0 beta 1](docs/images/beta.svg)](CHANGELOG.md)

Built for owners, developers, asset managers, property accountants and contractors. Prepare construction draws, pay applications, replacement reserve requests and internal rehab reimbursements. Track approvals and payments after submission.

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
| [Lender delivery PDF](docs/samples/maple-delivery.pdf) · [Download ZIP](docs/samples/maple-delivery.zip) | The 17th page is the printed bank schedule. The ZIP contains this PDF and both editable Excel files. |
| [16-page draw before the bank printout](docs/samples/maple-draw.pdf) | Pages 1 to 4 show the request, budget, costs and checklist. Pages 5 to 7 show the pay application. Pages 8 to 16 contain supporting papers. |
| [Design invoice D-102](docs/samples/design-invoice.pdf) | Follow the $6,500 charge from the invoice to budget code 200 on page 3. |
| [Excel workbook](docs/samples/maple-draw.xlsx) and [filled bank form](docs/samples/bank-form.xlsx) | Check the formulas and compare the funding split to the bank's own layout. |

![The borrower's request and contractor's continuation sheet from the sample draw.](docs/images/clean-package.png)

On page 17, “Total requested” includes the owner’s $12,000. “Paid by loan” is the $173,000 requested from the bank.

**One owner check remains.** Keep proof of the $12,000 equity payment ready. The demo puts this reminder in the owner’s `READ_FIRST.txt`, outside the lender PDF and ZIP. The skill never signs, notarizes, submits or pays.

**One draw, two views.** The 16-page sample has redesigned supporting papers. The 17-page delivery comes from the [runnable example](examples/construction-loan) and adds the printed bank form. Both use the same figures. All names, properties, records and signatures in these examples are fictional.

## Choose a workflow

| What you need | Completed example | What to check |
|---|---|---|
| Contractor pay application | [Four-page application](docs/samples/pay-application.pdf) · [Full PDF with waivers](docs/samples/contractor-package.pdf) | $177,650 due after retainage and prior certifications. Pages 5 and 6 show the current and previous waivers. |
| Replacement reserve | [Request](docs/samples/reserve-request.pdf) · [14-page package](docs/samples/birch-package.pdf) · [Excel](docs/samples/birch-reserve.xlsx) | Birch requests $50,125. Check the invoices, payment proofs, waiver and reserve statement. The projected balance is $169,641.10. |
| Internal reimbursement | [Seven-page package](docs/samples/juniper-package.pdf) · [Excel](docs/samples/juniper-reconciliation.xlsx) · [Unsent email](docs/samples/juniper-email.txt) | Juniper requests $4,000 across three payments. After the transfer, $1,500 of commitments and $150 in fees leave $2,350 projected cash. |
| Scanned check | [Image-only check](docs/samples/check-203.pdf) · [Review walkthrough](docs/samples/scan-review.pdf) | Compare check 203 with the register and bank extract. A person decides whether to include it. |
| Funding follow-up | [Funding tracker](docs/samples/birch-funding.xlsx) · [Source entries](skills/construction-draw/references/funding.md) | In a separate draw 1 scenario, Birch requested $8,874. Of $1,000 outstanding, $500 awaits approval and $500 is approved but unpaid. |
| Quality control | [Blocked draft](docs/samples/maple-blocked.pdf) · [Corrected draw](docs/samples/maple-delivery.pdf) | Follow the duplicate invoice, waiver and title exceptions [below](#what-stops-a-submission). |

### Replacement reserves

The Birch example covers $41,300 of roofing, $7,950 of HVAC work and an $875 water heater. The water heater needs lender review because it falls outside the approved schedule. One image covers three condensers. Confirm each unit and equipment ID. Pages 5, 8 and 11 use labeled AI-generated illustrations in place of the [test placeholders](examples/reserve-fannie-mae). Use actual job photos for a real request.

For a HUD reserve request, the skill fills the HUD-9250 and leaves certification to the borrower.

<img src="docs/images/hud-9250.png" width="620" alt="HUD-9250 showing sample project details.">

### Internal rehab and scanned evidence

Start with a purchase log, separate payment register, budget, cash balance and outstanding commitments. [Juniper’s records](examples/internal-rehab) show how two payments against one invoice are reconciled. Run the [reimbursement workflow](skills/construction-draw/references/internal-rehab.md) with its text originals.

```sh
python3 skills/construction-draw/scripts/draw.py rehab examples/internal-rehab 2
```

For internal reimbursements, [document discovery](skills/construction-draw/references/discovery.md) can search scoped Google Drive and Dropbox folders, Gmail attachments, synced folders and exported email. [Cloud connections](docs/connections.md) require separate authorization. Keep private projects and downloads outside Git.

The walkthrough below substitutes a scan for Juniper’s text check. Local OCR found the number, payee and amount. The check stayed out of the PDF pending [human review](skills/construction-draw/references/discovery.md#confirm-scans). The walkthrough records no approval.

![Fictional check 203 for $500 and the three steps to review the scan](docs/images/scan-review.png)

### Track funding after submission

Record the approval and each cleared payment. The [private funding report](skills/construction-draw/references/funding.md) separates cash received from payments made directly to vendors and checks the next draw against recorded proceeds. Keep the tracker out of the lender delivery.

## What stops a submission

The skill reconciles stored materials against purchases and installations, checks billed changes against approved scope and amounts, and matches unit replacements to equipment IDs and photos. The [field records guide](skills/construction-draw/references/data-format.md#stored-materials) shows what to collect.

The owner's forecast also shows what happens if pending work goes ahead. In the Maple example, $50,000 of contingency drops to $38,000 after the approved roof change. Funding the pending dog park from contingency would leave $20,000. The $18,000 proposal stays out of the lender request.

`examples/broken-draw` is a made-up $191,500 draw with mistakes planted in it. One invoice was already in the last draw. The stated total is $7,350 short. A waiver has the wrong amount, another one is missing, and a dog park got into the contract with no approval on record.

The checklist flags 14 STOP items and 8 REVIEW items.

| Compare the two Maple files | [Blocked draft](docs/samples/maple-blocked.pdf) | [Corrected example](docs/samples/maple-delivery.pdf) |
|---|---|---|
| Invoice detail | D-101 repeats $6,500 already drawn. | Only D-102 remains for the current design work. |
| Total costs | Page 4 flags the stated $184,150 against $191,500 of costs on page 1. | The three current charges add to $185,000. |
| Documents | The previous contractor waiver and title evidence are missing. | Prior and current waivers, title invoice and title update are attached. |
| Result | 14 blocking items and 8 review items | No blocking items. The separate owner checklist flags proof of equity. |

These are separate fictional inputs. The skill flags problems and leaves financial changes to the reviewer.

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

The demo copies fictional invoices, waivers, inspection and title records, loan terms and a lender spreadsheet into a fresh temporary folder. It includes no separate payment receipts. It prints the location. Expect $185,000 in costs, $12,000 in owner equity and a $173,000 lender request. Check the equity proof reminder. The delivery ZIP includes the spreadsheets and the PDF with the printed bank schedule. Nothing is sent. First-time downloads can take longer than five minutes.

## Install the skill

See [setup and troubleshooting](docs/troubleshooting.md) for Python, LibreOffice and Tesseract checks.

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
| `repair-escrow-freddie-mac` | Repairs and Georgia waiver. Stays in draft if the required Georgia form check is unresolved. |
| `internal-rehab` | Purchase orders, split payments, bank reconciliation, reserve cash and an unsent approval request |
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

## Why I built this

I’m Ken Doble. Over 30 years in multifamily real estate, I’ve worked with more than 30,000 apartment units. I’ve seen how much time owners, contractors and accounting teams spend chasing invoices, checking last month’s draw and entering the same numbers into a lender’s spreadsheet.

I built this to put those records together and show exactly what still needs someone’s judgment. I’m sharing it so other people in the business can use it, improve it and spend less time preparing paperwork.

[Contribute](CONTRIBUTING.md) · [Report a security concern](SECURITY.md) · [Release checks](docs/release.md)

## License

MIT, for the code and the documents written for this repo. See [LICENSE](LICENSE). The waiver wording comes from state statutes, and the HUD-9250 blank in `tests/fixtures` comes from HUD and is for tests only. The license does not claim either one. No Freddie Mac, Fannie Mae or AIA form is in this repo. Setup downloads the public HUD and Freddie Mac forms to your computer.
