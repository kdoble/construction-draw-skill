# Construction Draw

Give your AI a folder of invoices, a budget and the loan terms. Get back a draw request that is ready to review: one PDF, an Excel file, the lien waivers, and the lender's own form filled in.

Before you send it, the tool looks for the mistakes that get draws sent back. If something is missing or a number does not add up, it marks the package DRAFT and tells you what to do.

**Who it is for**

- **Owners** with a construction loan: bank, bridge, private or HUD
- **Owners** who ask for replacement reserve or repair escrow money: Fannie Mae, Freddie Mac, HUD and others
- **Contractors** who only need a pay application and waivers

**It never signs, notarizes, sends or pays. You do.**

**Lien waivers:** Have your own attorney review every lien waiver before anyone signs it or relies on it. This tool does not give legal advice. Lien laws differ by state and can change. No attorney has reviewed the waivers in this tool.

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

The first time, the AI sets up the tool and checks every form. Then it reads your papers and asks about anything it cannot find.

**4. Read `READ_FIRST.txt`.** It gives the total, what is missing, who must sign, and which waivers to get. Then look at every page of the PDF.

## What you get

| File | What it is |
|---|---|
| `READ_FIRST.txt` | What is open, who signs, what was left out |
| `draw_03_package.pdf` | The request, budget, pay application, invoices and proof, in one file |
| `draw_03.xlsx` | The same numbers with live formulas |
| `waivers_to_sign` | A lien waiver for each vendor that must still sign |
| `lender_...` | The lender's own form with this draw's figures, if you gave one |

## What it catches

An invoice billed twice, also under another number. A total that missed a row. A waiver with the wrong amount, date or type. Retainage that is too low or above a state limit. Work billed past the contract. A change order that nobody approved. A loan with too little left to finish. A form that is out of date. If an invoice names another job site, the tool asks you to look.

## The forms stay current

At setup, and every 30 days, the tool compares its forms with the official pages: 12 state lien waiver laws, 6 HUD forms, 1 Freddie Mac form and 3 rule pages. If a source changed, or was not checked in 30 days, the tool blocks a package that uses it.

Some sites do not let a program read them. Georgia and Mississippi are often like that. If you work there, the tool asks you to save the page from your browser. It then compares that page with its own copy. The page must be newly saved, and it counts for 30 days. If a form is gone from its official address, the tool blocks it until the new address is found. For those two states, the source is the code published by Justia.

## Try it on made-up papers

The examples are made up. No real people, companies or properties. Download [this repo](https://github.com/kdoble/construction-draw-skill), then:

```
python3 skills/construction-draw/scripts/install.py
python3 skills/construction-draw/scripts/draw.py check examples/broken-draw 2
```

```
STOP   invoice-drawn-before: cost 4 (Example Design Studio) invoice d 101 had 6,500.00 in draw 1. This draw has 6,500.00. If it is a second part of the invoice, say so in repeat_reason.
STOP   stated-total: The stated total is 184,150.00. The costs add to 191,500.00.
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
| `repair-escrow-freddie-mac` | Repairs, Georgia waiver |
| `reserve-hud` | HUD-9250, one finished item and one advance with three bids |
| `broken-draw` | Planted mistakes |
| `start-from-scratch` | Only a rehab schedule, invoices and loan terms, with the correct answer in EXPECTED.md |

## Limits

- **Not legal, accounting or lending advice.**
- **Not an AIA document, and not affiliated with or endorsed by AIA, HUD, Fannie Mae or Freddie Mac.** If your lender requires the AIA form, buy it from AIA and enter the figures.
- **The AI reads your invoices, and it can misread one.** Compare the cost list with the papers.
- **The tool compares papers with numbers only when a PDF has text.** It does not read scans or photos, and it tells you which papers it could not read.
- **It cannot tell a real signature, a true photo or a forged invoice.** Look at each page.
- **It finds accidents, not fraud.** A person who sets out to rebuild every record can fool it. It also believes what is typed in a reason or an approval.
- It believes the loan terms that you enter for the first draw. After that, a change needs a lender approval on record.
- If you start in the middle of a job, it can find an old invoice only when you list it.
- Twelve states have required waiver forms here: AZ, CA, FL, GA, MA, MI, MO, MS, NV, TX, UT and WY. Other states get a general form, marked as general.
- Retainage limits are tested in ten states, and Texas is shown for review. They come from one review in December 2026. The 30 day check does not cover them.
- HUD-9250 is filled for you. On other official and lender forms, the AI picks the boxes, so check them.
- The version check compares words. It does not tell you what a change means.
- It does not track waivers from subcontractors.

## Your files

The scripts run on your computer. They use the network only to install their parts and to download the public form pages. They send nothing about your project. Your AI provider sees what you give the AI. Do not put real projects in a public repo.

LibreOffice is optional and free. With it, the tool works out the Excel file a second time and compares the totals to the cent.

## Tests

```
pip install -r requirements.txt
python3 tests/run_all.py
```

Each rule has a bad case that must trigger it. One test reads the code and fails if a rule has none.

## License

MIT. See [LICENSE](LICENSE). Government forms and statutes are public. The HUD-9250 blank in `tests/fixtures` is for tests only.
