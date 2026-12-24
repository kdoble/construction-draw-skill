# Retainage

## The rate in the loan and the contract

Put it in `project.json`: `"retainage_required": {"work": 5, "stored": 5, "clause": "Loan agreement 4.3"}`. Use 0 only when the papers say none. If the loan and the contract differ, use the higher rate and ask.

| What the pay application shows | Result |
|---|---|
| No `retainage_required` in the project | STOP |
| Any line below the required rate | STOP. It becomes REVIEW when `retainage_change` in `pay_app.json` names who approved it, the date and the reason |
| Any line above the required rate | REVIEW |
| Any line above the state limit below | STOP, unless `retainage_exception` gives a reason |

## Costs with no pay application

An invoice for construction work that is not on a pay application must hold retainage too. Write the dollars held in `retainage` on the cost, and the rest in `amount`. When the loan or contract holds nothing on that item, write `no_retainage_reason`.

## The last application: release the retainage

1. Ask the user who approved the release, the date and the reason. The lender approves it on a loan. The owner approves it on a contractor job. **Never write an approval that you did not see.**
2. Set `retainage` to 0 for `work` and `stored` in `pay_app.json`. Write the approval in `retainage_change`. Do not change `retainage_required`.
3. Set `final` to true for the contractor. The tool then writes the final waiver. It stops if any part of the contract is still not paid.
4. With no approval, keep the retainage and leave `final` false. The release goes in a later application.

Each line then shows as REVIEW with the approval beside it. That is correct.

## State limits the tool tests

| State | Limit | Law | Scope to confirm |
|---|---|---|---|
| TN | 5% | Code 66-34-103 | Escrow at $500,000 and over: the pay application must name the bank and the amount deposited (66-34-104) |
| CA | 5% | Civ. Code 8811 | Contracts from 2026-01-01. Exceptions exist |
| CO | 5% | C.R.S. 38-46-103 | Contract size |
| MA | 5% | G.L. c. 149, s. 29F | Contracts of $3,000,000 and over |
| MN | 5% | Stat. 337.10 | |
| MT | 5% | MCA 28-2-2110 | |
| NV | 5% | NRS 624.609 | |
| NY | 5% | Gen. Bus. Law 756-c | Contract size |
| OR | 5% | ORS 701.420 | |
| WA | 5% | RCW 60.30.010 | |
| TX | Owner reserves 10% | Prop. Code 53.101 | Shown as REVIEW |

**Not checked by `forms.py`.** These came from one review in December 2026. Other states show "not checked". Later amendments in TN, CO, NY, CT, UT and NM were not fully confirmed. If the limit matters to the draw, read the statute.
