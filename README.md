# Construction Draw

> [!WARNING]
> **Before you sign a lien waiver**
>
> WARNING: Signing a lien waiver can give up your right to collect through a lien. Ask whether the lender requires its own form. If so, obtain that form instead of substituting this template. Check state law even when the lender supplies the form. Verify the amount, through date, unpaid retainage, exceptions and rights released. Check whether this is a progress or final waiver. Do not sign an unconditional waiver until the payment has cleared. No attorney has reviewed these templates. This tool does not give legal advice. If anything is unclear, consult your own attorney before signing or relying on a waiver.

![Catch it before your lender does. A page of STOP items from a sample draw with planted mistakes.](docs/images/hero.png)

A construction draw is a stack of paper that has to agree with itself. The invoices have to match the budget. The pay application has to match the contract. The lien waivers have to match the money, with the right date, on the right form. One wrong number can bring the whole thing back to you, and your contractor still wants to know where the check is.

This tool builds the stack, then tries to pick it apart.

Give your AI the invoices, the budget and the loan terms. You get one PDF, an Excel file, the lien waivers, and your lender's own form filled in if you supply it. If something is missing or a number does not add up, the package is marked DRAFT and you get a list of what to fix.

**It never signs, notarizes, sends or pays. You do.**

**Who it is for**

- **Owners** with a construction loan: bank, bridge, private or HUD
- **Owners** who need money from a reserve or repair escrow: Fannie Mae, Freddie Mac, HUD and others
- **Contractors** who need a pay application and waivers, and have no loan to deal with

## We broke one on purpose

`examples/broken-draw` is a made-up $191,500 draw with mistakes planted in it. One invoice was already in the last draw. The stated total is $7,350 short. A waiver has the wrong amount, another one is missing, and a dog park got into the contract with no approval on record.

Here is what the tool said about it:

![The checklist page of the broken sample draw, stamped DRAFT, OPEN ITEMS REMAIN, DO NOT SEND. It lists 14 STOP items and 8 REVIEW items.](docs/images/draft-checklist.png)

STOP means do not send it. REVIEW means a person should look.

It also looks for a waiver of the wrong type, retainage that is too low or above a state limit, work billed past the contract, a loan with too little left to finish the job, and a form that is out of date. If an invoice names another job site, the tool asks you to look.

## What a clean one looks like

![Two pages from a clean sample package: the draw request that the borrower signs, and the contractor's continuation sheet.](docs/images/clean-package.png)

Two of the 16 pages from the clean sample: the request that the borrower signs, and the contractor's sheet behind it. The signature lines are blank. That part needs a person.

| File | What it is |
|---|---|
| `READ_FIRST.txt` | What is open, who signs, what was left out |
| `draw_02_package.pdf` | The request, budget, pay application, invoices and proof, in one file |
| `1_request.pdf`, `2_pay_application.pdf` | Two parts of that package on their own |
| `draw_02.xlsx` | The same numbers with live formulas |
| `waivers_to_sign` | A lien waiver for each vendor that must still sign |
| `lender_...` | The lender's own form with this draw's figures, if you gave one |

HUD reserve request? It fills in the HUD-9250 and leaves the certification for you.

<img src="docs/images/hud-9250.png" width="620" alt="The top of a HUD-9250 form, filled in with sample project details.">

## Your first five minutes

You need Claude Code, or another AI tool that can run programs on your computer, and Python 3.10 or later ([free download](https://www.python.org/downloads/)).

**1. Install.** In Claude Code, type these two lines:

```
/plugin marketplace add kdoble/construction-draw-skill
/plugin install construction-draw@construction-draw-skill
```

In another AI tool, download this repo (<https://github.com/kdoble/construction-draw-skill>, button **Code**, then **Download ZIP**) and tell the AI: "Read AGENTS.md and follow it."

**2. Put your papers in one folder.** Invoices, the budget, the loan terms, and the last draw if there was one.

**3. Say what you want.**

> Build draw 3 from this folder.

> Fill out the replacement reserve request for these invoices.

> Make my pay application for November.

The first time, the AI sets up the tool and checks every form. Then it reads your papers and asks about what it cannot find.

**4. Read `READ_FIRST.txt`.** It gives the total, what is missing, who must sign, and which waivers to get. Then look at every page of the PDF.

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
- **The tool can check a paper against your figures only if the PDF has text.** It does not read scans or photos, and it tells you which papers it could not read.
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

The scripts run on your computer. They use the network only to install their parts and to download the public form pages. They send nothing about your project. Your AI provider sees what you give the AI. Do not put real projects in a public repo.

LibreOffice is optional and free. With it, the tool works out the Excel file a second time and compares the totals to the cent.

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
