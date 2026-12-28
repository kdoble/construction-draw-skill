# Where is the money?

After closing a submitted request, record funding separately. The AI maintains one private `funding.json` beside `project.json`. Keep a copy before changes. Keep the register, bank evidence and Excel reports out of the shared lender folder. No bank connection is required. Entries are user supplied and the skill cannot verify a deposit with the bank.

## Example

For the Birch sample, the borrower asked for $8,874. The servicer approved $8,374. A $6,000 deposit and $1,874 direct payment leave $500 approved but unpaid and $500 awaiting approval.

```json
{
  "1": {
    "submitted": "2026-04-01",
    "approved_on": "2026-04-03",
    "approved": "8374.00",
    "receipts": [
      {"date": "2026-04-06", "amount": "6000.00", "reference": "ACH-4001"},
      {"date": "2026-04-10", "amount": "1874.00", "reference": "CHK-4002", "direct_to": "Example Appliance Supply"}
    ],
    "reason": "Inspection hold of $500 and approved installment of $500 still due",
    "withheld": {"1": "1000.00"}
  }
}
```

From the scripts folder run `python3 funding.py PROJECT PROJECT/Funding-01.xlsx`. Use a new filename each time. The workbook is a snapshot. Update the register and regenerate it when funds move.

## What to collect

* Start each draw with the actual submission date and reason such as Awaiting decision. Use the draw number without leading zeros. Omitted draws show as untracked. Opening balances have no individual records. A construction request uses lender proceeds including any carry, excluding equity. Reserve requests and contractor applications use the closed total.
* Add the current written approval and date together. Zero is a decision. Leave both out while pending. Record each cleared receipt once with date, amount and a unique reference. Identify direct payments with the payee. For a shared deposit use distinct documented allocation references and reconcile their sum to the deposit. Use no account numbers. One current approval per request is supported. Preserve the original approval date when updating cumulative approvals only if it covers the receipts. Escalate reversals or complex amendments for manual reconciliation.
* Document the reason for every open balance. Days count from submission in calendar days. Open to resolve excludes borrower-covered amounts and shortages already requested again in a closed draw. Request less paid always shows the original gap. Untracked rows have unknown balances. Never present a partial register as total exposure.
* For construction, confirm the funding order from the agreement. For a settled shortfall, enter the actual loan proceeds in the following draw's `last_draw_paid`. Set `ask_again` true with the vendor allocation for a resubmission, or false with proof of full owner coverage in the short draw's `owner_reference` in funding.json. A pending payment, mixed resolution or later reversal requires reconciliation before carrying forward. No automatic new request is made.
* For reserves allocate the total unpaid amount by one-based closed cost line in `withheld` before the next request. Update it on each payment and remove it when fully paid. Match the updated reserve balance to the statement. The duplicate invoice checks remain in place. The original Birch statement assumes full funding and will flag the $1,000 discrepancy in this example.
* Activity after the next reserve request or balance date cannot be deducted from that balance. Construction uses the following submission date when recorded, otherwise its period end. Resolve timing differences before issuing another package. Keep prior entries intact. Legacy draws without register entries retain their original roll-forward assumptions.
* Funding does not establish that a contractor or subcontractor received cleared funds. Confirm payment separately before preparing any waiver. Use the lender's required form when supplied and review the waiver warning.
