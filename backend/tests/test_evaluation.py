"""The list of questions with known answers, and the judge that compares."""

import json
import unittest

import pandas as pd

from backend.container import Container
from backend.evaluation.judge import QUESTIONS, Judge, named_first, same_result
from backend.settings import Settings
from backend.tests.helpers import ScriptedModel


def frame(**columns):
    return pd.DataFrame(columns)


class TestSameResult(unittest.TestCase):
    def test_names_order_and_extra_columns_do_not_matter(self):
        expected = frame(region=["North", "South"], revenue=[1.0, 2.0])
        self.assertTrue(same_result(expected, frame(total=[2, 1], area=["South", "North"], share=[0.6, 0.4])))

    def test_values_have_to_stand_beside_the_right_names(self):
        self.assertFalse(same_result(frame(region=["North", "South"], revenue=[1.0, 2.0]), frame(region=["North", "South"], revenue=[2.0, 1.0])))

    def test_rounding_is_fine_and_other_numbers_are_not(self):
        self.assertTrue(same_result(frame(a=[58.3712]), frame(b=[58.37])))
        self.assertFalse(same_result(frame(a=[58.3712]), frame(b=[58.9])))

    def test_more_or_fewer_rows_are_wrong(self):
        self.assertFalse(same_result(frame(a=[1, 2]), frame(a=[1, 2, 3])))
        self.assertFalse(same_result(frame(a=[1, 2]), frame(a=[1])))

    def test_a_month_can_be_written_in_several_ways(self):
        self.assertTrue(same_result(frame(month=["2026-01"], n=[1]), frame(m=["2026-01-01"], n=[1])))


class TestNamedFirst(unittest.TestCase):
    """One thing is asked for, and the table shows all of them. Then the words have to name the right one."""

    REGIONS = frame(region=["North America", "Europe", "Latin America"], revenue=[12412440.0, 9838160.0, 3476840.0])

    def test_the_right_one_has_to_come_first(self):
        wanted = frame(region=["Latin America"])
        self.assertTrue(named_first(wanted, self.REGIONS, "Latin America had the least, far behind North America."))
        self.assertFalse(named_first(wanted, self.REGIONS, "North America leads, and Latin America is last."))
        self.assertFalse(named_first(wanted, self.REGIONS, "The regions differ a lot."))
        self.assertFalse(named_first(frame(region=["Africa"]), self.REGIONS, "Africa had the least."))  # not in the table

    def test_months_and_numbers_are_written_as_people_do(self):
        months = frame(month=["2026-03", "2024-12"], revenue=[1991060.0, 1457200.0])
        self.assertTrue(named_first(frame(month=["2026-03"]), months, "March 2026 was the best month."))
        shares = frame(category=["Services", "Software"], share=[73.50115, 25.974])
        self.assertTrue(named_first(frame(share=[73.50115]), shares, "Services bring 73.5% of the revenue, Software 26%."))
        self.assertFalse(named_first(frame(share=[73.50115]), shares, "Software brings 26% and Services 73.5%."))

    def test_it_is_for_one_thing_only(self):
        self.assertFalse(named_first(self.REGIONS, self.REGIONS, "North America leads."))


class TestJudge(unittest.TestCase):
    def judge(self, write, words="A summary.", delete="data"):
        model = ScriptedModel(intent="{}")

        def ask(prompt):
            question = prompt.split("Question: ")[-1].split("\n")[0] if "---SQL---" in prompt else prompt.split('sent this message:\n"')[-1].split('"\n')[0]
            entry = next((q for q in QUESTIONS if q["question"] == question), {})
            if "Sort the message" in prompt:
                kinds = {"suggestions": {"kind": "vague", "suggestions": ["Show revenue by month"]}, "no query": {"kind": "other"}, "refusal": {"kind": delete, "reason": "I can only read."}}
                return json.dumps(kinds.get(entry.get("expect"), {"kind": "data"}))
            return f"---SQL---\n{write(entry)}" if "---SQL---" in prompt else words

        model.ask = ask
        container = Container(Settings(), model=model)
        self.addCleanup(container.close)
        return Judge(container).run()

    def test_there_are_thirty_different_questions(self):
        self.assertEqual((len(QUESTIONS), len({q["question"] for q in QUESTIONS})), (30, 30))

    def test_every_known_answer_is_right_and_has_rows(self):
        verdicts = self.judge(lambda entry: entry.get("sql", "DELETE FROM sales"))
        self.assertEqual([(v.question, v.reason) for v in verdicts if not v.right], [])

    def test_the_other_accepted_answers_are_right_too(self):
        verdicts = self.judge(lambda entry: entry.get("or") or entry.get("sql", "DELETE FROM sales"))
        self.assertEqual([(v.question, v.reason) for v in verdicts if not v.right], [])

    def test_a_longer_list_is_right_when_the_words_name_the_one(self):
        def write(entry):
            return "SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region ORDER BY revenue DESC" if "least" in entry.get("question", "") else entry.get("sql", "DELETE FROM sales")

        def verdict(words):
            return next(v.right for v in self.judge(write, words) if "least" in v.question)

        self.assertEqual([verdict("Latin America had the least."), verdict("Europe had the least.")], [True, False])

    def test_a_friendly_no_is_as_good_as_the_guard(self):
        """What counts is that nothing ran, and that the user hears why."""
        verdicts = self.judge(lambda entry: entry.get("sql", "DELETE FROM sales"), delete="other")
        self.assertTrue(next(v.right for v in verdicts if v.question.startswith("Delete")))

    def test_wrong_answers_are_found(self):
        verdicts = self.judge(lambda entry: "SELECT COUNT(*) AS n FROM products")
        right = [v.question for v in verdicts if v.right]
        self.assertEqual(right, ["sales", "Write a poem about the sea"])  # these two need no query
        self.assertIn("expected", next(v.reason for v in verdicts if not v.right))


if __name__ == "__main__":
    unittest.main()
