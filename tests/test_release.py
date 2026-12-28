"""Publication regressions using disposable copies of the shipped examples."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from helpers import ROOT, home
from draw import Job
from engine import DrawError, build_pay_app, load
from reserve import build_reserve


class Release(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict("os.environ", {})
        env.start()
        self.addCleanup(env.stop)
        home(self.root / "cache")

    def sample(self, name):
        return shutil.copytree(ROOT / "examples" / name, self.root / name,
                               ignore=shutil.ignore_patterns("out*"))

    def test_minimum_uses_proceeds(self):
        p = self.sample("construction-loan")
        path = p / "project.json"
        data = json.loads(path.read_text())
        for amount, expected in [(180000, True), (173000, False)]:
            data["loan"]["minimum_draw"] = amount
            path.write_text(json.dumps(data))
            job = Job(p, 2)
            self.assertEqual(job.main.loan_this_draw, 17300000)
            self.assertEqual(any(f["rule"] == "below-minimum" for f in job.findings), expected)

    def test_floor_requires_proof(self):
        p = self.sample("reserve-fannie-mae")
        project, data = load(p / "project.json"), load(p / "draws/01/draw.json")
        data.pop("lender_balance_file")
        for opening, stop in [("55000", True), ("58874", False), ("58873.99", True)]:
            project["reserve"]["opening_balance"] = opening
            for with_amount in (False, True):
                if with_amount:
                    data["lender_balance"] = str(build_reserve(project, data, []).available / 100)
                else:
                    data.pop("lender_balance", None)
                r = build_reserve(project, data, [])
                self.assertEqual(any(f["level"] == "STOP" and f["rule"].startswith("lender-balance-") for f in r.findings), stop)

    def test_late_approval(self):
        p = self.sample("contractor-pay-app") / "draws"
        prior = build_pay_app(load(p / "01/pay_app.json"))
        data = load(p / "02/pay_app.json")
        for when, expected in [("2026-03-15", True), ("2026-02-28", False)]:
            data["change_orders"][0]["date"] = when
            app = build_pay_app(data, prior)
            self.assertEqual(any(f["rule"] == "approval-after-period" for f in app.findings), expected)

    def test_changed_output(self):
        p = self.sample("contractor-pay-app")
        job = Job(p, 2)
        job.build()
        Job(p, 2).was_built()
        (job.dir / "out/draw_02_package.pdf").write_bytes(b"wrong document")
        with self.assertRaisesRegex(DrawError, "output"):
            Job(p, 2).was_built()

    def test_keep_previous_files(self):
        p = self.sample("contractor-pay-app")
        job = Job(p, 2)
        for name in ("out_new", "out_previous", "out"):
            folder = job.dir / name
            folder.mkdir()
            (folder / (name + ".txt")).write_text(name)
        job.build()
        for name in ("out_new", "out_previous", "out"):
            self.assertEqual(len(list(job.dir.rglob(name + ".txt"))), 1, name)

    def test_budget_approval(self):
        p = self.sample("construction-loan")
        path = p / "project.json"
        data = json.loads(path.read_text())
        for date, signer, level in [("2099-01-01", "Bank", "STOP"), ("2026-02-10", "   ", "STOP"), ("2026-03-01", "Bank", "REVIEW")]:
            with self.subTest(date=date):
                data["budget_changes"][0].update(date=date, approved_by=signer)
                path.write_text(json.dumps(data))
                job = Job(p, 2)
                self.assertEqual(len(job.main.changes), int(level != "STOP"))
                self.assertTrue(any(f["level"] == level and "Budget change 1" in f["text"] for f in job.findings))
