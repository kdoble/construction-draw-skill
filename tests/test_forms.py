import json, tempfile, unittest
from datetime import date, timedelta
from pathlib import Path
from helpers import FIX, forms, home
from engine import DrawError

def sheet(word):
    """A small real PDF. The same word gives the same bytes."""
    import io
    from reportlab.pdfgen import canvas
    b = io.BytesIO(); c = canvas.Canvas(b, invariant=1); c.drawString(60, 700, word); c.save(); return b.getvalue()

def law(form_id):
    f = forms.registry()[form_id]
    return "\n".join((forms.HERE / "waivers/forms" / f"{n}.txt").read_text() for n in f["files"])

class Versions(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); home(self.t.name)
        s = tempfile.TemporaryDirectory(); self.addCleanup(s.cleanup); self.saved = Path(s.name)
    def run_one(self, i, raw):
        def get(u):
            if isinstance(raw, Exception): raise raw
            return raw
        return forms.check([i], get=get)[i]["result"]
    def test_same_text_is_current(self):
        self.assertEqual(self.run_one("WAIVER-TX", law("WAIVER-TX").encode()), "CURRENT"); self.assertIsNone(forms.gate("WAIVER-TX"))
    def test_one_changed_word_blocks(self):
        t = law("WAIVER-AZ"); bad = t.replace("undersigned", "signer", 1); self.assertNotEqual(t, bad)
        self.assertEqual(self.run_one("WAIVER-AZ", bad.encode()), "CHANGED"); self.assertEqual(forms.gate("WAIVER-AZ")[0], "STOP")
    def test_site_down_is_never_current(self):
        ago = lambda n, **k: home(self.t.name, WAIVER_TX={"checked": str(date.today() - timedelta(days=n)), **k}); down = OSError("down")
        ago(5); before = forms.read_status()["WAIVER-TX"]["checked"]; self.assertEqual(self.run_one("WAIVER-TX", down), "CURRENT"); self.assertEqual(forms.read_status()["WAIVER-TX"]["checked"], before, "a failed check must not renew the date"); self.assertIsNone(forms.gate("WAIVER-TX"))
        self.assertEqual(forms.gate("WAIVER-TX", date.today() + timedelta(days=26))[0], "STOP")
        ago(31); self.assertEqual(self.run_one("WAIVER-TX", down), "CANNOT TELL"); self.assertEqual(forms.gate("WAIVER-TX")[0], "STOP")
        ago(0, result="CANNOT TELL"); self.assertEqual(self.run_one("WAIVER-TX", down), "CANNOT TELL"); self.assertEqual(forms.gate("WAIVER-TX")[0], "STOP")
        (Path(self.t.name) / "forms_status.json").unlink(); self.assertEqual(self.run_one("WAIVER-TX", down), "CANNOT TELL")
    def never_checked(self, *ids):
        """The site did not answer before, so there is no good check to keep."""
        home(self.t.name, **{i.replace("-", "_").replace(".", "_"): {"result": "CANNOT TELL"} for i in ids})
    def test_empty_page_blocks(self):
        for i in ("WAIVER-TX", "FANNIE-408.04", "HUD-9250"):
            self.assertNotEqual(self.run_one(i, b"<html>Access denied</html>"), "CURRENT", i)
    def test_new_pdf_is_changed(self):
        self.assertEqual(self.run_one("HUD-9250", (FIX / "hud_9250_blank.pdf").read_bytes()), "CURRENT")
        self.assertEqual(self.run_one("HUD-9250", (FIX / "hud_9250_blank.pdf").read_bytes() + b"\n% new edition"), "CHANGED")
    def test_old_check_and_no_check_block(self):
        home(self.t.name, WAIVER_TX={"checked": str(date.today() - timedelta(days=31))}); self.assertEqual(forms.gate("WAIVER-TX")[0], "STOP")
        (Path(self.t.name) / "forms_status.json").unlink(); self.assertIn("never checked", forms.gate("WAIVER-TX")[1])
    def save(self, name, content):
        p = self.saved / name; p.write_bytes(content if isinstance(content, bytes) else content.encode()); return p
    def refuse(self, says, *a):
        with self.assertRaisesRegex(DrawError, says): forms.confirm(*a)
    def test_confirm_compares_the_saved_page(self):
        i, url, page = "WAIVER-GA", "https://law.justia.com/codes/georgia/", " ".join(f"section{n} text around the form" for n in range(60)); self.never_checked(i)
        self.run_one(i, OSError("403")); good = self.save("ga.txt", page + law(i))
        self.refuse("needs --file", i, "A", url, "read it"); self.refuse("name and a note", i, " ", url, "read it", good)
        self.refuse("not an official source", i, "A", "https://x.example", "read it", good); self.refuse("not an official source", i, "A", "https://law.justia.com.x.example/a", "read it", good)
        self.refuse("passages are not", i, "A", url, "read it", self.save("bad.txt", page + law(i).replace("90 DAYS", "60 DAYS")))
        self.refuse("only the form words", i, "A", url, "read it", self.save("own.txt", law(i)))
        for own in (forms.HERE / "waivers/forms/GA_final_waiver.txt", FIX / "hud_9250_blank.pdf", Path(self.t.name) / "forms/HUD-9250.pdf"): self.refuse("part of this skill", i, "A", url, "read it", own)
        ours = "\n".join(p.read_text() for p in (forms.HERE / "waivers/source").glob("GA_*.txt")); self.refuse("only the (text|form words)", i, "A", url, "read it", self.save("src.txt", ours))
        self.assertIn("forms.py confirm WAIVER-GA --by", forms.gate(i)[1])
        self.assertEqual(forms.gate(i)[0], "STOP"); forms.confirm(i, "A", url, "read it", good); self.assertIsNone(forms.gate(i))
    def test_a_newer_page_that_differs_ends_the_confirmation(self):
        i, url, page = "WAIVER-GA", "https://law.justia.com/codes/georgia/", " ".join(f"section{n} text around the form" for n in range(60)); self.never_checked(i)
        self.run_one(i, OSError("403")); good = self.save("ga.txt", page + law(i)); forms.confirm(i, "A", url, "read it", good); self.assertIsNone(forms.gate(i))
        self.refuse("passages are not", i, "A", url, "read it", self.save("bad.txt", page + law(i).replace("90 DAYS", "60 DAYS"))); self.assertEqual(forms.gate(i)[0], "STOP")
        self.run_one(i, OSError("403")); self.assertEqual(forms.gate(i)[0], "STOP"); forms.confirm(i, "A", url, "read it", good); self.assertIsNone(forms.gate(i))
    def test_a_changed_law_or_rule_cannot_be_confirmed_away(self):
        for i, raw in (("WAIVER-TX", law("WAIVER-TX").replace("check", "cheque")), ("HUD-4350.1-4", "new rules")):
            self.assertEqual(self.run_one(i, raw.encode()), "CHANGED"); self.refuse("cannot clear it", i, "A", "https://www.hud.gov/x", "read it", self.save("old.txt", law("WAIVER-TX")))
            self.assertEqual(forms.gate(i)[0], "STOP")
    def test_pdf_confirmation_needs_the_new_pdf(self):
        i, url, v2 = "HUD-9250", "https://www.hud.gov/9250.pdf", sheet("v2")
        self.run_one(i, v2); self.refuse("needs --file", i, "A", url, "same fields"); self.refuse("not a PDF", i, "A", url, "x", self.save("a.txt", "hello"))
        self.refuse("not the new form", i, "A", url, "x", self.save("old.pdf", (FIX / "hud_9250_blank.pdf").read_bytes())); self.assertEqual(forms.gate(i)[0], "STOP")
        forms.confirm(i, "A", url, "same fields", self.save("new.pdf", v2)); self.assertEqual(forms.gate(i)[0], "REVIEW")
        self.run_one(i, sheet("v3")); self.assertEqual(forms.gate(i)[0], "STOP")
    def test_a_form_gone_from_its_address_blocks_and_an_old_copy_cannot_clear_it(self):
        from urllib.error import HTTPError
        for i, url, raw in (("HUD-9250", "https://www.hud.gov/9250.pdf", (FIX / "hud_9250_blank.pdf").read_bytes()), ("WAIVER-TX", "https://law.justia.com/tx", ("x " * 200 + law("WAIVER-TX")).encode())):
            for code in (404, 410):
                home(self.t.name); self.assertIsNone(forms.gate(i)); self.assertEqual(self.run_one(i, HTTPError(url, code, "gone", None, None)), "CANNOT TELL")
                self.assertEqual(forms.gate(i)[0], "STOP"); self.assertNotIn("forms.py confirm", forms.gate(i)[1]); self.refuse("probably moved", i, "A", url, "x", self.save("old_" + i, raw))
    def test_an_outage_does_not_bring_a_moved_form_back(self):
        from urllib.error import HTTPError
        i, url = "HUD-9250", "https://www.hud.gov/9250.pdf"; self.run_one(i, HTTPError(url, 404, "gone", None, None)); self.run_one(i, OSError("down"))
        self.refuse("probably moved", i, "A", url, "x", self.save("new.pdf", (FIX / "hud_9250_blank.pdf").read_bytes())); self.assertEqual(forms.gate(i)[0], "STOP")
        self.assertEqual(self.run_one(i, (FIX / "hud_9250_blank.pdf").read_bytes()), "CURRENT"); self.assertIsNone(forms.gate(i))
    def test_a_confirmed_form_that_is_later_gone_is_blocked(self):
        from urllib.error import HTTPError
        i, url = "HUD-9250", "https://www.hud.gov/9250.pdf"; new = (FIX / "hud_9250_blank.pdf").read_bytes() + b"\n% new"
        self.assertEqual(self.run_one(i, new), "CHANGED"); st = forms.read_status(); st[i]["confirmed"] = {"date": str(forms.date.today()), "by": "A", "source_sha": st[i]["source_sha"]}; forms.write_status(st); self.assertEqual(forms.gate(i)[0], "REVIEW")
        self.run_one(i, HTTPError(url, 404, "gone", None, None)); self.assertEqual(forms.gate(i)[0], "STOP")
    def test_one_page_down_does_not_hide_a_change_on_another(self):
        from urllib.error import HTTPError
        f = forms.registry()["WAIVER-CA"]; urls = f["urls"]; self.assertGreater(len(urls), 1)
        page = {u: (forms.HERE / "waivers/forms" / f"{n}.txt").read_bytes() for u, n in zip(urls, f["files"])}
        for second, want in ((page[urls[1]], None), (b"rewritten " * 300, "STOP"), (HTTPError(urls[1], 404, "gone", None, None), "STOP")):
            def get(u):
                x = OSError("slow") if u == urls[0] else second if u == urls[1] else page[u]
                if isinstance(x, Exception): raise x
                return x
            home(self.t.name); forms.check(["WAIVER-CA"], get=get); self.assertEqual((forms.gate("WAIVER-CA") or [None])[0], want)
    def test_a_file_saved_earlier_proves_nothing_today(self):
        import os, time
        i = "HUD-9250"; self.never_checked(i); self.run_one(i, OSError("down")); p = self.save("9250.pdf", (FIX / "hud_9250_blank.pdf").read_bytes()); os.utime(p, (time.time() - 3 * 86400,) * 2)
        self.refuse("more than two days ago", i, "A", "https://www.hud.gov/9250.pdf", "x", p)
    def test_a_confirmation_lasts_30_days(self):
        i = "HUD-9250"; self.never_checked(i); self.run_one(i, OSError("down")); forms.confirm(i, "A", "https://www.hud.gov/9250.pdf", "x", self.save("9250.pdf", (FIX / "hud_9250_blank.pdf").read_bytes()))
        later = date.today() + timedelta(days=31); self.assertIsNone(forms.gate(i, date.today() + timedelta(days=30))); forms.check([i], get=lambda u: (_ for _ in ()).throw(OSError("down")), today=later); self.assertEqual(forms.gate(i, later)[0], "STOP")
    def test_an_outage_does_not_undo_a_change(self):
        for i, raw, old, url in (("HUD-9250", sheet("v2"), (FIX / "hud_9250_blank.pdf").read_bytes(), "https://www.hud.gov/9250.pdf"), ("WAIVER-TX", law("WAIVER-TX").replace("check", "cheque").encode(), ("x " * 200 + law("WAIVER-TX")).encode(), "https://law.justia.com/tx")):
            self.run_one(i, raw)
            for _ in range(2): self.assertEqual(self.run_one(i, OSError("down")), "CHANGED")
            self.refuse("not the new form|cannot clear it", i, "A", url, "x", self.save("old_" + i, old)); self.assertEqual(forms.gate(i)[0], "STOP")
        forms.confirm("HUD-9250", "A", "https://www.hud.gov/9250.pdf", "read it", self.save("new.pdf", sheet("v2"))); self.run_one("HUD-9250", OSError("down")); self.assertEqual(forms.gate("HUD-9250")[0], "REVIEW")
        self.assertEqual(self.run_one("WAIVER-TX", law("WAIVER-TX").encode()), "CURRENT"); self.assertIsNone(forms.gate("WAIVER-TX"))
    def test_a_withdrawn_form_loses_its_confirmation(self):
        i = "HUD-9250"; self.never_checked(i); self.run_one(i, OSError("down")); forms.confirm(i, "A", "https://www.hud.gov/9250.pdf", "read it", self.save("9250.pdf", (FIX / "hud_9250_blank.pdf").read_bytes())); self.assertIsNone(forms.gate(i))
        self.assertEqual(self.run_one(i, b"<html>This form has been withdrawn</html>"), "CANNOT TELL"); self.assertEqual(forms.gate(i)[0], "STOP")
    def test_pdf_saved_by_hand_while_the_site_is_down(self):
        import official
        i, url, down = "HUD-9250", "https://www.hud.gov/9250.pdf", OSError("down"); self.never_checked(i); (Path(self.t.name) / "forms/HUD-9250.pdf").unlink()
        self.run_one(i, down); self.refuse("not the edition", i, "A", url, "x", self.save("other.pdf", sheet("other")))
        forms.confirm(i, "A", url, "read it", self.save("9250.pdf", (FIX / "hud_9250_blank.pdf").read_bytes())); self.run_one(i, down); self.assertIsNone(forms.gate(i))
        official.write(i, {"PROJECT NAME": "x"}, Path(self.t.name) / "o.pdf")
    def test_the_message_names_the_address_that_failed(self):
        self.never_checked("WAIVER-GA", "WAIVER-TX"); web = forms.registry()["WAIVER-GA"]; urls = web.get("urls", [web.get("url")])
        forms.check(["WAIVER-GA"], get=lambda u: (_ for _ in ()).throw(OSError("403"))); self.assertIn(urls[0], forms.read_status()["WAIVER-GA"]["why"])
    def test_past_printed_expiry_is_flagged(self):
        self.assertEqual(forms.gate("HUD-92403")[0], "REVIEW")
    def test_every_statutory_state_is_registered(self):
        from waivers import STATUTORY
        self.assertEqual({i[7:] for i in forms.registry() if i.startswith("WAIVER-")}, STATUTORY)
        used = {n for f in forms.registry().values() for n in f.get("files", [])}
        self.assertEqual(used, {p.stem for p in (forms.HERE / "waivers/forms").glob("*.txt")})

if __name__ == "__main__": unittest.main()
