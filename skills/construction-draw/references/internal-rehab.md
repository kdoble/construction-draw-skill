# Internal rehab reimbursements

Use this route when an owner requests a transfer from a designated account. Confirm whether a lender form, waiver, retainage or other condition applies first. A lender-controlled request belongs in the applicable lender workflow. This route creates a local review package and an unsent email. It cannot authorize a payment.

## Prepare a private project folder

Start with a copy of `examples/internal-rehab` outside the repository. Replace the example records with the owner's data. Preserve original documents. The fictional example requests $4,000, includes two installments against an earlier deposit, and projects $2,350 of cash after obligations.

1. Obtain the dated purchase and payment log with history, a separate current payment register, approved budget by code, closing advance, prior draws, current cash balance and unpaid obligations. Use the same cutoff for each. Ask about fees outside the commitments. Do not assume a missing fee is zero.
2. Export CSV in UTF-8 or XLSX with values only. Keep one header row, exclude narrative and totals, and retain the two source exports. Use `log` and `register` in rehab.json with `file`, optional `sheet`, `header` (one-based), and `columns` such as `{"ref":"Payment number","paid":"Disbursed"}`. The example files show canonical headings. Two different sheets of the same workbook also work.
3. Include id, date, draw, vendor, code, reference, invoice, PO amount and amount paid in the log. A purchase contributes to committed cost once. A payment contributes to paid cost once. An entry may contain both. Keep the PO amount blank on later installments. Every payment needs a draw number. Include prior payment lines, even when the corresponding PO predates this period. Use ISO or US dates and dollar values with no fractions of a cent.
4. The separate register needs date, vendor, code, reference, amount paid and cleared (Yes or No) for each payment allocation. Include the draw column for multi-period exports. Split checks should have matching allocations in both sources. The check PDF covers the full payment. Have a person investigate identical repeated lines.
5. In `allocations`, map each current log row ID to the invoice's whole `total`, including prior installments. One total per vendor and invoice is enough. For a generic label use `invoice` with the actual receipt reference. Correct earlier aliases with documented IDs in the export or allocation map. Compare vendor spelling and identifiers across periods. Missing prior references, cumulative overpayments and reused payment numbers hold the package.
6. Copy authorized source PDFs under `files/invoices` named by vendor and invoice, and `files/payments` named by reference. Subfolders are searched. Or specify `file` and `payment_file` per allocation relative to `files`. Only matched originals enter the combined PDF. Images, scans and ambiguous records need review. For a scan retain the original and supply a searchable PDF verified against it. Review the vendor, amount, reference, clearance, page completeness and payee manually. A textual match cannot authenticate a document. No cloud links are created or followed.

## Reconcile the balances

When available, add a third independent export under `bank` using the same file and column settings. Include one row per check or electronic payment, with reference, vendor, date and the full positive debit in Amount Paid. Use the issue or posting date through the cutoff. The optional `bank_payees` object maps documented bank payee names to their log equivalents. The Payment tie-out tab identifies missing entries, date conflicts, swapped payees and differences including partially reimbursed checks. The review does not change source amounts. A register posting alone does not prove clearance.

Enter the request under `requested`, independent controls under `budget_total`, `ordered_total`, `paid_total` and `drawn_total`, and approved amounts in `budget`. This workflow assumes prior transfers equal historical reimbursable payments plus the `advance`. Investigate any difference. The advance affects draws but does not increase costs. `cash_before` is the actual balance immediately before transfer. `uncommitted_fees` includes only fees outside purchase orders.

Net pending is orders less payments. Gross pending sums positive unpaid amounts by vendor and code. This is an estimate when a vendor has multiple orders. An optional `outstanding` list of objects with `item` and signed `amount` can supply a more precise open-item schedule. It must agree with net pending. Credits remain separate from gross obligations. Resolve unapplied payments, vendor aliases and credits before relying on cash projections. Cash and remaining draw authority may differ due to account activity. A difference stays visible for reconciliation.

## Run and inspect

```text
python3 skills/construction-draw/scripts/draw.py rehab PROJECT 2
```

Use the actual draw number from `rehab.json`. Each run creates a separate review folder. Inspect the workbook, request PDF, bookmarked package, evidence index, Review.txt and email draft. A HOLD is incomplete. Exit status 1 means open items, 2 means input or processing failure. Status 0 means ready for human review only. LibreOffice recalculation is required to clear the workbook check. The process does not close a draw, post accounting entries, send email, sign documents or move funds.
