import re, sys, unittest
from pathlib import Path
ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "skills/construction-draw/scripts"), str(ROOT / "tools")]
import make_waiver_forms as M
from engine import DrawError
from waivers import BY_HAND, fill, select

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
        self.assertEqual(select("TX", "conditional", "progress", {"contractor": {"contract_date": "2022-01-01"}})[1], [])
        self.assertIsNone(select("MO", "unconditional", "final", {"property": {}})[0])
    def test_bad_state(self):
        with self.assertRaises(DrawError): select("Texas", "conditional", "progress", {})

if __name__ == "__main__":
    unittest.main()
