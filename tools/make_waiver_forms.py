"""Turn the official waiver texts into fill-in forms. Run after a source changes.

It only (1) drops the listed instruction phrases, (2) puts {field} tokens on blanks,
(3) sets line breaks. tests/test_waivers.py proves no other word moved.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1] / "skills/construction-draw/waivers"
BLANK = re.compile(r"_{50,}(?:\s_{50,})+|_{2,}|\.{4,}")
S, D, C, T = "sign_name", "sign_date", "claimant", "sign_title"
MIDS = "check_from amount claimant"

# form: (instruction phrases to drop, [(official phrase, replacement with tokens)], tokens for blanks in order, break before)
AZ_B = ["Project:", "Job No.:", "On receipt", "The undersigned", "This release covers", "and does hereby", "Dated:", "Date:", "By:", "{sign_title}", "Notice:"]
AZ_DROP = ["(Each unconditional waiver shall contain the following language in type at least as large as the largest type otherwise on the document:)",
           "(Each unconditional waiver shall contain the following language, in type at least as large as the largest type otherwise on the document:)"]
CA_B = ["NOTICE:", "NOTICE TO CLAIMANT:", "Identifying Information", "Name of", "Job Location:", "Owner:", "Through Date:", "Conditional Waiver and Release", "Unconditional Waiver and Release",
        "This document", "Maker of Check:", "Amount of Check:", "Check Payable to:", "Exceptions", "(1)", "(2)", "(3)", "(4)", "Date(s) of", "Amount(s) of", "Disputed claims",
        "Signature Claimant's", "Claimant's Signature:", "Claimant's Title:", "Date of Signature:"]
def ca(*extra):
    lab = [("Name of Claimant:", "{claimant}"), ("Name of Customer:", "{customer}"), ("Job Location:", "{location}"), ("Owner:", "{owner}"),
           ("Through Date:", "{through}"), ("Maker of Check:", "{check_from}"), ("Amount of Check: $", "{amount}"), ("Check Payable to:", "{claimant}"),
           ("extras in the amount of: $", "{disputed}"), ("Claimant's Signature:", "{sign_name}"), ("Claimant's Title:", "{sign_title}"), ("Date of Signature:", "{sign_date}")]
    return [(a, f"{a} {b}") for a, b in lab]
GA_B = ["AND PAYMENT BOND RIGHTS UPON", "STATE OF GEORGIA", "COUNTY OF {county}", "THE UNDERSIGNED MECHANIC", "{property}", "(DESCRIBE THE PROPERTY UPON", "UPON THE RECEIPT",
        "GIVEN UNDER", "{sign_name}", "{sign_title}", "{witness}", "{witness_address}", "NOTICE:", "PURSUANT TO", "THE ABOVE FACTS", "SWORN TO", "{notary}", "WITHIN SEVEN"]
MS_P = [("(DESCRIBE THE PROPERTY UPON", "{property} (DESCRIBE THE PROPERTY UPON")]  # the official text leaves this line for the description
MS_B = ["STATE OF MISSISSIPPI", "COUNTY OF {county}", "THE UNDERSIGNED MECHANIC", "{property}", "(DESCRIBE THE PROPERTY UPON", "UPON THE RECEIPT OF THE SUM", "PURSUANT TO", "THE ABOVE FACTS",
        "{sign_name}", "BY: {", "ITS: {", "SWORN TO", "{notary}", "NOTICE:", "WITHIN TWO"]
MI_B = ["My/our contract", "I/we have a contract", "This waiver", "If the improvement", "{sign_name}", "Signed on:", "Address:", "Telephone:", "DO NOT SIGN"]
NV_B = ["UPON PROGRESS", "UPON FINAL", "Property Name:", "Property Location:", "Undersigned’s Customer:", "Invoice/Payment", "Payment Amount:", "Payment Period:", "Amount of Disputed",
        "Upon receipt", "The undersigned has been paid", "This release covers", "Dated:", "{claimant_sign}", "By:", "Its:", "Notice:"]
NV_DROP = ["(Each unconditional waiver and release must contain the following language, in type at least as large as the largest type otherwise on the document:)"]
TX_B = ["This document waives", "UNCONDITIONAL WAIVER", "Project {", "Job No.", "On receipt", "The signer of", "This release covers", "Before any recipient", "The signer warrants", "Date {", "{claimant_sign}", "By {", "{sign_title}"]
TX_DROP = ["; and (2) below the notice, read:"]
UT_B = ["Property Name:", "Property Location:", "Undersigned's Customer:", "Invoice/Payment", "Payment Amount:", "Payment Period:", "To the extent", "(1)", "(2)", "This waiver and release applies",
        "The undersigned warrants", "Dated:", "{claimant_sign}", "By:", "Its:"]
SIG = "claimant_sign sign_name sign_title"
ga = "county customer work project city county owner property"
ms = "county customer work project city county owner"
sigms = "sign_name print_name sign_title notary_day notary_month notary_year notary"
FORMS = {
 "AZ_conditional_progress": ([], [], f"project job_no check_from amount claimant owner location customer through sign_date {SIG}", AZ_B),
 "AZ_conditional_final": ([], [], f"project job_no check_from amount claimant owner location customer disputed sign_date {SIG}", AZ_B),
 "AZ_unconditional_progress": (AZ_DROP[1:], [], f"project job_no amount customer owner location customer through sign_date {SIG}", AZ_B),
 "AZ_unconditional_final": (AZ_DROP[:1], [], f"project job_no customer owner location disputed sign_date {SIG}", AZ_B),
 "CA_conditional_progress": (["7/1/12"], ca(), "unpaid_waiver_dates unpaid_waiver_amounts", CA_B),
 "CA_conditional_final": (["7/1/12"], ca(), "", CA_B),
 "CA_unconditional_progress": (["7/1/12"], ca(), "amount", CA_B + ["${amount}"]),
 "CA_unconditional_final": (["7/1/12"], ca(), "", CA_B),
 "FL_progress": ([], [("the sum of $ ,", "the sum of $ {amount},"), ("through (insert date)", "through {through}"), ("(insert the name of your customer)", "{customer}"),
     ("(insert the name of the owner)", "{owner}"), ("(description of property)", "{property}"), ("DATED on , (year) . (Lienor) By:", "DATED on {sign_date}. {claimant} (Lienor) By: {sign_name}")], "",
     ["UPON PROGRESS", "The undersigned", "{property}", "This waiver", "DATED", "{claimant}", "By:"]),
 "FL_final": ([], [("the amount of $ ,", "the amount of $ {amount},"), ("(insert the name of your customer)", "{customer}"),
     ("(insert the name of the owner)", "{owner}"), ("(description of property)", "{property}"), ("DATED on , (year) . (Lienor) By:", "DATED on {sign_date}. {claimant} (Lienor) By: {sign_name}")], "",
     ["UPON FINAL", "The undersigned", "{property}", "DATED", "{claimant}", "By:"]),
 "GA_interim_waiver": ([], [], f"{ga} amount through sign_day sign_month_year sign_year sign_name sign_title witness witness_address", GA_B),
 "GA_final_waiver": ([], [], f"{ga} amount sign_day sign_month_year sign_year sign_name sign_title witness witness_address", GA_B),
 "GA_affidavit_of_nonpayment": ([], [], "county customer work project city county owner property waiver_date waiver_year amount unpaid sign_day sign_month_year sign_year sign_name witness notary", GA_B),
 "MA_partial_waiver_and_subordination": (["The giving of a partial waiver and subordination of lien by any contractor under this section shall not affect the lien rights of any other person claiming a lien under any section of this chapter."],
     [("day of , .", "day of {sign_month_year}."), ("owned by ,", "owned by {owner},")],
     "sign_date county app_no owner contractor lender ma1 ma2 ma3 ma4 ma5 ma6 ma7 amount ma9 disputed customer project city county amount_words amount app_date through sign_day",
     ["COMMONWEALTH OF MASSACHUSETTS:", "{county} COUNTY", "Application for Payment No:", "OWNER:", "CONTRACTOR:", "LENDER/", *[f"{i}. " for i in range(1, 11)], "The undersigned who", "(a) ", "(b) ", "Signed under"]),
 "MI_partial_conditional": (["(b)"], [], f"customer work property amount through sign_name _ sign_date address _ phone", MI_B),
 "MI_partial_unconditional": (["(a)"], [], f"customer work property amount through sign_name _ sign_date address _ phone", MI_B),
 "MI_full_conditional": (["(d)"], [], f"customer work property amount sign_name _ sign_date address _ phone", MI_B),
 "MI_full_unconditional": (["(c)"], [], f"customer work property sign_name _ sign_date address _ phone", MI_B),
 "MO_unconditional_final_residential": (["Claimant's legal name and the name, title or position, address, and telephone number of the person executing the unconditional final lien waiver on behalf of claimant shall be typed or legibly printed immediately above or below the signature, and the date that the document was signed shall be typed or legibly printed immediately adjacent to the signature."],
     [("Claimant (provide legal name and address of Claimant)", "Claimant {claimant}, {address},"), ("(Provide legal description of the Property)", "{property}")], "", ["FOR RESIDENTIAL", "Claimant {", "{property}"]),
 "MS_interim_waiver": ([], MS_P, f"{ms} amount through {sigms}", MS_B),
 "MS_final_waiver": ([], MS_P, f"{ms} amount {sigms} {sigms}", MS_B),
 "MS_affidavit_of_nonpayment": ([], MS_P, f"{ms} waiver_date waiver_year amount {sigms}", MS_B),
 "NV_conditional_progress": ([], [], f"project location customer app_no amount sign_date {SIG}", NV_B),
 "NV_conditional_final": ([], [], f"project location customer app_no amount period disputed sign_date {SIG}", NV_B),
 "NV_unconditional_progress": (NV_DROP, [], f"project location customer app_no amount sign_date {SIG}", NV_B),
 "NV_unconditional_final": (NV_DROP, [], f"project location customer app_no amount disputed sign_date {SIG}", NV_B),
 "TX_conditional_progress": ([], [], f"project job_no check_from amount claimant owner location work customer sign_date {SIG}", TX_B),
 "TX_conditional_final": ([], [], f"project job_no check_from amount claimant owner location work customer sign_date {SIG}", TX_B),
 "TX_unconditional_progress": (TX_DROP, [], f"project job_no amount customer owner location work customer sign_date {SIG}", TX_B),
 "TX_unconditional_final": (TX_DROP, [], f"project job_no customer owner location work sign_date {SIG}", TX_B),
 "UT_conditional_progress": ([], [], f"project location customer app_no amount period sign_date claimant_sign _ sign_name _ sign_title", UT_B),
 "UT_final": ([], [], f"project location customer app_no amount sign_date claimant_sign _ sign_name _ sign_title", UT_B),
 "WY_lien_waiver": (["(b) The form for waiver of a lien shall be completed in substantially the following form:"], [],
     "customer project claimant sign_date amount retainage unpaid sign_name sign_title sign_date notary_state notary_county notary_day notary_month notary_year print_name authority claimant notary",
     ["Note to lien claimant:", "LIEN WAIVER", "TO:", "PROJECT:", "FROM:", "DATE:", "PAYMENT:", "In consideration", "By:", "subcontractor/", "Title:", "Date:", "STATE OF", ")ss.", "COUNTY OF",
      "This instrument", "IN WITNESS", "{notary}", "My Commission", "Seal:"]),
}


def clean(name):
    """Official text as one line, without statutory quote marks."""
    raw = (ROOT / "source" / f"{name}.txt").read_text(encoding="utf-8")
    text = raw.split("----- FORM TEXT BELOW -----", 1)[1]
    if name[:2] in ("TX", "UT"):
        text = text.replace('"', "")
    if name[:2] == "GA":
        text = text.strip().strip("'")
    return " ".join(text.split())


def make(name):
    drops, swaps, order, breaks = FORMS[name]
    text = clean(name)
    for d in drops:
        text = text.replace(d, " ")
    for a, b in swaps:
        if a not in text and name[:2] != "CA":
            raise SystemExit(f"{name}: phrase not found: {a}")
        text = text.replace(a, b, 1)
    keys = order.split()
    blanks = BLANK.findall(text)
    if len(blanks) != len(keys):
        raise SystemExit(f"{name}: {len(blanks)} blanks, {len(keys)} keys")
    it = iter(keys)
    text = BLANK.sub(lambda m: "" if (k := next(it)) == "_" else " {" + k + "} ", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\$ \{", "${", text)
    text = re.sub(r"\} ([,.;)])", r"}\1", text)
    text = re.sub(r"\( \{", "({", text)
    for b in sorted(set(breaks), key=len, reverse=True):
        text = re.sub(r"(?<!\n)(?<![\w{])" + re.escape(b), lambda m: "\n" + m.group(0), text, count=1 if b.startswith("COUNTY OF") else 0)
    return "\n".join(x.strip() for x in text.split("\n") if x.strip()) + "\n"


if __name__ == "__main__":
    for n in FORMS:
        (ROOT / "forms" / f"{n}.txt").write_text(make(n), encoding="utf-8")
    print(len(FORMS), "forms")
