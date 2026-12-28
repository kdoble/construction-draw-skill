#!/usr/bin/env python3
"""Keep forms current. Compare every form with its official source.

  python3 forms.py check [ID ...]       go to the official sites and compare. Run at install and every 30 days
  python3 forms.py status               show the last result
  python3 forms.py get ID               save the official blank form in your forms folder
  python3 forms.py confirm ID --by NAME --source URL --note TEXT --file PAGE
                                        record a check that a script could not do. PAGE is what you saved from
                                        the official site: the whole page of the law, or the PDF itself

Results are kept in ~/.construction-draw (or $CONSTRUCTION_DRAW_HOME), not in the skill.
CURRENT      the official source matches what this skill was built on
CHANGED      the source is different. Packages that use the form are blocked until it is reviewed
CANNOT TELL  the source cannot prove it (site down, moved or blocked). A person must confirm

A confirmation is a record, not proof. The tool tests the saved file. It cannot know who read it.
"""
from __future__ import annotations

import ready  # first: it stops with plain words when a part is missing

import argparse
import hashlib
import html
import io
import json
import os
import re
import ssl
import time
import sys
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from pypdf import PdfReader

from engine import DrawError

HERE = Path(__file__).parents[1]
MAX_AGE, CONFIRM_AGE = 30, 30


def home() -> Path:
    return Path(os.environ.get("CONSTRUCTION_DRAW_HOME") or Path.home() / ".construction-draw")


def registry() -> dict:
    return {f["id"]: f for f in json.loads((HERE / "forms.json").read_text(encoding="utf-8"))["forms"]}


def ours(f: dict) -> str:
    """A hash of what this tool holds for a form: its entry in the register and its words. A new version of the tool needs a new check."""
    text = [json.dumps(f, sort_keys=True)] + [(HERE / "waivers/forms" / f"{n}.txt").read_text(encoding="utf-8") for n in f.get("files", [])]
    return hashlib.sha256("|".join(text).encode()).hexdigest()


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
    try:
        import certifi  # some Python installs on a Mac have no certificates of their own
        safe = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        safe = None
    with urllib.request.urlopen(req, timeout=40, context=safe) as r:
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


def boxes(raw: bytes) -> str:
    """A hash of every box on a PDF form: its name, kind, help text and place. The words on the page count too, because they give a box its meaning."""
    r, out = PdfReader(io.BytesIO(raw)), []
    for n, page in enumerate(r.pages):
        out.append(words(page.extract_text() or ""))
        for a in page.get("/Annots") or []:
            a = a.get_object()
            out.append([n, str(a.get("/T")), str(a.get("/FT")), str(a.get("/TU")), [round(float(v)) for v in a.get("/Rect") or []]])
    return hashlib.sha256(json.dumps(out).encode()).hexdigest()


def compare(form: dict, raw) -> tuple[str, str]:
    """raw: the page, or a list when a person saved the form in several files."""
    kind = form["check"]
    if kind == "sha256":
        if raw[:5] != b"%PDF-":
            return "CANNOT TELL", "The address did not return a PDF. The form may have moved."
        got = hashlib.sha256(raw).hexdigest()
        if got == form["sha256"]:
            return "CURRENT", "Same file as the one this skill was built on."
        return "CHANGED", "The agency has replaced the file. Read the new form and its instructions."
    text = words(" ".join(page_text(x) for x in raw) if isinstance(raw, list) else page_text(raw))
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


MOVED = "The site answered that the page is not there. The form probably moved, and a new edition may exist. Find it on the agency's site, correct its address in forms.json, then check again. A saved copy cannot clear this."


