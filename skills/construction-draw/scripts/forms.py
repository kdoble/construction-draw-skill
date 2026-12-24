#!/usr/bin/env python3
"""Keep forms current. Compare every form with its official source.

  python3 forms.py check [ID ...]       go to the official sites and compare. Run at install and every 30 days
  python3 forms.py status               show the last result
  python3 forms.py get ID               save the official blank form in your forms folder
  python3 forms.py confirm ID --by NAME --source URL --note TEXT [--file PAGE]
                                        record a check that a script could not do. For a lien waiver,
                                        PAGE is the saved text of the current law, compared word for word

Results are kept in ~/.construction-draw (or $CONSTRUCTION_DRAW_HOME), not in the skill.
CURRENT      the official source matches what this skill was built on
CHANGED      the source is different. Packages that use the form are blocked until it is reviewed
CANNOT TELL  the source cannot prove it (site down, moved or blocked). A person must confirm
"""
import argparse
import hashlib
import html
import io
import json
import os
import re
import sys
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from pypdf import PdfReader

from engine import DrawError

HERE = Path(__file__).parents[1]
MAX_AGE, CONFIRM_AGE = 30, 180


def home() -> Path:
    return Path(os.environ.get("CONSTRUCTION_DRAW_HOME") or Path.home() / ".construction-draw")


def registry() -> dict:
    return {f["id"]: f for f in json.loads((HERE / "forms.json").read_text(encoding="utf-8"))["forms"]}


def read_status() -> dict:
    p = home() / "forms_status.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def write_status(s: dict):
    home().mkdir(parents=True, exist_ok=True)
    (home() / "forms_status.json").write_text(json.dumps(s, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def fetch(url: str) -> bytes:
    if not url.startswith(("https://", "http://")):
        raise ValueError("not a web address")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (forms version check)"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read(20_000_000)


def words(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9§]+", text.lower())) + " "


def page_text(raw: bytes) -> str:
    if raw[:5] == b"%PDF-":
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)
    text = raw.decode("utf-8", "replace").replace("\\", "")
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"(STATE OF [A-Z]+?)(COUNTY OF)", r"\1 \2", text)
    return html.unescape(re.sub(r"(?s)<[^>]+>", " ", text))


def pieces(form_text: str, size=8) -> list[str]:
    """Runs of words between blanks. Page numbers and layout can split longer runs."""
    out = []
    for run in re.split(r"\{\w+\}|\n", form_text):
        w = words(run).split()
        out += [" " + " ".join(w[i:i + size]) + " " for i in range(0, len(w), size) if len(w[i:i + size]) >= 4]
    return out


def compare(form: dict, raw: bytes) -> tuple[str, str]:
    kind = form["check"]
    if kind == "sha256":
        if raw[:5] != b"%PDF-":
            return "CANNOT TELL", "The address did not return a PDF. The form may have moved."
        got = hashlib.sha256(raw).hexdigest()
        if got == form["sha256"]:
            return "CURRENT", "Same file as the one this skill was built on."
        return "CHANGED", "The agency has replaced the file. Read the new form and its instructions."
    text = words(page_text(raw))
    if kind == "phrases":
        gone = [p for p in form["phrases"] if words(p) not in text]
        return ("CHANGED", f"These rules are no longer on the page as written: {'; '.join(gone)}") if gone else ("CURRENT", "The rules this skill uses are still on the page.")
    # Count each passage. One page can print four forms that share most of their words,
    # so "found once" would hide a change in one of them.
    skip = {words(s) for s in form.get("skip", [])}
    need = Counter(p for n in form["files"] for p in pieces((HERE / "waivers/forms" / f"{n}.txt").read_text(encoding="utf-8")))
    total = sum(need.values())
    missing = [p.strip() for p, n in need.items() if text.count(p) < n and p not in skip]
    if missing:
        return "CHANGED", f"{len(missing)} of {total} passages are not in the current text. First: {missing[0]}. Correct waivers/forms, then check again."
    who = f" Source: {form['publisher']}" if form.get("publisher") else ""
    return "CURRENT", f"All {total} passages match the current text.{who}"


