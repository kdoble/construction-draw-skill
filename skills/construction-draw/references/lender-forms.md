# Lender and official forms

| Lender | What to use |
|---|---|
| Bank construction loan | The tool's request, budget summary and pay application, or the bank's own Excel or PDF |
| Bridge or private rehab | Same, with `basis` paid or cleared, photos and proof of payment |
| HUD insured construction | HUD-92403 (advance), HUD-92448 (contractor's requisition), HUD-2328 (cost breakdown). From firm commitments after 2026-04-01, HUD-92464M for escrow advances |
| FHA 203(k) | HUD-9746-A |
| HUD reserves | HUD-9250, filled for you |
| Freddie Mac repairs | Form 961M, and the servicer's request form |
| Fannie Mae | The servicer's request form |

Steps for any official form except HUD-9250:

1. Run `forms.py get ID`. The blank comes from the agency.
2. Run `template.py inspect` on it. Open the PDF too, because many field names are only numbers.
3. Add the ID to `official_forms`, and the values to `draw.json` under `forms`.
4. Build. Look at every page of the filled form. The tool proves that a value was written. It cannot prove that you chose the right box.

HUD-92464M has no fillable fields. Type or write on it.

Some HUD forms show a printed expiry date that has passed. HUD still posts them. The tool shows REVIEW. Ask the lender.

## AIA forms

AIA Contract Documents owns the G702 and G703 text and does not allow copying. This skill uses its own words and layout for the same arithmetic. Do not scan, retype or fill a copied AIA form. If the lender requires it, the user buys it and enters the figures from the tool's Application for Payment.
