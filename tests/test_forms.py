import json, tempfile, unittest
from datetime import date, timedelta
from pathlib import Path
from helpers import FIX, forms, home
from engine import DrawError

def law(form_id):
    f = forms.registry()[form_id]
    return "\n".join((forms.HERE / "waivers/forms" / f"{n}.txt").read_text() for n in f["files"])

class Versions(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); home(self.t.name)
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
        self.assertEqual(self.run_one("WAIVER-TX", OSError("down")), "CANNOT TELL"); self.assertEqual(forms.gate("WAIVER-TX")[0], "STOP")
    def test_empty_page_blocks(self):
        for i in ("WAIVER-TX", "FANNIE-408.04", "HUD-9250"):
            self.assertNotEqual(self.run_one(i, b"<html>Access denied</html>"), "CURRENT", i)
    def test_new_pdf_is_changed(self):
        self.assertEqual(self.run_one("HUD-9250", (FIX / "hud_9250_blank.pdf").read_bytes()), "CURRENT")
        self.assertEqual(self.run_one("HUD-9250", (FIX / "hud_9250_blank.pdf").read_bytes() + b"\n% new edition"), "CHANGED")
    def test_old_check_and_no_check_block(self):
        home(self.t.name, WAIVER_TX={"checked": str(date.today() - timedelta(days=31))}); self.assertEqual(forms.gate("WAIVER-TX")[0], "STOP")
        (Path(self.t.name) / "forms_status.json").unlink(); self.assertIn("never checked", forms.gate("WAIVER-TX")[1])
    def test_confirm_compares_the_saved_page(self):
        self.run_one("WAIVER-GA", OSError("403")); p = Path(self.t.name) / "ga.txt"
        with self.assertRaises(DrawError): forms.confirm("WAIVER-GA", "A", "https://x.example", "read it")
        p.write_text(law("WAIVER-GA").replace("90 DAYS", "60 DAYS"))
        with self.assertRaises(DrawError): forms.confirm("WAIVER-GA", "A", "https://x.example", "read it", p)
        p.write_text(law("WAIVER-GA")); forms.confirm("WAIVER-GA", "A", "https://x.example", "read it", p); self.assertIsNone(forms.gate("WAIVER-GA"))
    def test_newer_change_cancels_a_confirmation(self):
        self.run_one("HUD-9250", b"%PDF-1 v2"); forms.confirm("HUD-9250", "A", "https://hud.example", "same fields"); self.assertIsNone(forms.gate("HUD-9250"))
        self.run_one("HUD-9250", b"%PDF-1 v3"); self.assertEqual(forms.gate("HUD-9250")[0], "STOP")
    def test_past_printed_expiry_is_flagged(self):
        self.assertEqual(forms.gate("HUD-92403")[0], "REVIEW")
    def test_every_statutory_state_is_registered(self):
        from waivers import STATUTORY
        self.assertEqual({i[7:] for i in forms.registry() if i.startswith("WAIVER-")}, STATUTORY)
        used = {n for f in forms.registry().values() for n in f.get("files", [])}
        self.assertEqual(used, {p.stem for p in (forms.HERE / "waivers/forms").glob("*.txt")})

if __name__ == "__main__": unittest.main()
