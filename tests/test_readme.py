"""The README quotes real output, real counts and real files. This fails when one of them drifts."""
import json, re, struct, subprocess, sys, tempfile, unittest
from pathlib import Path
R = Path(__file__).parent.parent
sys.path.insert(0, str(R / "tests"))
from helpers import home
T = (R / "README.md").read_text(encoding="utf-8")


class Readme(unittest.TestCase):
    def test_quoted_output_is_real(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); home(Path(t.name) / "h")
        r = subprocess.run([sys.executable, str(R / "skills/construction-draw/scripts/draw.py"), "check", str(R / "examples/broken-draw"), "2"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, "a draw with STOP items must not end like a clean one")
        said = [x for x in T.splitlines() if x.startswith("STOP   ") or re.match(r"\d+ STOP, ", x)]
        self.assertGreaterEqual(len(said), 4)
        for x in said: self.assertIn(x, r.stdout.splitlines())
        total = float(re.search(r"draw 2: ([\d,.]+)", r.stdout)[1].replace(",", ""))
        short = total - float(re.search(r"stated total is ([\d,]+\.\d\d)", r.stdout)[1].replace(",", ""))
        self.assertIn(f"made-up ${total:,.0f} draw", T)
        self.assertIn(f"${short:,.0f} short", T)
        stop, review = re.search(r"(\d+) STOP, (\d+) REVIEW", r.stdout).groups()
        self.assertIn(f"{stop} STOP items and {review} REVIEW items", T)

    def test_counts_match_the_register(self):
        ids = [f["id"] for f in json.loads((R / "skills/construction-draw/forms.json").read_text(encoding="utf-8"))["forms"]]
        n = lambda start: sum(i.startswith(start) for i in ids)
        hud = n("HUD-") - 1  # the handbook chapter is a rule page
        self.assertIn(f"{n('WAIVER-')} state lien waiver laws, {hud} HUD forms, 1 Freddie Mac form and {len(ids) - n('WAIVER-') - hud - 1} rule pages", T)

    def test_images_and_paths_exist(self):
        images = re.findall(r"docs/images/[\w-]+\.png", T)
        self.assertGreaterEqual(len(images), 4)
        for i in images:
            head = (R / i).read_bytes()[:24]
            self.assertEqual(head[:8], b"\x89PNG\r\n\x1a\n", i)
            self.assertGreaterEqual(struct.unpack(">I", head[16:20])[0], 1200, i)
        for e in re.findall(r"^\| `([\w-]+)` \| ", T.split("## Try it")[1], re.M): self.assertTrue((R / "examples" / e).is_dir(), e)


if __name__ == "__main__": unittest.main()
