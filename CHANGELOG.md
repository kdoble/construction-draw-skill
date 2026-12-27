# Changelog

## Unreleased

- README rewritten, with pages from the sample packages
- A test compares the output, counts and image files named in the README with the real ones
- SECURITY.md names both scripts that use the network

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
