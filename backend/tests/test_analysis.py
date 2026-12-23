"""Findings, forecasts and drivers. Every expectation can be checked by hand or against data held back."""

import unittest

import numpy as np
import pandas as pd

from backend import analysis as an


def frame(times, values, time="date", value="revenue"):
    return pd.DataFrame({time: times, value: values})


def number(text):
    return float(text.replace(",", ""))


class TestColumns(unittest.TestCase):
    def test_ids_are_whole_words(self):
        df = pd.DataFrame({"id": [1], "product_id": [2], "customerId": [3], "zip_code": [4], "paid_amount": [5.0]})
        self.assertEqual(an.metric_column(df), "paid_amount")
        for name in ("bid_price", "width", "residents", "video_views"):
            self.assertEqual(an.metric_column(pd.DataFrame({name: [1.5]})), name)

    def test_revenue_comes_first(self):
        self.assertEqual(an.metric_column(pd.DataFrame({"quantity": [1], "total_revenue": [2.0]})), "total_revenue")

    def test_times_are_recognised_by_name_and_content(self):
        for name, values in {"date": ["2026-01-01", "2026-01-02"], "month": ["2026-01", "2026-02"], "sold_on": ["2026-01-01", "2026-01-02"], "year": [2024, 2025], "createdAt": pd.to_datetime(["2026-01-01", "2026-01-02"])}.items():
            self.assertEqual(an.time_column(pd.DataFrame({name: values, "x": [1.0, 2.0]})), name)

    def test_other_columns_are_not_times(self):
        for name, values in {"candidate": ["Asha", "Ravi"], "lifetime_value": [3.0, 4.0], "holiday": ["Diwali", "Holi"], "month": [1, 2], "update_count": [4, 5]}.items():
            self.assertIsNone(an.time_column(pd.DataFrame({name: values})), name)

    def test_a_time_with_a_zone_is_understood(self):
        self.assertEqual(an.time_column(pd.DataFrame({"month": pd.date_range("2025-01-01", periods=3, freq="MS", tz="America/Los_Angeles")})), "month")


class TestFindings(unittest.TestCase):
    def titles(self, values):
        months = [str(m)[:7] for m in pd.date_range("2024-01-01", periods=len(values), freq="MS")]
        return [f["title"] for f in an.findings(frame(months, values, "month"))]

    def test_steady_values_have_no_findings(self):
        self.assertEqual(self.titles([100, 102, 98, 101, 99, 100, 103, 97, 100, 101, 99, 100]), [])

    def test_one_unusual_month_is_one_story(self):
        titles = self.titles([100, 102, 98, 101, 99, 400, 103, 97, 100, 101, 99, 100])
        self.assertEqual(titles, ["Z-Score Anomaly Detected", "IQR Outliers Found"])

    def test_a_rising_trend_has_a_rising_chart(self):
        self.assertEqual(self.titles([100 + 10 * i for i in range(12)]), ["📈 Upward Trend"])
        self.assertEqual(self.titles([210 - 10 * i for i in range(12)]), ["📉 Downward Trend"])

    def test_a_step_is_a_level_shift(self):
        self.assertIn("Level Shift Detected", self.titles([100, 101, 99, 100, 102, 98, 200, 201, 199, 200, 202, 198]))

    def test_small_losses_are_not_a_shift(self):
        self.assertEqual(self.titles([-100, -99] * 6), [])

    def test_a_shrinking_loss_is_an_upward_trend(self):
        self.assertIn("📈 Upward Trend", self.titles([-210 + 10 * i for i in range(12)]))


    def test_single_records_have_no_trend(self):
        # Several rows per day are records or groups, and their order inside a day means nothing.
        days = [f"2026-01-{1 + i // 4:02}" for i in range(80)]
        records = frame(days, [100.0 - i for i in range(80)])
        self.assertEqual([f["title"] for f in an.findings(records)], [])

    def test_the_usual_range_of_a_positive_number_is_positive(self):
        text = an.findings(frame([f"2026-01-{i:02}" for i in range(1, 13)], [1, 40, 60, 2, 50, 70, 3, 45, 65, 4, 55, 500]))[1]["description"]
        self.assertIn("[0, ", text)


