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

Amounts are text, for example `"1250.00"`. Dates are `YYYY-MM-DD`. Retainage is a percent: `5`, not `0.05`.

## project.json, construction and contractor

| Field | Notes |
|---|---|
| `type` | `construction` or `contractor` |
| `name`, `address`, `borrower`, `lender`, `loan_number`, `architect` | |
| `property` | `city`, `county`, `state` (two letters), `legal`, `residential` |
| `contractor` | `name`, `contract_date`, `retainage_escrow` {`bank`, `deposited`} for Tennessee |
| `loan` | `amount`, `equity`, `equity_first`, `minimum_draw` |
| `budget[]` | `code`, `description`, `category` (hard, soft, contingency, reserve), `original` |
| `budget_changes[]` | `from`, `to`, `amount`, `date`, `approved_by`, `reason` |
| `vendors[]` | `name`, `w9`, `coi_expires`, `work`, `address`, `customer`, `lien_rights` (false for title, legal and similar), `related_party`, `final` |
| `required_documents[]` | `name`, `clause`, and `draws` if only some draws need it |
| `official_forms[]` | IDs from `forms.py status` |
| `retainage_exception` | the reason a state limit does not apply |

## draw.json, construction

| Field | Notes |
|---|---|
| `number`, `period_from`, `period_to` | |
| `basis` | `invoiced`, `paid` or `cleared`. Bridge and private rehab loans usually repay, so use `paid` or `cleared` |
| `costs[]` | `vendor`, `invoice`, `invoice_date`, `code`, `amount`, `file`, `pay_app` true for the contractor's application, `payment` {`ref`, `date`, `cleared`, `file`}, `photo`, `repeat_reason` |
| `stated_total` | total from the source, tested against the lines |
| `cost_to_complete` | if the owner has a better figure than budget left |
| `documents[]` | `name`, and `file` or `sent_by` |
| `waivers[]` | `vendor`, `kind`, `for` (current or previous), `amount`, `through`, `signed`, `file` |
| `previous_paid[]` | vendors who confirmed the earlier payment arrived |
| `forms` | `{"HUD-92403": {"fields": {...}}}` |

## pay_app.json

`number`, `period_to`, `original_contract`, `previous_certificates`, `retainage` {`work`, `stored`}, `change_orders[]` {`number`, `description`, `amount`, `status`}, `lines[]` {`id`, `description`, `scheduled`, `previous`, `this_period`, `stored`, `change_order`, `retainage`}.

`stored` is material on site and not installed. When it is installed, it moves to `this_period`. It never goes into `previous`.

## Reserve jobs

`project.json`: `type` reserve, `program` (fannie, freddie, hud, other), `kind` (replacement_reserve, repair_escrow), `loan_balance`, `units`, `fha_number`, `reserve` {`opening_balance`, `minimum_balance`, `minimum_request`, `document_threshold`, `lien_waivers`}, `items[]` {`code`, `description`, `budget`, `deadline`}, `narrative`, `vendors`.

`draw.json`: `number`, `date`, `deposits` and `interest` since opening, `lender_balance`, `emergency`, `lines[]` {`code`, `description`, `location`, `quantity`, `unit_price`, `labor`, `tax`, `amount`, `vendor`, `invoice`, `invoice_date`, `completed`, `file`, `photo`, `payment`, `routine`, `why`, `approval`, `advance`, `bids`, `energy_efficient`, `energy_reason`}.
