# Construction Draw

Give your AI a folder of invoices, a budget and the loan terms. Get back a complete draw request: pay application, budget summary, lien waivers, the lender's form, an Excel file and one PDF. It stops when something is missing or does not tie.

It works for:

- **Construction loans**: bank, bridge, private and HUD
- **Replacement reserve and repair escrow requests**: Fannie Mae, Freddie Mac, HUD and others
- **Contractors** who only need the pay application and waivers

It never signs, notarizes, sends or pays. You do.

## Why

Draws get kicked back for small things: a total that missed a row, an invoice billed twice, a waiver with last month's amount, a form that changed. This tool looks for those before the lender does.

## Install

**Claude Code**

```
/plugin marketplace add kdoble/construction-draw-skill
/plugin install construction-draw@construction-draw-skill
```

**Other AI tools:** clone the repo and point the tool at `AGENTS.md`.

Then install the Python parts:

```
pip install -r requirements.txt
```

LibreOffice is optional. With it, the tool recalculates the Excel file and compares each total to the cent.

## Forms are checked for newer versions

At install, and every 30 days, the AI runs `forms.py check`. It visits the official source of each form it holds: 12 state lien waiver laws, 6 HUD forms, 1 Freddie Mac form and 3 rule pages. If a source changed, or cannot be checked, any package that uses it is blocked until a person looks.

## Use

Put your files in a folder and say:

> Build draw 3 from this folder.

> Fill out the replacement reserve request for these invoices.

## See it work

The examples are made up. No real people, companies or properties.

```
python3 skills/construction-draw/scripts/forms.py check
python3 skills/construction-draw/scripts/draw.py check examples/broken-draw 2
```

```
STOP   invoice-drawn-before: cost 4 (Example Design Studio) invoice d 101 for 6,500.00 was in draw 1.
STOP   stated-total: The stated total is 184,150.00. The costs add to 191,500.00.
STOP   waiver-missing: Sample Builders Inc, unconditional waiver, previous draw: missing. Amount 161,500.00.
...
12 STOP, 1 REVIEW. Not ready to send.
```

| Example | Shows |
|---|---|
| `construction-loan` | Two draws, a pay application, a change order, waivers |
| `reserve-fannie-mae` | Two reserve requests, one item off the list |
| `repair-escrow-freddie-mac` | Repairs, Georgia waiver |
| `reserve-hud` | HUD-9250, one finished item and one advance with three bids |
| `broken-draw` | Planted mistakes |
| `lender-form` | A lender's Excel form and its map |
| `start-from-scratch` | Only a rehab schedule, invoices and loan terms, with the correct answer in EXPECTED.md |

## Limits

- **Not legal, accounting or lending advice.** Have a construction attorney approve your waiver practice in each state.
- **Not an AIA document, and not affiliated with or endorsed by AIA, HUD, Fannie Mae or Freddie Mac.** If your lender requires the AIA form, buy it and enter the figures.
- Twelve states have required waiver forms here. Others get a general form, marked as general.
- Retainage limits are tested in ten states. They are not part of the version check.
- HUD-9250 is filled for you. For other official forms, the AI picks the boxes, so check them.
- The version check compares wording. It does not tell you what a change means.
- The AI reads your invoices. It can misread one. Compare the cost list with the paper.

## Your files

Everything runs on your computer. The scripts use the network only for `forms.py`, which downloads public pages and sends nothing about your project. Your AI provider sees what you give the AI. Do not commit real projects to a public repo.

## Tests

```
python3 tests/run_all.py
```

Each rule is tested with a bad case that must fail.

## License

MIT. See [LICENSE](LICENSE). Government forms and statutes are public. The HUD-9250 blank in `tests/fixtures` is for tests only.