def gone_from_site(error) -> bool:
    """404 and 410 are answers: the form is not at this address. Other errors only mean that the site did not answer."""
    return getattr(error, "code", None) in (404, 410)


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
        web = f.get("urls", [f.get("url")])
        parts = [got[u] for u in f.get("urls", [f.get("url")])]
        bad = next((p for p in parts if gone_from_site(p)), None) or next((p for p in parts if isinstance(p, Exception)), None)
        try:
            seen = [compare({**f, "files": [n]} if len(parts) > 1 else f, p) for n, p in zip(f.get("files") or [None], parts) if not isinstance(p, Exception)] if bad is not None else []
            changed = next((r for r in seen if r[0] == "CHANGED"), None)
            if changed:
                result, why = changed  # one page that changed is enough, also when another page did not answer
            elif bad is not None:
                result, why = "CANNOT TELL", MOVED if gone_from_site(bad) else f"The site did not answer a script ({type(bad).__name__}). The address is {next(u for u in web if isinstance(got[u], Exception))}."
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
        old = old if old.get("ours") == ours(f) else {}  # a check of an older version of this tool proves nothing about this one
        if bad is not None and result != "CHANGED" and not gone_from_site(bad) and old.get("result") == "CURRENT" and 0 <= (date.fromisoformat(today) - date.fromisoformat(old["checked"])).days <= MAX_AGE:
            # No answer today does not undo a good check. The old date stays, so the 30 days still run out.
            status[f["id"]] = {**old, "why": old["why"].split(" The site did not", 1)[0] + f" The site did not answer on {today}. The check of {old['checked']} still counts, for 30 days from that date."}
            continue
        if result == "CANNOT TELL" and not gone_from_site(bad) and str(old.get("why")).startswith(MOVED[:40]):
            status[f["id"]] = {**old, "checked": today}  # a site that is down does not bring the form back
            continue
        if result == "CANNOT TELL" and not gone_from_site(bad) and old.get("result") == "CHANGED":
            # A site that is down does not undo a change that was seen.
            status[f["id"]] = {**old, "checked": today, "why": old["why"].split(" The site did not", 1)[0] + " The site did not give the form again on the last check."}
            continue
        fingerprint = hashlib.sha256(b"".join(p for p in parts if isinstance(p, bytes))).hexdigest() if bad is None else None
        status[f["id"]] = {"result": result, "why": why, "checked": today, "source_sha": fingerprint, "ours": ours(f)}
        if old.get("confirmed"):
            c = old["confirmed"]
            if bad is not None:  # the site is still down, so the confirmed copy stays in use
                status[f["id"]]["source_sha"] = c.get("source_sha")
            # A confirmation covers the version the person read. A newer source needs a new one.
            gone = gone_from_site(bad) or f["check"] == "sha256" and bad is None and result == "CANNOT TELL"  # the address now gives something else
            if not gone and (result != "CHANGED" or c.get("source_sha") == fingerprint):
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
    if s.get("ours") != ours(f):
        return "STOP", f"{name}: this tool was updated after the last check. Run: forms.py check"
    age = (today - date.fromisoformat(s["checked"])).days
    if age > MAX_AGE or age < 0:
        return "STOP", f"{name} was last checked {s['checked']}. Run: forms.py check"
    c = s.get("confirmed")
    confirmed = c and not (f["check"] != "sha256" and s["result"] == "CHANGED") and 0 <= (today - date.fromisoformat(c["date"])).days <= CONFIRM_AGE
    if s["result"] == "CHANGED" and confirmed:
        return "REVIEW", f"{name}: this is a new edition, confirmed on {c['date']} by {c['by']}. The tool was built on the edition before it, and a box can have a new meaning. Compare every box on the filled form."
    if s["result"] == "CURRENT" or confirmed:
        if f.get("note"):
            return "REVIEW", f"{name}: {f['note']}"
        return None
    if f["check"] != "sha256" and s["result"] == "CHANGED":
        return "STOP", f"{name}: CHANGED. {s['why']}"
    return "STOP", f"{name}: {s['result']}. {s['why']}" + ("" if s["why"].startswith(MOVED[:40]) else f" {by_hand(form_id)}")


def by_hand(form_id: str) -> str:
    """What a person does when a script cannot read the official source."""
    f = registry()[form_id]
    web, pdf = f.get("urls") or [f["url"]], f["check"] == "sha256"
    url, many = web[0], len(web) > 1
    if many:
        return (f"What to do: open each of these in a browser and save it: {' , '.join(web)} . Read them."
                + f' Then run: forms.py confirm {form_id} --by "YOUR NAME" --source "{url}" --note "what you read" --file ' + " ".join(f'"SAVED FILE {i}"' for i in range(1, len(web) + 1)))
    return (f"What to do: open {url} in a browser. " + ("Read the form. Save the PDF." if pdf else "Read the page. Save the whole page as text or HTML.")
            + f' Then run: forms.py confirm {form_id} --by "YOUR NAME" --source "{url}" --note "what you read" --file "THE SAVED {"PDF" if pdf else "PAGE"}"')


def official_host(f: dict, source: str) -> bool:
    """A government site, the site in the register, or a publisher of state codes."""
    url = urlparse(source)
    host = (url.hostname or "").removeprefix("www.")
    known = {(urlparse(u).hostname or "").removeprefix("www.") for u in f.get("urls", [f.get("url")])} | {"law.justia.com", "advance.lexis.com", "law.cornell.edu"}
    return url.scheme == "https" and (host in known or host.endswith(".gov") or bool(re.search(r"\.state\.[a-z]{2}\.us$", host)))


