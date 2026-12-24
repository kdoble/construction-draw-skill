# Replacement reserve and repair escrow

The loan agreement controls. These are the program rules the tool tests. `forms.py check` confirms that the pages below still carry the key wording.

| | Fannie Mae | Freddie Mac | HUD |
|---|---|---|---|
| Source | Multifamily Guide 408.04 | Multifamily Guide ch. 39 | Handbook 4350.1 ch. 4, form HUD-9250 |
| Pays for | Finished work | Finished, paid work | Finished work, or an advance with three bids |
| List each item | Item, quantity, price, materials, labor | Item, tied to the loan schedule | Purpose and amount, on HUD-9250 |
| Papers | Invoice, payment proof and lien releases when an invoice is over the lesser of $25,000 or 1% of the loan balance | Paid invoices or cancelled checks. Lien waivers if the servicer asks | Paid invoices. Bids for advances. Energy note for appliances |
| Item not on the list | Explain why | Needs approval (39.6) | Explain why |
| How often | See the loan | See the loan | Not more than once a quarter, except emergencies |

Routine maintenance is not a reserve cost. Mower parts, paint touch-up, cleaning and small repairs belong in operations.

No numbered borrower draw form was found for Fannie Mae or Freddie Mac reserves. Ask the servicer for its form and fill it with `template.py`. Freddie Mac Form 961M certifies finished repairs. Its ID is `FREDDIE-961M`.

On HUD-9250 the tool fills the owner's part. The owner's name, signature, date, and the lender and HUD blocks stay blank. The release amount copies the form's own sum.
