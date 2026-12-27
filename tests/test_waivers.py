import re, sys, unittest
from pathlib import Path
ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "skills/construction-draw/scripts"), str(ROOT / "tools")]
import make_waiver_forms as M
from engine import DrawError
from waivers import BY_HAND, LAYOUT, SIGN_BLOCK, fill, form_text, select

def words(text): return re.findall(r"[A-Za-z0-9§]+", text)

class Verbatim(unittest.TestCase):
    """Read the official text and the shipped form separately. Every word must match, in order."""
    def test_words(self):
        for name, (drops, swaps, order, _) in M.FORMS.items():
            with self.subTest(form=name):
                src = M.clean(name)
                for d in drops:
                    self.assertIn(d, src); src = src.replace(d, " ")
                for a, b in swaps:
                    if "(" in a and "{" in b: src = src.replace(a, re.sub(r"\{\w+\}", " ", b), 1)
                form = (M.ROOT / "forms" / f"{name}.txt").read_text(encoding="utf-8")
                self.assertEqual(words(src.replace("_", " ")), words(re.sub(r"\{\w+\}", " ", form)))
    def test_layout_moves_captions_and_changes_no_word(self):
        for name in M.FORMS:
            raw = (M.ROOT / "forms" / f"{name}.txt").read_text(encoding="utf-8"); shown = form_text(name).removesuffix(SIGN_BLOCK.get(name[:2], ""))
            with self.subTest(form=name): self.assertEqual(sorted(re.findall(r"\{\w+\}|[A-Za-z0-9§]+", raw)), sorted(re.findall(r"\{\w+\}|[A-Za-z0-9§]+", shown)))
        for st, pairs in LAYOUT.items():
            for old, _ in pairs: self.assertTrue(any(old in p.read_text(encoding="utf-8") for p in (M.ROOT / "forms").glob(f"{st}_*.txt")), old)
    def test_captions_stand_beside_their_blanks(self):
        t = "\n".join(form_text(n) for n in M.FORMS)
        for bad in ("to (other contracting party)", "retention, (date)", "{address} (date)", "{claimant} (amount of check)", "{location} (owner)", "payment. Signature"): self.assertNotIn(bad, t)
        self.assertIn("{sign_date} (date)", t)
    def test_every_waiver_names_the_property_and_can_be_signed(self):
        for n in M.FORMS:
            if "affidavit" in n: continue
            t = form_text(n)
            with self.subTest(form=n):
                self.assertRegex(t, r"\{(property|location|project)\}"); self.assertIn("{sign_name}", t); self.assertRegex(t, r"\{sign_(date|day)\}|\{notary_day\}")
                if n[:2] in ("GA", "MS", "MO", "MI", "FL"): self.assertIn("{property}", t)
    def test_every_source_has_a_form(self):
        self.assertEqual({p.stem for p in (M.ROOT / "source").glob("*.txt")}, set(M.FORMS))
        self.assertEqual({p.stem for p in (M.ROOT / "forms").glob("*.txt")}, set(M.FORMS))

V = {"name": "Example Roofing LLC", "work": "roofing", "customer": "Sample Builders Inc"}
def proj(st, **k): return {"name": "Sample Court", "borrower": "Sample Owner LLC", "address": "1 Example St", "property": {"state": st, "city": "Sampleville", "county": "Sample", **k}, "contractor": {"name": "Sample Builders Inc", "contract_date": "2025-06-01"}}
def need(kind="conditional", scope="progress"): return {"kind": kind, "scope": scope, "cents": 1234567, "through": "2026-01-31"}