def confirm(form_id, by, source, note, file=None):
    f, s = registry().get(form_id), read_status()
    if f is None:
        raise DrawError(f"{form_id} is not in the forms register")
    if form_id not in s:
        raise DrawError("Run forms.py check first")
    if not by.strip() or not note.strip():
        raise DrawError("A confirmation needs a name and a note on what was read")
    if not official_host(f, source):
        raise DrawError(f"{source} is not an official source for this form. Use the https address of the agency, the legislature or a code publisher")
    if not file:
        raise DrawError("A confirmation needs --file, the page or PDF that you saved from the official site")
    paths = [Path(x).resolve() for x in ([file] if isinstance(file, (str, Path)) else file)]
    repo = HERE.resolve().parents[1]
    own = [HERE.resolve(), home().resolve()] + ([repo] if (repo / "tests/fixtures").is_dir() else [])
    if any(path.is_relative_to(p) for p in own for path in paths):
        raise DrawError("That file is part of this skill, or a copy that the skill saved. It proves nothing about today. Save it again from the official site")
    raws, now = [p.read_bytes() for p in paths], s[form_id]
    raw = raws[0]
    if now["why"].startswith(MOVED[:40]):
        raise DrawError(f"{form_id}: {MOVED}")
    if any(time.time() - p.stat().st_mtime > 2 * 86400 for p in paths):
        raise DrawError("That file was saved more than two days ago. It cannot show what the site has today. Save it again from the official site")
    sha = hashlib.sha256(b"".join(raws)).hexdigest()
    if f["check"] == "sha256":
        if raw[:5] != b"%PDF-":
            raise DrawError("The file is not a PDF. Save the official form itself")
        try:
            pages = len(PdfReader(io.BytesIO(raw)).pages)
        except Exception:  # any failure means that a person could not have read it either
            pages = 0
        if not pages:
            raise DrawError("That PDF cannot be opened. Save it again from the official site")
        if now["result"] == "CHANGED" and sha != now.get("source_sha"):
            raise DrawError("This is not the new form that the agency posts now. Save that one, read it, then confirm")
        if now["result"] == "CHANGED" and f.get("boxes") and boxes(raw) != f["boxes"]:
            raise DrawError(f"{form_id}: this edition has other boxes than the one that the tool fills by itself. A confirmation cannot clear that. Fill the new form by hand, and report it on the repo, so that the tool can be corrected")
        if now["result"] == "CANNOT TELL":
            if sha != f["sha256"]:
                raise DrawError("The site did not answer, and this file is not the edition that the skill was built on. If the form moved, correct its url in forms.json, then check again")
            blank(form_id).parent.mkdir(parents=True, exist_ok=True)
            blank(form_id).write_bytes(raw)
            now["source_sha"] = sha
    else:
        if now["result"] == "CHANGED":
            raise DrawError(f"{form_id}: the official page changed. {now['why']} A confirmation cannot clear it. Correct the skill, then check again")
        result, why = compare(f, raws)
        if result != "CURRENT":
            # Newer evidence against an earlier confirmation. The form is blocked until a page matches again.
            now.pop("confirmed", None)
            now.update(result="CANNOT TELL", why=f"A page saved on {date.today()} does not match this skill. {why}")
            write_status(s)
            raise DrawError(f"{form_id}: {why}")
        page = words(" ".join(page_text(x) for x in raws))
        known = Counter(w for n in f.get("files", []) for w in words((HERE / "waivers/forms" / f"{n}.txt").read_text(encoding="utf-8")).split())
        whole = not all(r[:5] == b"%PDF-" for r in raws) or form_id == "WAIVER-WY"  # California posts each form as a PDF of its own, with no law around it
        if whole and sum((Counter(page.split()) - known).values()) < 100:
            raise DrawError("The file holds only the form words. Save the whole page of the law from the official site")
        state = form_id.removeprefix("WAIVER-")
        built = Counter(w for p in (HERE / "waivers/source").glob(f"{state}_*.txt") for w in words(p.read_text(encoding="utf-8")).split())
        if whole and sum((Counter(page.split()) - built).values()) < 40:
            raise DrawError("The file holds only the text that this skill already has. Save the whole page of the law from the official site")
        print(why)
    now["confirmed"] = {"by": by, "source": source, "note": note, "date": str(date.today()), "source_sha": now.get("source_sha"), "file_sha": sha}
    write_status(s)


def fresh(r: dict) -> bool:
    return 0 <= (date.today() - date.fromisoformat(r["checked"])).days <= MAX_AGE


def summary(rows: dict) -> str:
    """One plain answer after the list."""
    other = [i for i in rows if (gate(i) or ("",))[0] == "STOP"]
    text = f"RESULT: {len(rows) - len(other)} of {len(rows)} are current or confirmed."
    if other:
        text += (" Not proven: " + ", ".join(other) + ". This matters only if your project uses that state or form. If it does, the package stays blocked, and the message there gives the steps.")
    return text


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
    c.add_argument("--file", nargs="+")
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
                print(f"{r['result']:12} {i:16} {registry()[i]['name']}\n{'':13}{r['why']} Checked {r['checked']}." + ("" if fresh(r) else f"\n{'':13}TOO OLD. Packages that use it are blocked. Run: forms.py check") + (f"\n{'':13}Confirmed {r['confirmed']['date']} by {r['confirmed']['by']}." if r.get("confirmed") else ""))
            elif o.cmd == "status":
                print(f"{'NOT CHECKED':12} {i:16} {registry()[i]['name']}")
        if o.cmd == "check":
            print("\n" + summary(rows))
        return 0 if rows and not any((gate(i) or ("",))[0] == "STOP" for i in rows) else 1
    except (DrawError, OSError, ValueError) as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # 1 means open forms, so a crash must not end with 1
        print(f"STOP: the form check failed ({type(e).__name__}: {e})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
