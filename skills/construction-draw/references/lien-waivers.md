# Lien waivers

Have your own attorney review every lien waiver before anyone signs it or relies on it. This tool does not give legal advice. Lien laws differ by state and can change.

## Forms set by law

| State | Law | Note |
|---|---|---|
| AZ | A.R.S. 33-1008 | |
| CA | Civ. Code 8132 to 8138 | |
| FL | Fla. Stat. 713.20 | One form for progress, one for final. The form does not say conditional or unconditional. It reads as if paid. Hold it until the money arrives |
| GA | O.C.G.A. 44-14-366 | Rights are treated as given up 90 days after signing, paid or not, unless an affidavit of nonpayment is filed. Witness and seal |
| MA | G.L. c. 254, s. 32 | Partial waiver, for claimants who recorded a notice of contract. The official text has no signature line, so the tool adds one |
| MI | MCL 570.1115 | Circle "does" or "does not" by hand |
| MS | Code 85-7-433 | Treated as paid 60 days after signing, unless an affidavit or lien is filed. Notary |
| MO | RSMo 429.016 | Residential final form only. The law says that name, title, address, telephone and date must stand beside the signature, so the tool adds those lines |
| NV | NRS 108.2457 | |
| TX | Prop. Code 53.284 | Notary only for original contracts before 2022 |
| UT | Code 38-1a-802 | Takes effect when the check clears |
| WY | Stat. 29-10-101 | Notary. The official text contradicts itself on bounced payments. Ask counsel |

For other states and DC, no required form was found. That search has medium confidence. The tool writes a general form and says so.

## The order that protects both sides

1. With a draw for costs not paid yet: a **conditional** waiver for this draw from each vendor with lien rights.
2. Money arrives and clears.
3. With the next draw: an **unconditional** waiver for the earlier draw.

The last payment has no next draw. After it arrives, run `draw.py paid PROJECT N "VENDOR"`. It writes the unconditional waiver, final if the vendor was marked `final`.

When the owner has already paid the costs (`basis` paid or cleared, and reserve requests), there is one step: an **unconditional** waiver for this draw. The tool asks for that kind by itself.

An unconditional waiver signed before payment can give up rights for nothing.

## Text sources

The words of each form are the official words. On some state web pages, a caption such as "(date)" lands beside the wrong blank. The tool prints each caption beside its own blank.

Official text is in `waivers/source`, with address and date. Georgia is the 2020 act plus the one-word 2021 change. Georgia and Mississippi are compared with a private copy of the current code, because the states' own sites do not let a script read them.
