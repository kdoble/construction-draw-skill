"""Pick and fill lien waivers. Official form text is never reworded.

Signature, signer name, title, signing date and notary blanks always stay blank.
"""
from __future__ import annotations

import re
from pathlib import Path

from engine import DrawError, money

# Goes beside the waivers, never on them: several states set the exact words of the form.
DISCLAIMER = "WARNING: Signing a lien waiver can give up your right to collect through a lien. Ask whether the lender requires its own form. If so, obtain that form instead of substituting this template. Check state law even when the lender supplies the form. Verify the amount, through date, unpaid retainage, exceptions and rights released. Check whether this is a progress or final waiver. Do not sign an unconditional waiver until the payment has cleared. No attorney has reviewed these templates. This tool does not give legal advice. If anything is unclear, consult your own attorney before signing or relying on a waiver."

FORMS = Path(__file__).parents[1] / "waivers" / "forms"
STATUTORY = {"AZ", "CA", "FL", "GA", "MA", "MI", "MS", "MO", "NV", "TX", "UT", "WY"}
BY_HAND = {"sign_name", "sign_date", "sign_title", "sign_day", "sign_month_year", "sign_year", "print_name", "witness", "witness_address",
           "notary", "notary_day", "notary_month", "notary_year", "notary_state", "notary_county", "authority"}
HOLD = "This form reads as if payment was made. The signer should hold it until the money arrives, or trade it for the check."
CITES = {"AZ": "A.R.S. 33-1008", "CA": "Cal. Civ. Code 8132 to 8138", "FL": "Fla. Stat. 713.20", "GA": "O.C.G.A. 44-14-366", "MA": "M.G.L. c. 254, s. 32",
         "MI": "MCL 570.1115", "MO": "RSMo 429.016", "MS": "Miss. Code 85-7-433", "NV": "NRS 108.2457", "TX": "Tex. Prop. Code 53.284",
         "UT": "Utah Code 38-1a-802", "WY": "Wyo. Stat. 29-10-101"}

GENERIC = {
 "conditional_progress": "This waiver takes effect only when the claimant receives ${amount} in cleared funds.\nOnce that happens, the claimant gives up its lien and payment claims on this property for work and materials supplied through {through}, up to that amount and no more.",
 "unconditional_progress": "The claimant has received ${amount}.\nThe claimant gives up its lien and payment claims on this property for work and materials supplied through {through}, up to that amount and no more.",
 "conditional_final": "This waiver takes effect only when the claimant receives the final payment of ${amount} in cleared funds.\nOnce that happens, the claimant gives up all lien and payment claims on this property, except disputed claims of ${disputed}.",
 "unconditional_final": "The claimant has received its final payment of ${amount}.\nThe claimant gives up all lien and payment claims on this property, except disputed claims of ${disputed}."}
KEEP = ("This is an express limit on the waiver. It does not cover retainage, unpaid change orders, disputed amounts, or work supplied after the date above. "
        "It does not cover any other project.")

# On the states' web pages, a caption printed under a blank lands in the wrong place in the text. This puts each
# caption back beside its blank. The words stay the same: tests/test_waivers.py proves it.
LAYOUT = {
 "AZ": [("${amount} payable to {claimant} (amount of check) (payee", "${amount} (amount of check) payable to {claimant} (payee"),
        ("{through} only and does not cover any retention, (date) pending", "{through} (date) only and does not cover any retention, pending"),
        ("{owner} located at {location} (owner) (job description)", "{owner} (owner) located at {location} (job description)")],
 "CA": [(" Signature\nClaimant's Signature", "\nSignature\nClaimant's Signature")],
 "MI": [("{customer} to (other contracting party) provide", "{customer} (other contracting party) to provide"), ("{through}. (date)", "{through} (date)."),
        ("does does not cover", "does / does not cover"), ("{sign_date}\nAddress: {address} (date)", "{sign_date} (date)\nAddress: {address}")]}

# RSMo 429.016 sets no signature lines, but says what must stand beside the signature.
# The Massachusetts text ends at the date and also needs a place to sign.
SIGN_BLOCK = {"MA": "\nFirm: {claimant}\nSignature: {sign_name}\nName and title: {sign_title}",
              "MO": "\nClaimant: {claimant}\nSignature: {sign_name} Date signed: {sign_date}\nPrinted name: {print_name}\nTitle or position: {sign_title}\nAddress: {address}\nTelephone: {phone}"}


def form_text(form: str) -> str:
    text = (FORMS / f"{form}.txt").read_text(encoding="utf-8").strip()
    for old, new in LAYOUT.get(form[:2], []):
        text = text.replace(old, new)
    return text + SIGN_BLOCK.get(form[:2], "")