def check(ids=None, get=fetch, today=None) -> dict:
    reg, status, today = registry(), read_status(), str(today or date.today())
    todo = [reg[i] for i in ids] if ids else list(reg.values())
    urls = sorted({u for f in todo for u in f.get("urls", [f.get("url")])})

    def pull(u):
        try:
            return get(u)
        except Exception as e:  # any failure means "cannot tell", never "current"
            return e
    with ThreadPoolExecutor(8) as pool:
        got = dict(zip(urls, pool.map(pull, urls)))
    for f in todo:
        parts = [got[u] for u in f.get("urls", [f.get("url")])]
        bad = next((p for p in parts if isinstance(p, Exception)), None)
        try:
            if bad is not None:
                result, why = "CANNOT TELL", f"The site did not answer a script ({type(bad).__name__}). Open {f.get('url') or urls[0]} in a browser and read it."
            elif len(parts) > 1:
                rows = [compare({**f, "files": [n]}, p) for n, p in zip(f["files"], parts)]
                result, why = next((r for r in rows if r[0] != "CURRENT"), rows[0])
            else:
                result, why = compare(f, parts[0])
        except Exception as e:
            result, why = "CANNOT TELL", f"The official page could not be read ({type(e).__name__})."
        if f["check"] == "sha256" and bad is None and parts[0][:5] == b"%PDF-":
            blank(f["id"]).parent.mkdir(parents=True, exist_ok=True)
            blank(f["id"]).write_bytes(parts[0])
        old = status.get(f["id"], {})
        fingerprint = hashlib.sha256(b"".join(p for p in parts if isinstance(p, bytes))).hexdigest() if bad is None else None
        status[f["id"]] = {"result": result, "why": why, "checked": today, "source_sha": fingerprint}
        if old.get("confirmed"):
            c = old["confirmed"]
            # A confirmation covers the version the person read. A newer source needs a new one.
            if result != "CHANGED" or c.get("source_sha") == fingerprint:
                status[f["id"]]["confirmed"] = c
    write_status(status)
    return {f["id"]: status[f["id"]] for f in todo}


def gate(form_id: str, today=None) -> tuple[str, str] | None:
    """None when the form may be used. Otherwise (level, text)."""
    f, s, today = registry().get(form_id), read_status().get(form_id), today or date.today()
    if f is None:
        return "STOP", f"{form_id} is not in the forms register."
    name = f["name"]
    if not s:
        return "STOP", f"{name} was never checked against its official source. Run: forms.py check"
    age = (today - date.fromisoformat(s["checked"])).days
    if age > MAX_AGE or age < 0:
        return "STOP", f"{name} was last checked {s['checked']}. Run: forms.py check"
    c = s.get("confirmed")
    confirmed = c and 0 <= (today - date.fromisoformat(c["date"])).days <= CONFIRM_AGE
    if s["result"] == "CURRENT" or confirmed:
        if f.get("note"):
            return "REVIEW", f"{name}: {f['note']}"
        return None
    return "STOP", f"{name}: {s['result']}. {s['why']} Then run: forms.py confirm {form_id}"


def confirm(form_id, by, source, note, file=None):
    f, s = registry().get(form_id), read_status()
    if f is None:
        raise DrawError(f"{form_id} is not in the forms register")
    if form_id not in s:
        raise DrawError("Run forms.py check first")
    if not by.strip() or not note.strip() or not source.startswith("https://"):
        raise DrawError("A confirmation needs a name, an https source and a note on what was read")
    if f["check"] in ("text", "page"):
        if not file:
            raise DrawError("A lien waiver form needs --file with the saved text of the current law")
        result, why = compare(f, Path(file).read_bytes())
        if result != "CURRENT":
            raise DrawError(f"{form_id}: {why}")
        print(why)
    s[form_id]["confirmed"] = {"by": by, "source": source, "note": note, "date": str(date.today()), "source_sha": s[form_id].get("source_sha")}
    write_status(s)


def blank(form_id: str) -> Path:
    f = registry().get(form_id)
    if f is None or f["check"] != "sha256":
        raise DrawError(f"{form_id} is not a fillable official form")
    return home() / "forms" / f"{form_id}.pdf"


def save_blank(form_id: str, get=fetch) -> Path:
    p, f = blank(form_id), registry()[form_id]
    raw = get(f["url"])
    result, why = compare(f, raw)
    if result == "CANNOT TELL":
        raise DrawError(f"{form_id}: {why}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)
    print(f"Saved {p}. {result}: {why}")
    return p


def main(argv):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").add_argument("ids", nargs="*")
    sub.add_parser("status")
    sub.add_parser("get").add_argument("id")
    c = sub.add_parser("confirm"); c.add_argument("id")
    for x in ("--by", "--source", "--note"):
        c.add_argument(x, required=True)
    c.add_argument("--file")
    o = a.parse_args(argv)
    try:
        if o.cmd == "get":
            save_blank(o.id); return 0
        if o.cmd == "confirm":
            confirm(o.id, o.by, o.source, o.note, o.file); print("Recorded."); return 0
        unknown = [i for i in getattr(o, "ids", []) if i not in registry()]
        if unknown:
            raise DrawError(f"not in the register: {', '.join(unknown)}")
        rows = check(o.ids) if o.cmd == "check" else read_status()
        for i in registry():
            if i in rows:
                r = rows[i]
                print(f"{r['result']:12} {i:16} {registry()[i]['name']}\n{'':13}{r['why']}" + (f"\n{'':13}Confirmed {r['confirmed']['date']} by {r['confirmed']['by']}." if r.get("confirmed") else ""))
            elif o.cmd == "status":
                print(f"{'NOT CHECKED':12} {i:16} {registry()[i]['name']}")
        return 0 if rows and all(r["result"] == "CURRENT" for r in rows.values()) else 1
    except (DrawError, OSError, ValueError) as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
