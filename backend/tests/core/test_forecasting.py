"""Forecasts. Every expectation can be checked by hand or against data held back."""

import unittest

import numpy as np
import pandas as pd

from backend.core.analysis.forecasting import Forecaster, Method, StraightLine
from backend.core.analysis.reading import Reading
from backend.core.problems import NotPossible


def reading(times, values, time="date"):
    return Reading(pd.DataFrame({time: times, "revenue": values}))


def forecast(times, values):
    return Forecaster().forecast(reading(times, values))


class TestForecast(unittest.TestCase):
    def test_the_expected_value_covers_30_days_whatever_a_row_is(self):
        # About 1,000 a day. The rows are days, weeks or months; the next 30 days are the same.
        cases = {"D": (1000, 30, "next 30 days"), "W": (7000, 4, "next 4 weeks"), "MS": (30000, 1, "next month (November 2025)")}
        for freq, (value, rows, horizon) in cases.items():
            result = forecast(pd.date_range("2025-01-06", periods=9, freq=freq), [value * (1 + i / 1000) for i in range(9)])
            self.assertEqual((result.horizon, len(result.future)), (horizon, rows))
            self.assertAlmostEqual(result.expected / (value * rows), 1, delta=0.05, msg=freq)

    def test_months_held_back_are_predicted(self):
        times = pd.date_range("2021-01-01", periods=60, freq="MS")
        truth = 1000 + 5 * np.arange(60) + 300 * np.sin(2 * np.pi * np.arange(60) / 12)
        for hidden in (3, 6, 9):
            result = forecast(times[:-hidden], truth[:-hidden])
            self.assertEqual((result.method, result.reason), ("Prophet", "a yearly rhythm"))
            self.assertLess(abs(result.expected - truth[-hidden]) / truth[-hidden], 0.1)

    def test_growth_is_not_a_season(self):
        result = forecast(pd.date_range("2025-01-01", periods=200), [100.0 + i for i in range(200)])
        self.assertEqual(result.reason, "a lasting trend")
        self.assertAlmostEqual(result.expected, sum(300 + i for i in range(30)), delta=300)

    def test_steady_values_use_smoothing(self):
        result = forecast(pd.date_range("2024-01-01", periods=20, freq="MS"), [1000 + (-1) ** i * 5 for i in range(20)])
        self.assertEqual(result.method, "Exponential smoothing")
        self.assertAlmostEqual(result.expected, 1000, delta=20)

    def test_things_that_only_exist_are_never_negative(self):
        result = forecast(pd.date_range("2025-01-01", periods=9), [90 - 10 * i for i in range(9)])
        self.assertGreaterEqual(min(result.expected, result.low, *(p.low for p in result.future)), 0)

    def test_what_cannot_be_forecast_is_explained(self):
        with self.assertRaisesRegex(NotPossible, "date"):
            Forecaster().forecast(Reading(pd.DataFrame({"region": ["a", "b"], "revenue": [1.0, 2.0]})))
        with self.assertRaisesRegex(NotPossible, "3 points"):
            forecast(["2025-01-01", "2025-01-02"], [1.0, 2.0])


class TestRange(unittest.TestCase):
    def test_the_same_question_gets_the_same_range(self):
        noise = np.random.default_rng(2).normal(0, 20, 60)
        first, second = (forecast(pd.date_range("2025-01-01", periods=60), 100 + 5 * np.arange(60) + noise) for _ in range(2))
        self.assertEqual(first.method, "Prophet")
        self.assertEqual((first.low, first.high), (second.low, second.high))

    def test_it_is_wide_for_noise_and_narrow_for_a_line(self):
        chance = np.random.default_rng(1)
        width = {}
        for name, noise in (("line", 0.1), ("noise", 200)):
            result = forecast(pd.date_range("2025-01-01", periods=9), 1000 + 10 * np.arange(9) + chance.normal(0, noise, 9))
            width[name] = result.high - result.low
        self.assertGreater(width["noise"], 100 * width["line"])

    def test_it_holds_about_as_often_as_it_says(self):
        chance = np.random.default_rng(3)
        inside = 0
        for _ in range(60):
            values = 1000 + chance.normal(0, 50, 39)
            result = forecast(pd.date_range("2025-01-01", periods=9), values[:9])
            inside += result.low <= values[9:].sum() <= result.high
        self.assertTrue(38 <= inside <= 58, inside)  # 80% of 60 is 48


class TestChart(unittest.TestCase):
    def test_every_value_stands_on_its_own_date(self):
        for periods, freq in ((8, "D"), (30, "MS"), (200, "D"), (295, "3D")):
            times = pd.date_range("2024-01-01", periods=periods, freq=freq)
            values = [1000.0 + i for i in range(periods)]
            result = forecast(times, values)
            truth = dict(zip(times.strftime("%Y-%m-%d"), values))
            self.assertEqual([p.value for p in result.past], [truth[p.label] for p in result.past])
            self.assertEqual(result.past[-1].label, f"{times[-1]:%Y-%m-%d}")
            self.assertGreater(result.future[0].label, result.past[-1].label)

    def test_the_most_likely_value_lies_inside_its_range(self):
        result = forecast(pd.date_range("2025-01-01", periods=60), 100 + np.random.default_rng(2).normal(0, 20, 60))
        self.assertTrue(all(p.low <= p.value <= p.high for p in result.future))


class TestOwnMethods(unittest.TestCase):
    class Zero(Method):
        name = "Zero"

        def fits(self, past):
            return "because it is a test"

        def futures(self, past, horizon):
            return np.zeros(horizon.steps), np.zeros((horizon.steps, 1000))

    class Broken(Zero):
        name = "Broken"

        def futures(self, past, horizon):
            raise RuntimeError("x")

    past = reading(pd.date_range("2025-01-01", periods=9), [float(i) for i in range(9)])

    def test_a_new_method_is_a_new_class(self):
        result = Forecaster([self.Zero(), StraightLine()]).forecast(self.past)
        self.assertEqual((result.method, result.reason, result.expected), ("Zero", "because it is a test", 0))

    def test_a_method_that_fails_is_replaced_by_a_line(self):
        result = Forecaster([self.Broken()]).forecast(self.past)
        self.assertEqual((result.method, result.reason), ("Straight line", "Broken was not possible"))
        self.assertGreater(result.expected, 0)


if __name__ == "__main__":
    unittest.main()
