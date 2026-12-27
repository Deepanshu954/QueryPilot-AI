"""Which columns go together with a number, and how."""

import subprocess
import sys
import unittest

import numpy as np
import pandas as pd

from backend.core.analysis.drivers import DriverFinder
from backend.core.analysis.reading import Reading
from backend.core.problems import NotPossible


def shop(rows):
    chance = np.random.default_rng(0)
    quantity, services = chance.integers(1, 10, rows), chance.integers(0, 2, rows)
    return pd.DataFrame({
        "id": range(rows),
        "date": pd.date_range("2025-01-01", periods=rows).strftime("%Y-%m-%d"),
        "customer": [f"customer {i}" for i in range(rows)],
        "category": np.where(services, "Services", "Storage"),
        "region": chance.choice(["North", "South"], rows),
        "quantity": quantity,
        "revenue": quantity * np.where(services, 1000.0, 10.0),
    })


def find(rows):
    return DriverFinder().find(Reading(rows))


class TestDrivers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = find(shop(300))

    def test_the_real_drivers_come_first(self):
        self.assertEqual([d.column for d in self.report.drivers[:2]], ["category", "quantity"])
        self.assertGreater(self.report.drivers[0].share, 0.5)
        self.assertGreater(self.report.quality, 0.8)
        self.assertEqual((self.report.metric, self.report.rows), ("revenue", 300))

    def test_the_shares_are_parts_of_a_whole(self):
        self.assertAlmostEqual(sum(d.share for d in self.report.drivers), 1, delta=0.01)

    def test_every_value_says_how_much_it_adds(self):
        effects = {e.label: e.amount for e in self.report.drivers[0].effects}
        self.assertEqual(set(effects), {"Services", "Storage"})
        # Services bring about 5,000 and Storage about 50. The average lies between them.
        self.assertGreater(effects["Services"], 1500)
        self.assertLess(effects["Storage"], -1500)

    def test_numbers_are_compared_in_thirds(self):
        low, middle, high = self.report.drivers[1].effects
        self.assertEqual((low.label, middle.label, high.label), ("1 to 4", "5 to 6", "7 to 9"))
        self.assertLess(low.amount, 0)
        self.assertLess(low.amount, middle.amount)
        self.assertLess(middle.amount, high.amount)

    def test_a_number_with_two_values_has_two_effects(self):
        rows = shop(120)
        rows["quantity"] = [1, 5] * 60
        rows["revenue"] = rows["quantity"] * 100.0
        self.assertEqual([e.label for e in find(rows).drivers[0].effects], ["1", "5"])

    def test_names_and_ids_are_no_drivers(self):
        self.assertTrue({d.column for d in self.report.drivers} <= {"category", "quantity", "region", "month"})

    def test_a_handful_of_rows_is_refused(self):
        with self.assertRaisesRegex(NotPossible, "30 rows"):
            find(shop(4))

    def test_a_model_that_explains_nothing_says_so(self):
        noise = shop(200)
        noise["revenue"] = np.random.default_rng(5).normal(100, 10, 200)
        with self.assertRaisesRegex(NotPossible, "do not explain"):
            find(noise)

    def test_without_other_columns_there_is_nothing_to_find(self):
        with self.assertRaisesRegex(NotPossible, "no other columns"):
            find(shop(40)[["id", "revenue"]])
        with self.assertRaisesRegex(NotPossible, "no column with numbers"):
            find(shop(40)[["region"]])

    def test_two_servers_on_one_computer_do_not_block_each_other(self):
        # With all processors for each, the waiting threads of two processes slowed each other down from 0.5 to 46 seconds.
        work = "import numpy as np, pandas as pd; from backend.core.analysis.drivers import DriverFinder; from backend.core.analysis.reading import Reading; r = np.random.default_rng(0); q = r.integers(1, 9, 200); t = pd.DataFrame({'q': q, 'revenue': q * 10.0 + r.normal(0, 1, 200)}); [DriverFinder().find(Reading(t)) for _ in range(5)]"
        both = [subprocess.Popen([sys.executable, "-W", "ignore", "-c", work]) for _ in range(3)]
        self.assertEqual([process.wait(timeout=45) for process in both], [0, 0, 0])


if __name__ == "__main__":
    unittest.main()
