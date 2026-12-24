"""The list of questions with known answers, and the judge that compares."""

import json
import unittest

import pandas as pd

from backend.container import Container
from backend.evaluation.judge import QUESTIONS, Judge, same_result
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


class TestJudge(unittest.TestCase):
    def judge(self, write):
        model = ScriptedModel(intent="{}")

        def ask(prompt):
            question = prompt.split("Question: ")[-1].split("\n")[0] if "---SQL---" in prompt else prompt.split('sent this message:\n"')[-1].split('"\n')[0]
            entry = next((q for q in QUESTIONS if q["question"] == question), {})
            if "Sort the message" in prompt:
                kinds = {"suggestions": {"kind": "vague", "suggestions": ["Show revenue by month"]}, "no query": {"kind": "other"}}
                return json.dumps(kinds.get(entry.get("expect"), {"kind": "data"}))
            return f"---SQL---\n{write(entry)}" if "---SQL---" in prompt else "A summary."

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

    def test_wrong_answers_are_found(self):
        verdicts = self.judge(lambda entry: "SELECT COUNT(*) AS n FROM products")
        right = [v.question for v in verdicts if v.right]
        self.assertEqual(right, ["sales", "Write a poem about the sea"])  # these two need no query
        self.assertIn("expected", next(v.reason for v in verdicts if not v.right))


if __name__ == "__main__":
    unittest.main()