class TestForecast(unittest.TestCase):
    def test_the_same_question_gets_the_same_range(self):
        noise = np.random.default_rng(2).normal(0, 20, 60)
        first, second = (an.forecast(frame(pd.date_range("2025-01-01", periods=60), 100 + 5 * np.arange(60) + noise)) for _ in range(2))
        self.assertIn("Prophet", first["model_used"])
        self.assertEqual(first["confidence_interval"], second["confidence_interval"])

    def test_expected_value_covers_30_days_whatever_a_row_is(self):
        # About 1,000 a day. The rows are days, weeks or months; the next 30 days are the same.
        cases = {"D": (1000, 30, "next 30 days"), "W": (7000, 4, "next 4 weeks"), "MS": (30000, 1, "next month (November 2025)")}
        for freq, (value, rows, horizon) in cases.items():
            result = an.forecast(frame(pd.date_range("2025-01-06", periods=9, freq=freq), [value * (1 + i / 1000) for i in range(9)]))
            self.assertEqual(result["horizon"], horizon)
            self.assertAlmostEqual(result["expected_number"] / (value * rows), 1, delta=0.05, msg=freq)

    def test_the_demo_shops_next_month_is_about_a_month(self):
        from backend.data_sources import demo_source
        from backend.database import run_query

        demo = demo_source()
        months = run_query(demo.engine, "SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month").rows
        dates = run_query(demo.engine, "SELECT date, SUM(revenue) AS revenue FROM sales GROUP BY date").rows
        for rows in (months, dates):
            self.assertTrue(400_000 < an.forecast(rows)["expected_number"] < 2_500_000)

    def test_months_held_back_are_predicted(self):
        times = pd.date_range("2021-01-01", periods=60, freq="MS")
        truth = 1000 + 5 * np.arange(60) + 300 * np.sin(2 * np.pi * np.arange(60) / 12)
        for hidden in (3, 6, 9):
            result = an.forecast(frame(times[:-hidden], truth[:-hidden]))
            self.assertIn("Prophet", result["model_used"])
            self.assertLess(abs(result["expected_number"] - truth[-hidden]) / truth[-hidden], 0.1)

    def test_growth_is_not_a_season(self):
        result = an.forecast(frame(pd.date_range("2025-01-01", periods=200), [100.0 + i for i in range(200)]))
        self.assertNotIn("season", result["model_used"].lower())
        self.assertAlmostEqual(result["expected_number"], sum(300 + i for i in range(30)), delta=300)

    def test_the_interval_is_wide_for_noise_and_narrow_for_a_line(self):
        rng = np.random.default_rng(1)
        times = pd.date_range("2025-01-01", periods=9)
        width = {}
        for name, noise in (("line", 0.1), ("noise", 200)):
            low, high = (number(x) for x in an.forecast(frame(times, 1000 + 10 * np.arange(9) + rng.normal(0, noise, 9)))["confidence_interval"].split(" to "))
            width[name] = high - low
        self.assertGreater(width["noise"], 100 * width["line"])

    def test_the_interval_holds_about_as_often_as_it_says(self):
        rng = np.random.default_rng(3)
        inside = 0
        for _ in range(60):
            values = 1000 + rng.normal(0, 50, 39)
            low, high = (number(x) for x in an.forecast(frame(pd.date_range("2025-01-01", periods=9), values[:9]))["confidence_interval"].split(" to "))
            inside += low <= values[9:].sum() <= high
        self.assertTrue(38 <= inside <= 58, inside)  # 80% of 60 is 48

    def test_the_chart_puts_every_value_on_its_own_date(self):
        for periods, freq in ((8, "D"), (30, "MS"), (200, "D"), (295, "3D")):
            times = pd.date_range("2024-01-01", periods=periods, freq=freq)
            values = [1000.0 + i for i in range(periods)]
            chart = an.forecast(frame(times, values))["forecast_data"]
            self.assertEqual(len(chart["dates"]), len(chart["actual"]))
            self.assertEqual(len(chart["dates"]), len(chart["forecast"]))
            truth = dict(zip(times.strftime("%Y-%m-%d"), values))
            for date, value in zip(chart["dates"], chart["actual"]):
                self.assertEqual(value, truth.get(date), (periods, freq, date))
            self.assertIsNotNone(chart["forecast"][-1])

    def test_steady_values_use_smoothing(self):
        result = an.forecast(frame(pd.date_range("2024-01-01", periods=20, freq="MS"), [1000 + (-1) ** i * 5 for i in range(20)]))
        self.assertIn("Smoothing", result["model_used"])
        self.assertAlmostEqual(result["expected_number"], 1000, delta=20)

    def test_things_that_only_exist_are_never_negative(self):
        result = an.forecast(frame(pd.date_range("2025-01-01", periods=9), [90 - 10 * i for i in range(9)]))
        self.assertGreaterEqual(result["expected_number"], 0)

    def test_what_cannot_be_forecast_is_explained(self):
        with self.assertRaisesRegex(an.NotPossible, "date"):
            an.forecast(pd.DataFrame({"region": ["a", "b"], "revenue": [1.0, 2.0]}))
        with self.assertRaisesRegex(an.NotPossible, "3 points"):
            an.forecast(frame(["2025-01-01", "2025-01-02"], [1.0, 2.0]))


class TestDrivers(unittest.TestCase):
    def shop(self, rows):
        rng = np.random.default_rng(0)
        quantity, services = rng.integers(1, 10, rows), rng.integers(0, 2, rows)
        return pd.DataFrame({"category": np.where(services, "Services", "Storage"), "region": rng.choice(["North", "South"], rows), "quantity": quantity, "revenue": quantity * np.where(services, 1000.0, 10.0)})

    def test_the_real_driver_is_found(self):
        result = an.drivers(self.shop(300))
        self.assertIn("category", result["contributions"][0]["feature"])
        self.assertGreater(result["model_quality"], 0.8)
        self.assertTrue(all("region" not in c["feature"] for c in result["contributions"][:2]))

    def test_a_handful_of_rows_is_refused(self):
        with self.assertRaisesRegex(an.NotPossible, "30 rows"):
            an.drivers(self.shop(4))

    def test_a_model_that_explains_nothing_says_so(self):
        noise = self.shop(200)
        noise["revenue"] = np.random.default_rng(5).normal(100, 10, 200)
        with self.assertRaisesRegex(an.NotPossible, "do not explain"):
            an.drivers(noise)

    def test_two_servers_on_one_computer_do_not_block_each_other(self):
        # With all processors for each, the waiting threads of two processes slowed each other down from 0.5 to 46 seconds.
        import subprocess
        import sys

        work = "import numpy as np, pandas as pd; from backend.analysis import drivers; r = np.random.default_rng(0); q = r.integers(1, 9, 200); t = pd.DataFrame({'q': q, 'revenue': q * 10.0 + r.normal(0, 1, 200)}); [drivers(t) for _ in range(5)]"
        both = [subprocess.Popen([sys.executable, "-W", "ignore", "-c", work]) for _ in range(3)]
        self.assertEqual([process.wait(timeout=45) for process in both], [0, 0, 0])

    def test_it_does_not_claim_a_cause(self):
        self.assertIn("does not prove", an.drivers(self.shop(200))["recommendation"])


if __name__ == "__main__":
    unittest.main()
