"""Operator panel regressions for fictional lender and contractor requests."""
import copy
import json
import unittest

from helpers import ROOT
from controls import forecast
from engine import DrawError, build_pay_app
from owner import build_draw
from reserve import build_reserve, freeze_reserve


def sample(filename, name="construction-loan"):
    return json.loads((ROOT / "examples" / name / filename).read_text(encoding="utf-8"))


def stops(obj):
    return {f["rule"] for f in obj.findings if f["level"] == "STOP"}


class Controls(unittest.TestCase):
    def setUp(self):
        self.first = sample("draws/01/pay_app.json")
        self.second = sample("draws/02/pay_app.json")
        self.prior = build_pay_app(self.first)

    def test_stock(self):
        line = self.second["lines"][2]
        line["stored"] = 20000
        self.assertIn("materials-roll", stops(build_pay_app(self.second, self.prior)))
        line["materials"].update(purchased=20000, evidence="Example plumbing invoice PL01")
        self.assertIn("materials-roll", stops(build_pay_app(self.second, self.prior)))
        line["materials"]["evidence"] = "New invoice PL-02"
        app = build_pay_app(self.second, self.prior)
        self.assertTrue(app.ok)
        self.assertEqual(app.payment_due, 19665000)
        line["materials"]["verified_by"] = " "
        self.assertIn("materials-roll", stops(build_pay_app(self.second, self.prior)))

    def test_orders(self):
        for index, edit in [(3, dict(description="Dog park")), (-1, dict(id="CO2")),
                            (-1, dict(description="Different roof")), (-1, dict(order_number=2))]:
            data = copy.deepcopy(self.second)
            data["lines"][index].update(edit)
            self.assertIn("order-match", stops(build_pay_app(data, self.prior)))
        line = self.second["lines"][-1]
        line.update(id="A", order_number=1, scheduled=22000, this_period=22000)
        self.second["lines"].append(dict(line, id="B", scheduled=-10000, this_period=0))
        self.assertIn("order-match", stops(build_pay_app(self.second, self.prior)))
        for item in self.second["lines"][-2:]:
            item.update(scheduled=6000, this_period=6000)
        app = build_pay_app(self.second, self.prior)
        self.assertTrue(app.ok)
        self.assertEqual(app.payment_due, 17765000)

    def test_pending_cannot_vanish(self):
        self.first["change_orders"] = [self.second["change_orders"].pop()]
        self.assertIn("order-match", stops(build_pay_app(self.second, build_pay_app(self.first))))

    def test_outlook(self):
        p = sample("project.json")
        app = build_pay_app(self.second, self.prior)
        def calculate():
            return build_draw(p, sample("draws/02/draw.json"), [sample("draws/01/closed.json")], app)
        with self.assertRaises(DrawError):
            p["cost_to_complete"] = "-0.01"
            calculate()
        p.pop("cost_to_complete")
        for changes in [p["budget_changes"], []]:
            p["budget_changes"] = changes
            draw = calculate()
            lines = forecast(draw, p, app)
            self.assertIn("527,000.00", lines[1])
            self.assertIn("20,000.00", lines[2])
            self.assertEqual((draw.loan_this_draw, draw.sources_left), (17300000, 54700000))
        app.other_changes[1]["amount"] = "38000.01"
        self.assertIn("shortfall 0.01", forecast(draw, p, app)[2])
        app.other_changes[1]["amount"] = "-100.00"
        self.assertIn("38,000.00", forecast(draw, p, app)[2])

    def test_equipment(self):
        name = "reserve-fannie-mae"
        p, data = [sample(path, name) for path in ("project.json", "draws/01/draw.json")]
        for location in ("Building A, units 101 to 112", "101, 102, 103"):
            bad = copy.deepcopy(data)
            bad["lines"][0].pop("installations")
            bad["lines"][0]["location"] = location
            self.assertIn("unit-register", stops(build_reserve(p, bad, [])))
        prior = freeze_reserve(build_reserve(p, data, []))
        later = sample("draws/02/draw.json", name)
        self.assertEqual(build_reserve(p, later, [prior]).total, 5012500)
        records = later["lines"][1]["installations"]
        records[1]["equipment_id"] = "fr101"
        self.assertIn("unit-register", stops(build_reserve(p, later, [prior])))
        records.pop()
        self.assertIn("unit-register", stops(build_reserve(p, later, [prior])))
