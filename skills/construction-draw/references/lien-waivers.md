# Lien waivers

WARNING: Signing a lien waiver can give up your right to collect through a lien. Ask whether the lender requires its own form. If so, obtain that form instead of substituting this template. Check state law even when the lender supplies the form. Verify the amount, through date, unpaid retainage, exceptions and rights released. Check whether this is a progress or final waiver. Do not sign an unconditional waiver until the payment has cleared. No attorney has reviewed these templates. This tool does not give legal advice. If anything is unclear, consult your own attorney before signing or relying on a waiver.

## Forms set by law

| State | Law | Note |
|---|---|---|
| AZ | A.R.S. 33-1008 | |
| CA | Civ. Code 8132 to 8138 | |
| FL | Fla. Stat. 713.20 | The law gives this form, and a different waiver can still bind the person who signs it. One form for progress, one for final. The form does not say conditional or unconditional. It reads as if paid. Hold it until the money arrives |
| GA | O.C.G.A. 44-14-366 | Rights are treated as given up 90 days after signing, paid or not, unless an affidavit of nonpayment is filed. Witness and seal |
| MA | G.L. c. 254, s. 32 | Partial waiver, for claimants who recorded a notice of contract. The official text has no signature line, so the tool adds one |
| MI | MCL 570.1115 | Circle "does" or "does not" by hand |
| MS | Code 85-7-433 | Treated as paid 60 days after signing, unless the signer acts first. The form names an affidavit of nonpayment or a claim of lien. Section 85-7-419 also speaks of the affidavit and who must be told. Ask counsel which one is needed. Notary |
| MO | RSMo 429.016 | Residential final form only. It can bind the signer when unpaid, and reach later work under earlier agreements. Counsel should confirm that the property qualifies. The law says that name, title, address, telephone and date must stand beside the signature, so the tool adds those lines |
| NV | NRS 108.2457 | |
| TX | Prop. Code 53.284 | The progress forms speak of an attached statement or payment request, so attach it. Notary only for original contracts before 2022 |
| UT | Code 38-1a-802 | Takes effect when the check clears |
| WY | Stat. 29-10-101 | Notary. The official text contradicts itself on bounced payments. Ask counsel |

For other states and DC, no required form was found. That search has medium confidence. The tool writes a general form and says so.

## The order that protects both sides

1. With a draw for costs not paid yet: a **conditional** waiver for this draw from each vendor with lien rights.
2. Money arrives and clears.
3. With the next draw: an **unconditional** waiver for the earlier draw.

The last payment has no next draw. After it arrives, run `draw.py paid PROJECT N "VENDOR"`. It writes the unconditional waiver, final if the vendor was marked `final`.

When the owner has already paid the costs (`basis` paid or cleared, and reserve requests), there is one step: an **unconditional** waiver for this draw. The tool asks for that kind by itself. Paid means that the money is in the vendor's account. A check that was handed over and has not cleared is not enough. An advance on a HUD request is not paid yet, so no waiver is asked for.

An unconditional waiver signed before payment can give up rights for nothing.

## Text sources

The words of each form are the official words. On some state web pages, a caption such as "(date)" lands beside the wrong blank. The tool prints each caption beside its own blank.

Official text is in `waivers/source`, with address and date. Georgia is the 2020 act plus the one-word 2021 change. Georgia and Mississippi are compared with a private copy of the current code, because the states' own sites do not let a script read them.
