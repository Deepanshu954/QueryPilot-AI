"""Which column is the time, which number matters, and what the page gets to see."""

import datetime
import unittest
import uuid

import pandas as pd

from backend.core.analysis.reading import Reading
from backend.core.cells import cells, shortened


class TestReading(unittest.TestCase):
    def metric(self, **columns):
        return Reading(pd.DataFrame(columns)).metric

    def time(self, **columns):
        return Reading(pd.DataFrame(columns)).time

    def test_ids_are_whole_words(self):
        self.assertEqual(self.metric(id=[1], product_id=[2], customerId=[3], zip_code=[4], paid_amount=[5.0]), "paid_amount")
        for name in ("bid_price", "width", "residents", "video_views"):
            self.assertEqual(self.metric(**{name: [1.5]}), name)

    def test_revenue_comes_first(self):
        self.assertEqual(self.metric(quantity=[1], total_revenue=[2.0]), "total_revenue")

    def test_times_are_recognised_by_name_and_content(self):
        for name, values in {"date": ["2026-01-01", "2026-01-02"], "month": ["2026-01", "2026-02"], "sold_on": ["2026-01-01", "2026-01-02"], "year": [2024, 2025], "createdAt": pd.to_datetime(["2026-01-01", "2026-01-02"])}.items():
            self.assertEqual(self.time(**{name: values, "x": [1.0, 2.0]}), name)

    def test_other_columns_are_not_times(self):
        for name, values in {"candidate": ["Asha", "Ravi"], "lifetime_value": [3.0, 4.0], "holiday": ["Diwali", "Holi"], "month": [1, 2], "update_count": [4, 5]}.items():
            self.assertIsNone(self.time(**{name: values}), name)

    def test_a_time_with_a_zone_is_understood(self):
        self.assertEqual(self.time(month=pd.date_range("2025-01-01", periods=3, freq="MS", tz="America/Los_Angeles")), "month")


class TestSeries(unittest.TestCase):
    def test_one_value_per_time_is_put_in_order(self):
        series = Reading(pd.DataFrame({"month": ["2026-02", "2026-01"], "revenue": [2.0, 1.0]})).series()
        self.assertEqual((series.labels, list(series.values), series.in_time), (["2026-01", "2026-02"], [1.0, 2.0], True))

    def test_several_rows_per_time_have_no_order(self):
        self.assertFalse(Reading(pd.DataFrame({"day": ["2026-01-01"] * 2, "revenue": [2.0, 1.0]})).series().in_time)

    def test_without_a_time_the_name_is_the_label(self):
        series = Reading(pd.DataFrame({"region": ["North", "South"], "revenue": [2.0, None]})).series()
        self.assertEqual((series.labels, list(series.values)), (["North"], [2.0]))

    def test_every_value_has_a_name_when_its_words_are_unique(self):
        def names(**columns):
            return Reading(pd.DataFrame(columns)).series().names

        self.assertEqual(names(month=["2026-01", "2026-02"], n=[1, 2]), ["January 2026", "February 2026"])
        self.assertEqual(names(region=["North", "South"], n=[1, 2]), ["North", "South"])
        self.assertEqual(names(month=["2026-01", "2026-01"], region=["North", "South"], n=[1, 2]), ["North in January 2026", "South in January 2026"])
        self.assertEqual(names(kind=["a", "a"], region=["North", "South"], n=[1, 2]), ["a, North", "a, South"])
        self.assertIsNone(names(day=["2026-01-01"] * 2, region=["North", "North"], n=[1, 2]))  # single records have no names
        self.assertIsNone(names(id=[7, 8], n=[1, 2]))

    def test_without_a_number_there_is_none(self):
        self.assertIsNone(Reading(pd.DataFrame({"region": ["North"]})).series())


class TestCells(unittest.TestCase):
    def test_every_kind_of_value_becomes_something_a_page_can_show(self):
        rows = pd.DataFrame({
            "day": [datetime.date(2026, 1, 31), None],
            "month": pd.to_datetime(["2026-01-01", "2026-02-01"]),
            "moment": pd.to_datetime(["2026-01-01 10:30", "2026-02-01 00:00"]),
            "amount": [1.5, float("nan")],
            "endless": [float("inf"), 2.0],
            "key": [uuid.UUID(int=1), None],
            "tags": [["a", "b"], None],
            "yes": [True, False],
            "picture": [b"12345", None],
        })
        first, second = cells(rows)
        self.assertEqual(first, ["2026-01-31", "2026-01-01", "2026-01-01T10:30:00", 1.5, None, "00000000-0000-0000-0000-000000000001", ["a", "b"], True, "5 bytes"])
        self.assertEqual(second, [None, "2026-02-01", "2026-02-01T00:00:00", None, 2.0, None, None, False, None])

    def test_numbers_too_long_for_a_browser_become_text(self):
        self.assertEqual(cells(pd.DataFrame({"id": [1234567890123456789, 5]})), [["1234567890123456789"], [5]])

    def test_long_texts_can_be_shortened(self):
        self.assertEqual([shortened(v, 3) for v in ("abc", "abcd", 12345, None, ["a"], ["a", "b"])], ["abc", "abc…", 12345, None, '["a…', '["a…'])

    def test_no_rows(self):
        self.assertEqual(cells(pd.DataFrame({"id": []})), [])


if __name__ == "__main__":
    unittest.main()