def select(state: str, kind: str, scope: str, project: dict) -> tuple[str | None, list[str]]:
    """Return (form name or None for the general form, notes for the user)."""
    state = str(state or "").upper()
    if not re.fullmatch(r"[A-Z]{2}", state):
        raise DrawError("property.state must be a two letter state code")
    if kind not in ("conditional", "unconditional") or scope not in ("progress", "final"):
        raise DrawError("a waiver must be conditional or unconditional, and progress or final")
    prop = project.get("property", {})
    if state in ("AZ", "CA", "NV"):
        return f"{state}_{kind}_{scope}", []
    if state == "TX":
        date = str(project.get("contractor", {}).get("contract_date") or "")
        note = [] if date >= "2022-01-01" else ["Texas: an original contract signed before 2022 needs a notary. The contract date is " + (date or "not given") + "."]
        if scope == "progress":
            note.append("Texas: the form speaks of the attached statement or payment request. Attach the invoice or the pay application to it.")
        return f"TX_{kind}_{scope}", note
    if state == "MI":
        return f"MI_{'partial' if scope == 'progress' else 'full'}_{kind}", ["Michigan: circle 'does' or 'does not' by hand."] if scope == "progress" else []
    if state == "FL":
        return f"FL_{scope}", ["Florida's form does not say conditional or unconditional."] + ([HOLD] if kind == "conditional" else [])
    if state == "UT":
        return ("UT_conditional_progress" if scope == "progress" else "UT_final"), ["Utah has no unconditional form. This one takes effect when the check clears."] if kind == "unconditional" else []
    if state in ("GA", "MS"):
        days, treats, extra = (90, "the lien rights as given up", "The form needs a witness and seal.") if state == "GA" else (60, "this amount as paid", "The form needs a notary.")
        act = "file an affidavit of nonpayment first" if state == "GA" else "act first. The form names an affidavit of nonpayment or a claim of lien. Ask counsel which one Miss. Code 85-7-419 requires, and who must get a copy"
        return f"{state}_{'interim' if scope == 'progress' else 'final'}_waiver", [
            f"{state}: {days} days after signing, the law treats {treats}, even if no money came. An unpaid signer must {act}. {extra}"]
    if state == "WY":
        return "WY_lien_waiver", ["Wyoming: the form needs a notary, and its official text contradicts itself on bounced payments. Ask counsel."] + ([HOLD] if kind == "conditional" else [])
    if state == "MA" and scope == "progress":
        return "MA_partial_waiver_and_subordination", ["Massachusetts: this form is for claimants who recorded a notice of contract. Fill the account lines from the pay application."] + ([HOLD] if kind == "unconditional" else [])
    if state == "MO" and scope == "final" and kind == "unconditional" and prop.get("residential"):
        return "MO_unconditional_final_residential", ["Missouri: this waiver binds the signer even if unpaid, and covers later work under earlier agreements."]
    return None, [f"{state}: no required form was found for this waiver type. This is a general form. Have counsel approve it once for the project."]


def general(kind: str, scope: str) -> list[str]:
    return [f"{kind.title()} Lien Waiver, {scope.title()} Payment", "Claimant: {claimant}", "Customer: {customer}", "Owner: {owner}",
            "Project: {project}", "Property: {property}", *GENERIC[f"{kind}_{scope}"].split("\n"), *([KEEP] if scope == "progress" else []),
            "Do not sign a form with blanks. Do not sign an unconditional form before the money clears.",
            "Company: {claimant}", "Signature: {sign_name}", "Name and title: {sign_title}", "Date signed: {sign_date}"]


def grams(text: str) -> set:
    """Each run of four words. A filled blank cuts the run, so only the form's own words count."""
    out = set()
    for part in re.split(r"\{\w+\}", text):
        w = re.findall(r"[a-z0-9]+", part.lower())
        out |= {tuple(w[i:i + 4]) for i in range(len(w) - 3)}
    return out


def reads_as(text: str, project: dict) -> set:
    """Which forms these words are: (kind, scope) pairs. Empty when it is no form that the tool knows.
    Some states print one form for two uses, so more than one pair can come back."""
    paper, score = grams(text), {}
    for kind in ("conditional", "unconditional"):
        for scope in ("progress", "final"):
            form, _ = select(project.get("property", {}).get("state"), kind, scope, project)
            for words in filter(None, (form and form_text(form), "\n".join(general(kind, scope)))):
                known = grams(words)
                score[kind, scope] = max(score.get((kind, scope), 0), len(known & paper) / len(known))
    best = max(score.values())
    return {k for k, v in score.items() if v > best - 0.01} if best >= 0.6 else set()


def fill(project: dict, vendor: dict, need: dict) -> dict:
    """need: kind, scope, cents, through. Returns title, paragraphs, blanks, notes, form."""
    prop = project.get("property", {})
    form, notes = select(prop.get("state"), need["kind"], need["scope"], project)
    customer = vendor.get("customer") or project.get("borrower")
    values = {"project": project.get("name"), "job_no": project.get("loan_number"), "owner": project.get("borrower"), "location": project.get("address"),
              "address": vendor.get("address"), "phone": vendor.get("phone"), "claimant": vendor["name"], "claimant_sign": vendor["name"], "customer": customer,
              "check_from": vendor.get("paid_by") or customer, "amount": money(need["cents"]), "through": need["through"], "work": vendor.get("work"),
              "city": prop.get("city"), "county": prop.get("county"), "property": prop.get("legal") or project.get("address"),
              "contractor": project.get("contractor", {}).get("name"), "lender": project.get("lender"), "app_no": need.get("app_no"),
              "period": f"through {need['through']}"}
    if form:
        lines = form_text(form).split("\n")
    else:
        lines = general(need["kind"], need["scope"])
    blanks = set()

    def put(m):
        k = m.group(1)
        v = None if k in BY_HAND else values.get(k)
        if v in (None, ""):
            if k not in BY_HAND:
                blanks.add(k)
            return "____________________"
        return str(v)

    return {"form": form, "cite": CITES.get(form[:2]) if form else None, "paragraphs": [re.sub(r"\{(\w+)\}", put, x) for x in lines],
            "blanks": sorted(blanks), "notes": notes, **need, "vendor": vendor["name"]}
