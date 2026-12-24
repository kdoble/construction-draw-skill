#!/usr/bin/env python3
"""Check, build and close construction draws.

  python3 draw.py check  PROJECT N     list open items. Writes nothing
  python3 draw.py build  PROJECT N     write the package. It is marked DRAFT while a STOP item is open
  python3 draw.py close  PROJECT N     after you submit it, lock the record so later draws tie to it

PROJECT is a folder with project.json and draws/01, draws/02 and so on.
Exit code: 0 clean, 1 open STOP items, 2 the input cannot be used.
This tool never signs, notarizes, sends or pays.
"""
import json
import re
import shutil
import sys
from pathlib import Path

import forms
import official
from engine import DrawError, build_pay_app, cents, load, money
from owner import build_draw, freeze, key
from reserve import build_reserve, freeze_reserve
from state_rules import check_retainage
from waivers import select


class Job:
    def __init__(self, folder: str, number: str):
        self.root, self.n = Path(folder).resolve(), int(number)
        self.project = load(self.root / "project.json")
        self.dir = self.at(self.n)
        self.data = load(self.dir / "draw.json")
        if int(self.data["number"]) != self.n:
            raise DrawError(f"draw.json says number {self.data['number']}. The folder is {self.n:02d}.")
        history = []
        for i in range(1, self.n):
            f = self.at(i) / "closed.json"
            if not f.exists():
                raise DrawError(f"Draw {i} is not closed. Run: draw.py close PROJECT {i}")
            history.append(load(f))
        self.app, self.notices, self.reserve = None, [], None
        if self.project.get("type") == "reserve":
            self.reserve = self.main = build_reserve(self.project, self.data, history)
        elif self.project.get("type") == "contractor":
            self.app = self.main = self.pay_app(self.n)
        elif self.project.get("type") == "construction":
            self.app = self.pay_app(self.n)
            self.main = build_draw(self.project, self.data, history, self.app)
            self.main.app_no = self.app.number if self.app else None
        else:
            raise DrawError("project.json type must be construction, contractor or reserve")
        if self.app:
            found, self.notices = check_retainage(self.project, self.app)
            self.app.findings += found
        self.files()
        self.versions()

    def versions(self):
        """Every form and rule page in use must have a recent check against its official source."""
        ids = official.needed(self.project)
        last = {key(v["name"]) for v in self.project.get("vendors", []) if v.get("final")}
        needs = [(r["kind"], "final" if r["for"] == "current" and key(r["vendor"]) in last else "progress") for r in getattr(self.main, "waivers_required", [])]
        if self.main is self.app:
            needs = [("conditional", "progress")]
        state = self.project.get("property", {}).get("state")
        if any(select(state, k, s, self.project)[0] for k, s in needs):
            ids.append(f"WAIVER-{str(state).upper()}")
        for i in ids:
            found = forms.gate(i)
            if found:
                self.main.findings.append({"level": found[0], "rule": "form-version", "text": found[1]})
        for i in self.project.get("official_forms", []):
            if not (self.data.get("forms", {}).get(i) or {}).get("fields"):
                self.main.findings.append({"level": "STOP", "rule": "official-form-empty", "text": f"The project uses {i}. Put its field values in draw.json under forms."})
        if self.reserve and self.reserve.program == "hud":
            for n, x in enumerate(self.reserve.lines, 1):
                if "energy_efficient" not in x:
                    self.main.findings.append({"level": "REVIEW", "rule": "energy-note", "text": f"line {n} ({x['description']}): HUD-9250 asks if replacements are energy efficient. Add energy_efficient true or false."})

    def at(self, i): return self.root / "draws" / f"{i:02d}"

    def pay_app(self, n):
        """Build every application from the first, so each one ties to the one before."""
        if not (self.at(n) / "pay_app.json").exists():
            if self.project["type"] == "contractor":
                raise DrawError(f"draws/{n:02d}/pay_app.json is missing")
            return None
        prior = None
        for i in range(1, n + 1):
            f = self.at(i) / "pay_app.json"
            if f.exists():
                prior = build_pay_app(load(f), prior)
        return prior

    def find(self, name) -> Path:
        """Files stay inside the draw folder."""
        base = (self.dir / "files").resolve()
        p = (base / str(name)).resolve()
        if not p.is_relative_to(base):
            raise DrawError(f"{name}: files must be inside {base}")
        return p

    def files(self):
        """Every named file must exist. Every document the lender requires must be named."""
        def stop(rule, text): self.main.findings.append({"level": "STOP", "rule": rule, "text": text})
        rows = self.data.get("costs", []) + self.data.get("lines", [])
        self.attach = []
        for x in rows:
            if x.get("file"):
                self.attach.append((f"Invoice {x.get('invoice')}, {x.get('vendor')}", x["file"]))
            if x.get("photo"):
                self.attach.append((f"Photo, {x.get('description')}", x["photo"]))
            if (x.get("payment") or {}).get("file"):
                self.attach.append((f"Payment, {x.get('vendor')}", x["payment"]["file"]))
        self.attach += [(f"Signed waiver, {w['vendor']}, {w['for']} draw", w["file"]) for w in self.data.get("waivers", []) if w.get("signed") and w.get("file")]
        have = {key(d["name"]): d for d in self.data.get("documents", [])}
        self.checklist = []
        for need in self.project.get("required_documents", []):
            if need.get("draws") and self.n not in need["draws"]:
                continue
            d = have.get(key(need["name"]))
            if d and d.get("file"):
                self.attach.append((need["name"], d["file"]))
                self.checklist.append([need["name"], "Included", need.get("clause", "")])
            elif d and d.get("sent_by"):
                self.checklist.append([need["name"], "Sent by others", d["sent_by"]])
            else:
                self.checklist.append([need["name"], "MISSING", need.get("clause", "")])
                stop("document-missing", f"The lender requires {need['name']}. It is missing.")
        done, unique = set(), []
        for title, name in self.attach:
            if name in done:
                continue
            done.add(name)
            p = self.find(name)
            if p.is_file():
                unique.append((title, p))
            else:
                stop("file-not-found", f"{title}: {name} is not in the files folder.")
        self.attach = unique
        for r in getattr(self.main, "waivers_required", []):
            got = [w for w in self.data.get("waivers", []) if key(w["vendor"]) == key(r["vendor"]) and w.get("kind") == r["kind"] and w.get("for") == r["for"] and w.get("signed")]
            state = "NEEDED" if not got else "Signed" if any(cents(w.get("amount"), "waiver amount") == r["cents"] for w in got) else "WRONG AMOUNT"
            self.checklist.append([f"{r['kind'].title()} waiver, {r['vendor']}", state, f"{r['for']} draw, {money(r['cents'])}, through {r['through']}"])

    @property
    def findings(self):
        out = list(self.main.findings)
        if self.app and self.app is not self.main:
            out += self.app.findings
        return out

    @property
    def ordered(self): return sorted(self.findings, key=lambda f: f["level"] != "STOP")

    @property
    def ok(self): return not any(f["level"] == "STOP" for f in self.findings)

    def report(self):
        total = self.app.payment_due if self.main is self.app else self.main.total
        rows = [f"{self.project.get('name')}, draw {self.n}: {money(total)}"]
        rows += [f"{f['level']:6} {f['rule']}: {f['text']}" for f in self.ordered]
        stops = sum(f["level"] == "STOP" for f in self.findings)
        rows.append(f"{stops} STOP, {len(self.findings) - stops} REVIEW. " + ("Ready for signature and your review." if self.ok else "Not ready to send."))
        return "\n".join(rows)

    def build(self):
        import documents as D
        from waivers import fill
        out = self.dir / "out"
        if out.exists():
            old = self.dir / "out_previous"
            if old.exists():
                shutil.rmtree(old)
            out.rename(old)
        (out / "waivers_to_sign").mkdir(parents=True)
        draft, tag, parts = not self.ok, "DRAFT_" if not self.ok else "", []
        slug = f"draw_{self.n:02d}"
        todo = {i: v["fields"] for i, v in self.data.get("forms", {}).items() if v.get("fields")}
        if self.reserve and self.reserve.program == "hud":
            todo["HUD-9250"] = {**official.hud_9250(self.project, self.reserve), **todo.get("HUD-9250", {})}
        for i, values in todo.items():
            if forms.gate(i) and forms.gate(i)[0] == "STOP":
                continue  # the finding is already on the list
            official.write(i, values, out / f"{i}_to_sign.pdf")
            self.checklist.append([forms.registry()[i]["name"], "To sign", "Official form, filled. Signature and date are blank."])
            parts.append((forms.registry()[i]["name"], out / f"{i}_to_sign.pdf"))
        if self.reserve:
            D.reserve_pdf(out / "1_request.pdf", self.project, self.reserve, draft, self.checklist, self.ordered)
            parts.append(("Reserve request", out / "1_request.pdf"))
        elif self.main is not self.app:
            D.draw_pdf(out / "1_request.pdf", self.project, self.main, draft, self.checklist, self.ordered)
            parts.append(("Draw request", out / "1_request.pdf"))
        if self.app:
            D.pay_app_pdf(out / "2_pay_application.pdf", self.project, self.app, draft, self.notices)
            parts.append(("Application for payment", out / "2_pay_application.pdf"))
        notes = self.waivers(D, fill, out / "waivers_to_sign")
        checked = D.write_workbook(out / f"{tag}{slug}.xlsx", self.app, None if self.reserve or self.main is self.app else self.main, self.reserve)
        pages = D.merge(out / f"{tag}{slug}_package.pdf", parts + self.attach)
        text = self.report() + "\n\nExcel: " + checked + f"\nPackage: {pages} pages\n" + ("\nWaivers to sign:\n" + "\n".join(notes) + "\n" if notes else "")
        (out / "READ_FIRST.txt").write_text(text, encoding="utf-8")
        return text + f"\nWritten to {out}"

    def waivers(self, D, fill, folder):
        vendors = {key(v["name"]): v for v in self.project.get("vendors", [])}
        needs = list(getattr(self.main, "waivers_required", []))
        if self.main is self.app:
            c = self.project["contractor"]
            vendors[key(c["name"])] = c
            needs = [{"vendor": c["name"], "kind": "conditional", "for": "current", "cents": self.app.payment_due, "through": self.app.period_to}]
            if self.app.previous_certificates:
                prior = load(self.at(self.n - 1) / "pay_app.json")
                paid = self.app.previous_certificates - build_pay_app(prior).previous_certificates
                needs.append({"vendor": c["name"], "kind": "unconditional", "for": "previous", "cents": paid, "through": prior["period_to"]})
        notes = []
        paid_names = {key(x) for x in self.data.get("previous_paid", [])}
        for r in needs:
            v = vendors[key(r["vendor"])]
            line = f"- {r['vendor']}, {r['kind']}, {r['for']} draw, {money(r['cents'])}"
            if r["for"] == "previous" and key(r["vendor"]) not in paid_names:
                notes.append(line + ": NOT WRITTEN. Confirm this vendor was paid, then add the name to previous_paid.")
                continue
            w = fill(self.project, v, {**r, "scope": "final" if r["for"] == "current" and v.get("final") else "progress", "app_no": str(self.n)})
            name = re.sub(r"[^A-Za-z0-9]+", "_", r["vendor"]).strip("_") + f"_{r['for']}_{r['kind']}.pdf"
            D.waiver_pdf(folder / name, w)
            notes.append("\n    ".join([line + f": {name}, form {w['form'] or 'general'}"] + w["notes"] + ([f"Fill by hand: {', '.join(w['blanks'])}"] if w["blanks"] else [])))
        return notes

    def close(self):
        f = self.dir / "closed.json"
        if f.exists():
            raise DrawError("This draw is already closed. Put any fix in the next draw.")
        if not self.ok:
            raise DrawError("This draw has open STOP items. It cannot be closed.")
        if self.main is self.app:
            record = {"number": self.n, "period_from": self.app.period_to, "period_to": self.app.period_to, "basis": "invoiced", "total": self.app.payment_due, "equity": 0, "loan": 0,
                      "costs": [{"vendor": self.project["contractor"]["name"], "invoice": f"App {self.n}", "invoice_date": self.app.period_to, "code": "", "cents": self.app.payment_due}]}
            from owner import _digest
            record["sha256"] = _digest(record)
        else:
            record = freeze_reserve(self.main) if self.reserve else freeze(self.main)
        f.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
        return f"Draw {self.n} is closed at {money(record['total'])}."


def main(argv):
    if len(argv) != 3 or argv[0] not in ("check", "build", "close"):
        print(__doc__)
        return 2
    try:
        job = Job(argv[1], argv[2])
        print(job.report() if argv[0] == "check" else job.build() if argv[0] == "build" else job.close())
        return 0 if job.ok else 1
    except (DrawError, OSError, KeyError, ValueError, TypeError) as e:
        print(f"CANNOT RUN: {'missing ' + str(e) if isinstance(e, KeyError) else e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
