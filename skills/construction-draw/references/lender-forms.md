# Lender and official forms

| Lender | What to use |
|---|---|
| Bank construction loan | The tool's request, budget summary and pay application, or the bank's own Excel or PDF, filled on each build |
| Bridge or private rehab | Same, with `basis` paid or cleared, photos and proof of payment |
| HUD insured construction | HUD-92403 (advance), HUD-92448 (contractor's requisition), HUD-2328 (cost breakdown). From firm commitments after 2026-04-01, HUD-92464M for escrow advances |
| FHA 203(k) | HUD-9746-A |
| HUD reserves | HUD-9250, filled for you |
| Freddie Mac repairs | Form 961M, and the servicer's request form |
| Fannie Mae | The servicer's request form |

## The bank's own form, once for each project

1. Put the blank form in the project folder.
2. `template.py inspect FORM MAP.json`. It lists each label, each EMPTY place with the words beside it, and each formula. It writes MAP.json with the fingerprint of the form.
3. `draw.py values PROJECT N` lists the names and figures of the draw.
4. Fill in the map:

```
{"form_sha256": "written by inspect",
 "cells": {"Request!B2": "{borrower}", "Request!B5": "{budget_hard.this_draw}", "Request!B9": "{loan.this_draw}"}}
```

A PDF form has `fields` in place of `cells`. A check box takes `true` or `false`.

5. In `project.json`: `"lender_forms": [{"form": "bank_form.xlsx", "map": "bank_form_map.json"}]`.
6. Build. Compare each figure on the filled form with the request.

Lists: `{cost.1.vendor}`, `{cost.1.amount}`, `{cost.2.vendor}` and so on. On a reserve job it is `{line.1.amount}`. Map every row of the bank's list. Rows that this draw does not need stay empty. If the draw has more rows than the map, the tool stops.

The tool stops, and writes no form, when:

- the bank's file changed since the map was made. Inspect the new one, correct the map, then change `form_sha256`
- a value does not fit in its box
- a place has a formula, a label or a line to sign, or is below the total row. To write over a sample value, list the cell under `replace` in the map. If a place near the total is not a cost, such as a loan amount, list it under `not_in_total`
- the file has a password, is damaged, or is an old `.xls`. Save it again as `.xlsx`

An amount typed in the map shows as REVIEW, because it stays the same in the next draw. A filled Excel form is a separate file to send. A filled PDF form joins the package.

## Official forms

HUD-9250 takes no typed values, so its amounts cannot differ from the request.

Steps for any other official form:

1. Run `forms.py get ID`. The blank comes from the agency.
2. Run `template.py inspect` on it. Open the PDF too, because many field names are only numbers.
3. Add the ID to `official_forms`, and the values to `draw.json` under `forms`.
4. Build. Look at every page of the filled form. The tool proves that a value was written. It cannot prove that you chose the right box, so it shows REVIEW with the draw total to compare.

HUD-92464M has no fillable fields. Type or write on it.

Some HUD forms show a printed expiry date that has passed. HUD still posts them. The tool shows REVIEW. Ask the lender.

## AIA forms

AIA Contract Documents owns the G702 and G703 text and does not allow copying. This skill uses its own words and layout for the same arithmetic. Do not scan, retype or fill a copied AIA form. If the lender requires it, the user buys it and enters the figures from the tool's Application for Payment.

## Final review of a custom form

For a replacement reserve, compare opening balance plus deposits and interest less previous requests to the servicer statement. Subtract this request to get the closing balance. The PDF check covers a few named balance fields only. Treat cryptic field names, optional fields, spreadsheet formulas and printed signature lines as manual checks. Read the rendered PDF and compare every amount, date, payee and loan number with the schedule. When an invoice is mapped by number, use its matching line amount, even on a single-invoice form.

Include the lender's fillable PDF in the package and the original completed Excel schedule beside it. If the servicer needs the Excel schedule visible inside the PDF as well, export its completed print area to PDF and verify it before inclusion. Do not send or share a link without authorization.
