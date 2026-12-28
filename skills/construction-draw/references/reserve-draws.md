# Replacement reserve and repair escrow

The loan agreement controls. These are the program rules the tool tests. `forms.py check` confirms that the pages below still carry the key wording.

| | Fannie Mae | Freddie Mac | HUD |
|---|---|---|---|
| Source | Multifamily Guide 408.04 | Multifamily Guide ch. 39 | Handbook 4350.1 ch. 4, form HUD-9250 |
| Pays for | Finished work | Finished, paid work | Finished work, or an advance with three bids |
| List each item | Item, quantity, price, materials, labor | Item, tied to the loan schedule | Purpose and amount, on HUD-9250 |
| Papers | Every invoice must be paid, unless the servicer issues a joint check (408.04J). Copies of the invoice, payment proof and lien releases when an invoice is over the lesser of $25,000 or 1% of the loan balance | Paid invoices or cancelled checks. Lien waivers if the servicer asks | Paid invoices. Bids for advances. Energy note for appliances |
| Item not on the list | Explain why | Needs approval (39.6) | Explain why |
| Balance to keep | See the loan | See the loan | Suggested: the greater of $1,000 a unit or 144 initial monthly deposits (4-11). A target, not an order |
| How often | See the loan | See the loan | Not more than once a quarter, except emergencies |

## HUD advances

HUD can release money before the purchase. The tool asks for three bids from three vendors, each with its own file (4-15). The amount must be the bid of the vendor on the line. If it is not the lowest bid, write the reason in `bid_reason`. An advance that was drawn once cannot be drawn again when the invoice arrives. Do not put that invoice in a later request.

## The account balance

`deposits` and `interest` are totals since `opening_balance`, not this month's amounts. Enter the servicer's own figure in `lender_balance`, before this request, and its statement in `lender_balance_file`. If the request needs deposits that no lender figure confirms, the tool stops it.

The balance must be on that statement. The tool looks for the figure.

## Work before the loan

Enter `loan_date`. The tool stops an invoice that is older, unless the lender approved it.

## What is not a reserve cost

Routine maintenance is not a reserve cost. Mower parts, paint touch-up, cleaning and small repairs belong in operations. The tool looks for such words and shows REVIEW. You decide.

## Forms

No numbered borrower draw form was found for Fannie Mae or Freddie Mac reserves. Ask the servicer for its form and fill it with `template.py`. Freddie Mac Form 961M certifies finished repairs. Its ID is `FREDDIE-961M`.

On HUD-9250 the tool fills the owner's part. The owner's name, signature, date, and the lender and HUD blocks stay blank. The release amount copies the form's own sum.
