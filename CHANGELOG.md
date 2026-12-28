# Changelog

## 1.0.0-beta.1 (unreleased)

- Guided setup and a five-minute fictional lender draw with workbook, package and ZIP.
- Internal rehab reimbursements reconcile the register, invoices, bank extract and remaining commitments.
- Read-only Drive, Dropbox and Gmail discovery, local OCR and individual scan decisions. A human confirmation adds evidence to the rebuilt package. Other holds still apply.
- Funding history tracks partial receipts, direct payments and remaining amounts.
- Staged-file privacy checks, reviewed asset hashes, reporting templates and a release checklist.

### Earlier work

- README rewritten, with pages from the sample packages
- A test compares the output, counts and image files named in the README with the real ones
- SECURITY.md names both scripts that use the network
- After an outside audit:
  - A lender's workbook with an Excel error makes the whole package a DRAFT. Before, the package could look clean
  - A draw whose last build was a DRAFT cannot be closed
  - One check, one waiver or one bid cannot be counted twice
  - An amount in a row that the lender's total does not add is refused. So is a map that would erase a cell or leave out the amounts
  - A box that certifies something is never ticked
  - A deduction billed as work, earlier certificates below zero, and an amount such as 1$2 are refused
  - The loan date and the repair deadlines are loan terms. A starting point cannot hide a closed draw
  - If this repo changes a form or its entry in the register, the form needs a new check. A new edition of HUD-9250 with other boxes is not filled
  - Fannie Mae: a small invoice must be paid too. The size only decides which papers are needed
  - A final waiver is stopped while earlier retainage is not explained in `final_reason`
  - A copy of an invoice under another file name counts with the first. Two payments with one reference, such as ACH, are told apart by day and proof
  - An ordinary summary block under the lender's total can be filled. `not_in_total` in the map settles a doubtful place
  - Scripts in a PDF are taken out of the package
  - The parts have fixed versions

## 1.0.0

- Construction draws, contractor pay applications, replacement reserve and repair escrow requests
- Lien waivers for 12 states with required forms, and a general form for others
- Version check of every form against its official source, with a block on old or changed forms
- Every file is tested: it must open. A file used twice, or used in an earlier draw, is reported. When the PDF has text, the number and the amount are compared
- A field that the tool does not know is refused
- Closed draws lock their records and the files behind them
- HUD-9250 filled from the draw. Other official and lender forms through a field map
- A final waiver is stopped while any part of the contract is still not paid
- Places to sign on a lender's form are never filled
- The same bill under a second number, a second vendor name or a file saved again is reported. A vendor that was paid cannot leave the list or lose its lien rights without a reason
- The kind and the through date on a waiver are read from the paper
- Work billed past a reduced contract is stopped
- One setup command. It makes a private Python and checks the forms
- A lender's own form is filled again on each build, with the figures of that draw
- A job can start in the middle, from the last draw that was sent
- A short payment by the lender is carried correctly into the next draw
- Retainage on invoices that are not on a pay application
- `draw.py paid` writes the unconditional waiver after the money arrives
- Only a package that was built from the present files can be closed