class Filled(unittest.TestCase):
    def test_all_states(self):
        for st in "AZ CA FL GA MA MI MS MO NV TX UT WY TN NE".split():
            for kind in ("conditional", "unconditional"):
                for scope in ("progress", "final"):
                    with self.subTest(st=st, kind=kind, scope=scope):
                        w = fill(proj(st, residential=True), V, need(kind, scope)); t = "\n".join(w["paragraphs"])
                        self.assertEqual(w["vendor"], "Example Roofing LLC")
                        if st not in ("GA", "MS", "MI", "MA"): self.assertIn("Example Roofing LLC", t)
                        self.assertNotRegex(t, r"\{\w+\}")
                        if w["form"] not in ("MO_unconditional_final_residential", "CA_unconditional_final", "AZ_unconditional_final", "TX_unconditional_final", "MI_full_unconditional"):
                            self.assertIn("12,345.67", t)
    def test_never_signs(self):
        p = proj("TX"); p.update({k: "FORGED" for k in BY_HAND}); v = {**V, **{k: "FORGED" for k in BY_HAND}}
        self.assertNotIn("FORGED", "\n".join(fill(p, v, need())["paragraphs"]))
    def test_traps(self):
        self.assertIn("90 days", " ".join(select("GA", "conditional", "progress", {})[1]))
        self.assertIn("60 days", " ".join(select("MS", "conditional", "progress", {})[1]))
        self.assertIn("notary", " ".join(select("TX", "conditional", "progress", {"contractor": {"contract_date": "2021-12-31"}})[1]))
        late = " ".join(select("TX", "conditional", "progress", {"contractor": {"contract_date": "2022-01-01"}})[1]); self.assertNotIn("notary", late); self.assertIn("Attach", late)
        self.assertIn("claim of lien", " ".join(select("MS", "conditional", "progress", {})[1])); self.assertNotIn("claim of lien", " ".join(select("GA", "conditional", "progress", {})[1]))
        self.assertIsNone(select("MO", "unconditional", "final", {"property": {}})[0])
    def test_bad_state(self):
        with self.assertRaises(DrawError): select("Texas", "conditional", "progress", {})

class ReadBack(unittest.TestCase):
    def test_each_form_is_known_again_from_its_page(self):
        """Print every form for every state, read the page, and tell which form it is. A final form never reads as a progress form."""
        import tempfile
        from pathlib import Path
        import documents, waivers
        from evidence import words_in
        at = Path(tempfile.mkdtemp()) / "w.pdf"
        for state in sorted(waivers.STATUTORY) + ["TN", "OH"]:
            for home in (False, True):
                p = {"name": "Sample", "address": "1 Example Way", "borrower": "Sample Owner", "property": {"state": state, "residential": home}, "contractor": {"name": "Sample Builders"}}
                for kind in ("conditional", "unconditional"):
                    for scope in ("progress", "final"):
                        with self.subTest(state=state, kind=kind, scope=scope):
                            w = waivers.fill(p, {"name": "Sample Builders", "work": "roofing"}, {"kind": kind, "scope": scope, "cents": 12345, "through": "2026-02-28"})
                            documents.waiver_pdf(at, w); like = waivers.reads_as(words_in(at), p)
                            self.assertIn((kind, scope), like)
                            for k, s in like - {(kind, scope)}:
                                self.assertEqual(waivers.select(state, k, s, p)[0], w["form"], "two different forms read the same")
    def test_other_papers_are_no_form(self):
        import draw, waivers
        for fair in ("Claimant waives any and all liens for work furnished through 2026-01-31.", "The undersigned does hereby waive and release any and all lien on account of labor furnished to this date.",
                     "Claimant releases all lien rights to the extent of the payment of $1,500.00 received.", "This waiver does not release any lien rights for retainage.", "This is not a full and final release.", "The claimant has not been paid in full."):
            with self.subTest(fair): self.assertIsNone(draw.gives_up_all(fair))
        for wide in ("The vendor surrenders its lien rights entirely.", "Claimant waives its lien and right to claim a lien on the property.", "The undersigned releases the owner from liens of every kind."):
            with self.subTest(wide): self.assertIsNotNone(draw.gives_up_all(wide))
        self.assertEqual(waivers.reads_as("Invoice 12 from Sample Builders for roofing at 1 Example Way, total due 500.00", {"property": {"state": "TX"}}), set())


if __name__ == "__main__":
    unittest.main()
