# Lender delivery

Local operation is the default. The following commands run from the skill's scripts folder. PROJECT is the project folder. N is the application number. FOLDER is the raw document folder. Use a separate private project folder outside the repository.

## Intake and review

1. Run `python3 inventory.py reserve FOLDER` (or use construction or contractor). Read the papers and classify each candidate, including unknown files. The filename scan is only a starting point.
2. Complete the project records described in data-format.md. Record required documents under required_documents even if they also appear on an invoice. Specify photos_required for mandatory completion photos. For each item record the eligible work, location, amount, vendor, document references, payment status and dates. Identify costs paid previously, excluded costs, unpaid balances, retainage and approved changes. Never assume the last draw was fully funded.
3. Run `python3 draw.py intake PROJECT N`. Review missing files, invoice evidence, change from the previous request and remaining funds. Resolve each STOP and make a decision on every REVIEW. Required evidence depends on the loan terms. A software check does not prove physical completion or bank clearance.

## New forms

Use `python3 template.py suggest FORM MAP.json`. It suggests matches for common named text fields and horizontal Excel label/value pairs. For a single reserve invoice use `--single-reserve`. Review totals carefully. A contractor payment, gross cost and lender advance can differ. Use `{loan.this_draw}` for a construction loan advance. A line with an invoice needs the matching line amount, such as `{line.1.amount}`.

Compare with `python3 draw.py values PROJECT N` and the actual blank. Record optional blanks and signature areas in by_hand. Resolve ambiguous labels, clear unresolved, and set review_required to false. Keep the form fingerprint. Add the map and form to project.json under lender_forms. Check every rendered field. Repeat this review when the lender changes a form.

For an unsigned static PDF, render a preview and measure the empty spaces. The suggestion file lists page dimensions. Set fields and positions on the same map. Coordinates are points from the lower left, with a 1-based page number, left edge, baseline, available width and font size. Example for a blank borrower line only:

```json
{"fields":{"Borrower":"{borrower}"},"positions":{"Borrower":[1,180,620,270,10]}}
```

Retain the other map keys. Never position text over a signature, initial, certification or existing entry. Only unrotated, uncropped pages with printable ASCII entries are supported in this mode. The tool detects entries overlapping each other. It cannot determine that the underlying area is empty. Confirm the placement on every page. For unsupported scans, protected forms or complex layouts obtain an editable version or complete those portions manually.

## Files and private links

Run `python3 draw.py build PROJECT N`. Review the private checklist, the lender's required signatures and the figures. Run `python3 draw.py deliver PROJECT N` for the verified build. This leaves the original output intact. Each delivery has its own directory. Only the Lender folder or its equivalent Lender.zip is intended for the recipient. The new package includes printed lender XLSX schedules and preserves bookmarks. The skill's own workbook is supplied separately because its figures are already in the request. Printing requires LibreOffice. Check widths, hidden sheets, print areas, macros, links and every total. Never distribute a workbook with sensitive hidden data. Macro-enabled forms need a reviewed macro-free copy for delivery.

The optional Drive command requires prior approval to upload these exact files and a preconfigured Google user account with Drive API access. The optional dependency is google-api-python-client (tested with 2.194.0). Install it separately in the same Python environment as the skill. Use an existing authorized account with Application Default Credentials and drive.file access. Do not put secrets in the project. No new cloud resources or paid subscriptions are required by the local workflow.

`python3 private_drive.py --upload-owner-only PROJECT N DELIVERY_FOLDER`

The command creates a new folder in My Drive, checks owner-only access, uploads the PDF and separate workbooks and compares Drive checksums. It returns an owner-only URL. Access is not granted to a lender. If verification fails, inspect the receipt and Drive for incomplete files before retrying. No automatic cleanup. A link alone does not grant access. Confirm the recipient, access level and authorization separately. Never turn on anyone-with-link access.

When using an existing connected storage app instead, create a new owner-only folder after the user approves upload. Verify permissions before uploading. Use only Lender/ contents. Check the uploaded files against files.json, verify access again and return the restricted URL. If access or checksums cannot be verified, report that and retain the local delivery. Do not send a message.
