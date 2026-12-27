"""What stands out in a result, in words that need no course in statistics."""

import unittest

import numpy as np
import pandas as pd

from backend.core.analysis.findings import Detector, Finding, Findings
from backend.core.analysis.reading import Reading


def months(values, unit=None):
    labels = [str(m)[:7] for m in pd.date_range("2024-01-01", periods=len(values), freq="MS")]
    return Findings().look(Reading(pd.DataFrame({"month": labels, "revenue": values})), unit)


class TestUnusualValues(unittest.TestCase):
    def test_steady_values_have_no_findings(self):
        self.assertEqual(months([100, 102, 98, 101, 99, 100, 103, 97, 100, 101, 99, 100]), [])

    def test_one_unusual_month_is_one_story(self):
        found = months([100, 102, 98, 101, 99, 400, 103, 97, 100, 101, 99, 100], "$")
        self.assertEqual(found, [Finding("unusual", "June 2024 stands out", "$400 is far above the usual range of about $95.6 to $105.", ["2024-06"])])

    def test_two_unusual_months_are_named(self):
        found = months([100, 102, 98, 101, 20, 400, 103, 97, 100, 101, 99, 100])
        self.assertEqual((found[0].title, found[0].points), ("2 values stand out", ["2024-05", "2024-06"]))
        self.assertIn("May 2024 and June 2024", found[0].text)

    def test_the_usual_range_of_a_positive_number_is_positive(self):
        self.assertIn("usual range of about 0 to", months([1, 40, 60, 2, 50, 70, 3, 45, 65, 4, 55, 500])[0].text)

    def test_when_most_values_are_the_same_the_others_still_stand_out(self):
        found = months([5.0] * 14 + [90.0])
        self.assertEqual((found[0].kind, found[0].points), ("unusual", ["2025-03"]))
        self.assertIn("Most values are 5", found[0].text)

    def test_a_handful_of_groups_is_a_comparison_and_not_an_accident(self):
        self.assertEqual(Findings().look(Reading(pd.DataFrame({"region": list("abcd"), "revenue": [1.0, 1.1, 0.9, 50.0]}))), [])

    def test_one_group_in_one_month_is_named(self):
        rows = pd.DataFrame([(str(m)[:7], region, 100.0 + i % 5) for i, m in enumerate(pd.date_range("2024-01-01", periods=12, freq="MS")) for region in ("North", "South")], columns=["month", "region", "revenue"])
        rows.loc[5, "revenue"] = 900.0
        found = Findings().look(Reading(rows))
        self.assertEqual([(f.title, f.points) for f in found], [("South in March 2024 stands out", ["2024-03"])])

    def test_one_of_many_groups_is_named(self):
        rows = pd.DataFrame({"city": [f"City {i}" for i in range(9)] + ["Pune"], "visitors": [10.0, 11, 9, 10, 12, 11, 10, 9, 10, 95]})
        self.assertEqual([(f.title, f.points) for f in Findings().look(Reading(rows))], [("Pune stands out", ["Pune"])])

    def test_many_unusual_records_are_counted_and_not_listed(self):
        rows = pd.DataFrame({"date": [f"2026-01-{1 + i // 4:02}" for i in range(100)], "revenue": [10.0 + i % 5 for i in range(90)] + [500.0 + i for i in range(10)]})
        found = Findings().look(Reading(rows))
        self.assertEqual([f.kind for f in found], ["unusual"])
        self.assertEqual((found[0].title, found[0].points), ("10 of 100 rows are unusual", []))
        self.assertIn("The highest is 509", found[0].text)


class TestDevelopment(unittest.TestCase):
    def kinds(self, values):
        return [f.kind for f in months(values)]

    def test_a_steady_climb_is_a_trend(self):
        found = months([100 + 10 * i for i in range(12)])
        self.assertEqual(found, [Finding("trend", "Revenue is rising", "From about 100 in January 2024 to 210 in December 2024, up 110%.", ["2024-01", "2024-12"])])
        self.assertEqual(months([210 - 10 * i for i in range(12)])[0].title, "Revenue is falling")

    def test_a_step_is_a_new_level_and_not_a_trend(self):
        found = months([100, 101, 99, 100, 102, 98, 200, 201, 199, 200, 202, 198])
        self.assertEqual(found, [Finding("shift", "Revenue is higher since July 2024", "200 on average from then on, 100 before.", ["2024-07"])])

    def test_one_unusual_month_is_not_a_trend_too(self):
        self.assertEqual(self.kinds([100, 102, 98, 101, 99, 400, 103, 97, 100, 101, 99, 100]), ["unusual"])

    def test_losses(self):
        self.assertEqual(self.kinds([-100, -99] * 6), [])
        self.assertEqual(months([-210 + 10 * i for i in range(12)])[0].title, "Revenue is rising")

    def test_a_season_is_neither_a_step_nor_a_trend(self):
        self.assertEqual(self.kinds([1000 + 300 * np.sin(2 * np.pi * i / 12) for i in range(36)]), [])

    def test_chance_is_rarely_taken_for_a_development(self):
        chance = np.random.default_rng(4)
        wrong = sum(any(f.kind in ("trend", "shift") for f in months(1000 + chance.normal(0, 150, 24))) for _ in range(200))
        self.assertLess(wrong, 12)  # of 200

    def test_single_records_have_no_development(self):
        # Several rows per day are records or groups, and their order inside a day means nothing.
        rows = pd.DataFrame({"date": [f"2026-01-{1 + i // 4:02}" for i in range(80)], "revenue": [100.0 - i for i in range(80)]})
        self.assertEqual(Findings().look(Reading(rows)), [])


class TestOwnDetectors(unittest.TestCase):
    def test_a_new_test_is_a_new_class(self):
        class Zeros(Detector):
            def look(self, series):
                empty = [label for label, value in zip(series.labels, series.values) if value == 0]
                return Finding("zeros", f"{len(empty)} empty months", "Nothing was sold.", empty) if empty else None

        found = Findings([*Findings.STANDARD, Zeros()]).look(Reading(pd.DataFrame({"month": ["2026-01", "2026-02", "2026-03"], "revenue": [1.0, 0.0, 2.0]})))
        self.assertEqual([(f.kind, f.points) for f in found], [("zeros", ["2026-02"])])


if __name__ == "__main__":
    unittest.main()
