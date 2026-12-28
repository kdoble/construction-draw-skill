# Data format

```
my-project/
  project.json            facts that stay the same
  draws/01/draw.json      costs or reserve lines for this draw
  draws/01/pay_app.json   contractor's application, if there is one
  draws/01/files/         invoices, photos, proof, signed waivers
  draws/01/out/           written by build
  draws/01/closed.json    written by close
```

Amounts are text, for example `"1250.00"`. Dates are `YYYY-MM-DD`. Retainage is a percent: `5`, not `0.05`. `true` and `false` have no quotes.

A field that the tool does not know is refused, so a typing mistake is never ignored. The full list is in `scripts/schema.py`. For your own notes, use a name that starts with `note` or `_`. The tool does not read those.

Every field with "reason" or "approved_by" in its name lets an item pass, or turns a STOP into a REVIEW. Write only what the user or a document says.

## project.json, construction and contractor

| Field | Notes |
|---|---|
| `type` | `construction` or `contractor` |
| `name`, `address`, `borrower`, `lender`, `loan_number`, `architect` | A contractor can write `owner` in place of `borrower`, and leave out the loan fields |
| `property` | `city`, `county`, `state` (two capital letters, the same as in `address`), `legal`, `residential` |
| `contractor` | `name`, `address`, `phone`, `work`, `contract_date`, `final` (true when this application pays the last of the contract, retainage included. The tool stops if money is still left), `retainage_escrow` {`bank`, `deposited`} for Tennessee |
| `loan` | `amount`, `equity`, `equity_first`, `minimum_draw`, `days_between_draws`. The minimum applies to positive lender proceeds after equity and includes any prior shortfall requested again. For a rehab holdback, `amount` is the holdback, not the whole loan |
| `retainage_required` | `work`, `stored`, `clause`. See `retainage.md` |
| `photos_required` | true if the lender asks for a photo of each construction cost |
| `budget[]` | `code`, `description`, `category` (hard, soft, contingency, reserve), `original` |
| `budget_stated_total` | the total printed on the budget paper. Leave it out if there is none |
| `starting_point` | when the job was already going: `draw` (number of the last draw that was sent), `period_to`, `equity` and `loan` (paid so far), `drawn[]` {`code`, `amount`} (so far, for each budget line), `invoices[]` {`vendor`, `invoice`, `amount`} (all that were billed before), `source` (the paper that these come from). The first draw folder is then the next number |
| `lender_forms[]` | `form`, `map`. Both files are in the project folder. See `lender-forms.md` |
| `budget_changes[]` | `from`, `to`, `amount`, `date`, `approved_by`, `reason`. Extra money: leave out `from` and set `new_money` true |
| `terms_change` | `approved_by`, `date`, `reason`. Only when the lender changes the loan, the equity, the first budget, the retainage or the required documents after draw 1. The date must not be before the last draw began |
| `cost_to_complete` | Owner estimate for remaining committed work, including all approved scope and excluding unused contingency and pending orders. An estimate below the undrawn budget excluding contingency needs `cost_to_complete_reason`. |
| `vendors[]` | `name`, `w9`, `coi_expires`, `work`, `address`, `phone`, `customer` (who hired them, if not the borrower), `paid_by` (whose check they get, if not the customer's), `lien_rights` (false for title, legal and similar. After a draw is closed, a change to false needs `terms_change`), `formerly` (a list of old names, when a vendor changed its name. Never remove a vendor that was paid), `related_party`, `final` (true when this draw makes the last payment. The waiver is then the final form, which gives up all lien rights. Set it back to false only if more work comes), `final_reason` (when earlier draws held retainage for this vendor: how that money was paid or where it is asked for) |
| `required_documents[]` | `name`, `clause`, and `draws` if only some draws need it |
| `official_forms[]` | IDs from `forms.py status` |
| `retainage_exception` | the reason a state limit does not apply |

## draw.json, construction

| Field | Notes |
|---|---|
| `number`, `period_from`, `period_to` | |
| `basis` | `invoiced`, `paid` or `cleared`. Bridge and private rehab loans usually repay, so use `paid` or `cleared` |
| `costs[]` | `vendor`, `invoice`, `invoice_date`, `code`, `amount`, `file`, `pay_app` true for the contractor's application, `payment` {`ref`, `date`, `cleared`, `file`, and `amount` when the check is not the same as the cost: the total of the check}, `photo`, `repeat_reason`, `paper_reason` (why the amount is more than any amount on the paper). One invoice on two budget lines is two costs with the same `invoice` and `file`. The tool compares their sum with the paper |
| `costs[].retainage` | dollars held back from this invoice, for a hard cost that is not on a pay application. `amount` is the rest. If nothing is held on purpose, write `no_retainage_reason` |
| `last_draw_paid` | when the lender paid less than the last draw asked: `loan_paid`, `reason`. If this draw asks for the rest again, `ask_again` true and `vendor`. If more than one company was paid short, use `split[]` {`vendor`, `amount`} in place of `vendor`. It is not for the first draw after `starting_point`: there, `loan` is already what the lender paid. If not, the borrower paid it |
| `costs[].credit_for` | for a credit: a negative `amount`, the number of the earlier invoice, and the same budget line. All credits together cannot be more than that invoice |
| `costs[].no_pay_app_reason` | why a contractor's cost is not on a pay application |
| `stated_total` | total from the source, tested against the lines. Leave it out if the source has none |
| `excluded[]` | `file`, `reason`, and `vendor`, `invoice`, `amount` if known. Files you left out |
| `documents[]` | `name`, and `file` or `sent_by` |
| `waivers[]` | `vendor`, `kind`, `for` (current or previous), `amount`, `through`, `signed`, `file` |
| `previous_paid[]` | vendors who confirmed the earlier payment arrived |
| `forms` | `{"HUD-92403": {"fields": {...}}}` |

## pay_app.json

`number`, `period_to`, `original_contract`, `previous_certificates`, `retainage` {`work`, `stored`}, `change_orders[]` {`number`, `description`, `amount`, `status`, `approved_by`, `date`}, `retainage_change` {`approved_by`, `date`, `reason`}, `lines[]` {`id`, `description`, `scheduled`, `previous`, `this_period`, `stored`, `change_order`, `retainage_work`, `retainage_stored`}. The last two are percents, for a line with its own rate.

`stored` is material on site and not installed. When it is installed, it moves to `this_period`. It never goes into `previous`.

### Stored materials

On each line with opening or closing inventory, add a `materials` object. Values are dollars. Example for $20,000 installed from the prior draw

```json
{"opening":"20000.00","purchased":"0.00","installed":"20000.00","evidence":"Site log PL-02","verified_by":"Example superintendent"}
```

Opening defaults to the prior line's closing stock. Enter opening explicitly when starting midway. Opening plus purchases less installations must equal `stored`. Include installed value once in current work. Identify each new purchase by a unique invoice or invoice line reference, and retain the source record. A person must check the reference, field quantities and actual installation. The software checks dollar movements and references.

### Change orders and forecast

Use `change_order: true` and `order_number` on each billed change, or use an ID like CO1 for order 1. Match the approved description. Split lines for an order must have the same scope and sign and add to the approved amount. Give each split a distinct line ID such as A and B and the same explicit order number. Keep original line descriptions stable. Keep pending orders on the register until explicitly approved or rejected.

The check report and READ_FIRST.txt show an owner scenario. By default the forecast uses undrawn costs excluding contingency, plus any signed contract amount above the total hard cost budget. An explicit owner estimate replaces that base. The scenario then adds pending increases once and excludes pending credits. It assumes contingency is available to cover these exposures. Check the actual funding source and any commitments outside the pay application. For a draw without a new pay application the last available register is used.

### Reserve installations

For completed unit replacements use a location such as `Units 204, 207` and list each installation. Spell out the units rather than using a range. Use building-qualified IDs where apartment numbers repeat. Each item code counts once per unit and each equipment or asset tag once across recorded installations.

```json
{"location":"Units 204, 207","quantity":2,"installations":[
  {"unit":"204","equipment_id":"AC-4001","photo":"204.jpg"},
  {"unit":"207","equipment_id":"AC-4002","photo":"207.jpg"}
]}
```

Photos go in the draw's files folder. A shared line photo triggers review when several units rely on it. Check the checklist against the actual photos and invoice. Missing photos follow the lender's photo requirement. Historical records without unit data cannot prove prior serial numbers. Common-area work and advances do not need invented unit records.

A contractor job (`type` contractor) also needs `draw.json`, with `number`, and `previous_paid` with the contractor's name after the last payment arrived. Without it, the unconditional waiver for the last payment is not written. `forms`, `excluded` and `documents` also work. List the contractor's signed waivers in `waivers`. The tool tests the amount, the kind and the dates. Waivers from subcontractors are not tracked there.

## Reserve jobs

`project.json`: `name`, `address`, `borrower`, `lender`, `loan_number`, `property` {`city`, `county`, `state`}, `required_documents[]` and `official_forms[]` as above, `type` reserve, `loan_date` (the day on which the loan closed. An older invoice is stopped), `program` (fannie, freddie, hud, other), `kind` (replacement_reserve, repair_escrow), `loan_balance`, `units`, `fha_number`, `initial_monthly_deposit` (HUD), `reserve` {`opening_balance`, `minimum_balance`, `minimum_request`, `days_between_requests`, `document_threshold`, `lien_waivers`}, `items[]` {`code`, `description`, `budget`, `deadline`}, `narrative`, `vendors`.

`reserve.lien_waivers` is true unless you write false. Write false only if the loan papers do not ask for waivers. `reserve.document_threshold` is the invoice size from which the tool asks for a waiver. Leave it out to use the program's own figure (see `reserve-draws.md`).

`draw.json`: `number`, `date`, `deposits` and `interest` since opening, `lender_balance`, `lender_balance_file`, `lender_balance_date`, `emergency`, `stated_total`, `excluded[]`, `waivers[]`, `documents[]`, `previous_paid[]`, `forms`, `lines[]` {`code`, `description`, `location`, `quantity`, `unit_price`, `labor`, `tax`, `freight`, `amount`, `vendor`, `invoice`, `invoice_date`, `completed`, `file`, `photo`, `payment`, `routine`, `why`, `approval`, `advance`, `bids[]` {`vendor`, `amount`, `file`}, `bid_reason`, `repeat_reason`, `paper_reason`, `energy_efficient`, `energy_reason`}.

`amount` = `quantity` x `unit_price` + `labor` + `tax` + `freight`. The tool stops the line if it does not. If the invoice gives one price for the job, use quantity 1 and that price.

## Terms that have no field

- **Contracted amounts.** The budget summary has no column for signed contracts. If the lender's form has one, take the figure from the contracts and put it in the form map.
- **Paid before this draw.** Use the closed draws. Their total is in the budget summary under "Earlier draws".
- **One draw each month.** Use `loan.days_between_draws` with 28.

## When a check stops something that is right

| Rule | Write |
|---|---|
| `invoice-looks-repeated`, `invoice-split`, `advance-and-payment`, `advance-already-paid`, `file-drawn-before` | `repeat_reason` on the line |
| `more-than-the-paper`, `payment-file-differs` | `paper_reason` on the line |
| `retainage-not-held` | `retainage` in dollars, or `no_retainage_reason` |
| `before-the-loan` | `approval` on the line, from the lender |
| `waiver-kind-differs`, `waiver-scope-differs`, `waiver-through-differs`, `paper-used-before` when only the words are the same | `paper_reason` on the waiver |
| `vendor-gone` | If the vendor is the same company, put it back. If its name changed, write the old name in `formerly` under the new name, and do not keep the old entry |

The finding then becomes a REVIEW and stays on the list for the lender. Write only what the user or a document says.
