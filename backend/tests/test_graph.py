"""The way of a question through the seven stations, with a scripted AI and real databases."""

import time
import unittest
from unittest.mock import patch

from backend import agent_graph as graph
from backend.ai import AiProblem
from backend.data_sources import connect_source, demo_source
from backend.tests.helpers import NEW_SHOP, OFFICE, OLD_SHOP, ScriptedAi, sqlite_address


class GraphTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = demo_source()

    def ask(self, question="Show revenue by region", sources=None, previous=None, **script):
        self.ai, self.events = ScriptedAi(**script), []
        with patch.object(graph.ai, "ask", self.ai):
            return graph.answer(question, sources or [self.demo], previous=previous, notify=self.events.append)


class TestNormalWay(GraphTest):
    def test_a_clear_question(self):
        reply = self.ask(answer="North America leads.")
        self.assertEqual(self.ai.calls, {"intent": 1, "sql": 1, "layout": 1, "answer": 1})
        self.assertEqual(reply["query_results"][0], {"region": "North America", "revenue": 12412440.0})
        self.assertEqual((reply["answer"], reply["database"], reply["sql_ran"], reply["cut"]), ("North America leads.", "Demo Sales Warehouse", True, False))
        self.assertEqual(reply["dashboard"]["charts"][0]["type"], "bar")
        self.assertEqual(reply["columns"][1], {"name": "revenue", "kind": "number", "adds_up": True, "unit": "$", "total": 32632140.0})
        self.assertEqual(reply["business_context"], [{"term": "sales", "definition": "One row per completed sale, January 2024 to June 2026."}])

    def test_steps_are_reported_when_they_begin(self):
        seen = []

        def slow(prompt):
            seen.append((len(self.events), prompt))
            return ScriptedAi()(prompt)

        self.events = []
        with patch.object(graph.ai, "ask", slow):
            graph.answer("Show revenue by region", [self.demo], notify=self.events.append)
        at_the_sql_prompt = next(n for n, p in seen if "---SQL---" in p)
        self.assertIn("writing", self.events[at_the_sql_prompt - 1]["step"].lower())

    def test_a_large_result_is_cut_and_says_so(self):
        reply = self.ask(sql="SELECT * FROM sales -- everything")
        self.assertEqual((len(reply["query_results"]), reply["cut"]), (1000, True))
        self.assertIn("more than 1,000", self.ai.prompts["answer"][0])

    def test_the_ai_knows_todays_date(self):
        import datetime

        self.ask("Show revenue of the last month")
        self.assertIn(datetime.date.today().isoformat(), self.ai.prompts["sql"][0])

    def test_the_summary_sees_more_than_the_first_rows(self):
        self.ask(sql="SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month")
        told = self.ai.prompts["answer"][0]
        self.assertIn("30 rows", told)
        self.assertIn("highest 1,991,060", told)  # March 2026, which is not among the first rows

    def test_buttons_appear_only_when_they_can_work(self):
        reply = self.ask()
        self.assertEqual((reply["has_forecast_potential"], reply["has_explainability_potential"]), (False, False))  # four totals
        reply = self.ask(sql="SELECT date, category, quantity, revenue FROM sales")
        self.assertEqual((reply["has_forecast_potential"], reply["has_explainability_potential"]), (True, True))


class TestUnderstanding(GraphTest):
    def test_only_a_greeting_is_a_greeting(self):
        for words in ("hello!", "Hey", "good morning", "Thanks."):
            self.assertIn("Hello", self.ask(words)["answer"])
            self.assertEqual(self.ai.calls, {})
        for words in ("Hey show me revenue by region", "Thanks now show it by month", "Good morning team, revenue by region please"):
            self.assertIsNotNone(self.ask(words)["generated_sql"], words)

    def test_a_vague_question_gets_complete_suggestions(self):
        reply = self.ask("sales", intent={"intent": "ambiguous", "clarification_questions": ["Show total sales by month", "Show total sales by region"]})
        self.assertEqual(reply["clarification_questions"], ["Show total sales by month", "Show total sales by region"])
        self.assertEqual(self.ai.calls, {"intent": 1})
        self.assertIn("complete questions", self.ai.prompts["intent"][0])

    def test_a_follow_up_is_read_together_with_the_question_before(self):
        self.ask("and now by month", previous="Show revenue by region", intent={"intent": "data_query", "clarified_query": "Show revenue by month"})
        self.assertIn("Show revenue by region", self.ai.prompts["intent"][0])
        self.assertIn("Show revenue by month", self.ai.prompts["sql"][0])

    def test_off_topic(self):
        reply = self.ask("write a poem", intent={"intent": "irrelevant", "rejection_reason": "Only data, please."})
        self.assertEqual((reply["answer"], reply["generated_sql"]), ("Only data, please.", None))

    def test_a_reply_that_is_not_json_is_taken_as_a_data_question(self):
        self.assertTrue(self.ask(intent="Sure, happy to help!")["sql_ran"])

    def test_json_inside_a_sentence_is_found(self):
        reply = self.ask("sales", intent='Here you are:\n```json\n{"intent": "ambiguous", "clarification_questions": ["A?"]}\n```')
        self.assertEqual(reply["clarification_questions"], ["A?"])


class TestWrongQueries(GraphTest):
    def test_an_error_goes_back_to_the_ai(self):
        reply = self.ask(sql=["SELECT DATE_TRUNC('month', date) AS m FROM sales", "SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month"])
        self.assertEqual((self.ai.calls["sql"], len(reply["query_results"])), (2, 30))
        self.assertIn("no such function: DATE_TRUNC", self.ai.prompts["sql"][1])
        self.assertIn("SELECT DATE_TRUNC", self.ai.prompts["sql"][1])

    def test_three_tries_and_a_readable_ending(self):
        reply = self.ask(sql="SELECT profit FROM sales")
        self.assertEqual((self.ai.calls["sql"], reply["sql_ran"]), (3, False))
        self.assertIn("no such column: profit", reply["answer"])
        self.assertNotIn("sqlalche.me", reply["answer"])
        self.assertNotIn("**", reply["answer"])  # the page shows plain text

    def test_an_unknown_table_never_reaches_the_database(self):
        with patch.object(graph, "run_query", side_effect=AssertionError("asked")):
            reply = self.ask(sql="SELECT name FROM customers")
        self.assertEqual(self.ai.calls["sql"], 3)
        self.assertIn("customers", reply["answer"])

    def test_changing_data_is_refused_at_once(self):
        with patch.object(graph, "run_query", side_effect=AssertionError("asked")):
            reply = self.ask("Delete the sales of 2024", sql="DELETE FROM sales")
        self.assertEqual(self.ai.calls, {"intent": 1, "sql": 1})
        self.assertIn("only read", reply["answer"])
        self.assertFalse(reply["sql_ran"])

    def test_a_function_that_is_not_allowed_can_be_replaced(self):
        reply = self.ask(sql=["SELECT load_extension('x')", "SELECT region FROM sales GROUP BY region"])
        self.assertTrue(reply["sql_ran"])

    def test_words_in_data_are_harmless(self):
        self.assertTrue(self.ask(sql="SELECT COUNT(*) AS n FROM sales WHERE category = 'Drop Shipping'")["sql_ran"])

    def test_a_column_called_error_is_a_column(self):
        logs = connect_source("Logs", "SQLite", sqlite_address("CREATE TABLE logs(id INTEGER, error TEXT); INSERT INTO logs VALUES (1,'timeout'),(2,'disk full');"))
        reply = self.ask(sources=[logs], sql="SELECT error, COUNT(*) AS n FROM logs GROUP BY error")
        self.assertEqual((self.ai.calls["sql"], len(reply["query_results"])), (1, 2))

    def test_sql_in_a_code_block_is_unpacked(self):
        self.assertTrue(self.ask(sql="PLAN:\n- x\n---SQL---\n```sql\nSELECT region FROM sales;\n```\nThis lists the regions.")["sql_ran"])


class TestSeveralDatabases(GraphTest):
    def setUp(self):
        self.shops = [connect_source(n, "SQLite", sqlite_address(s)) for n, s in (("Old shop", OLD_SHOP), ("New shop", NEW_SHOP), ("Office", OFFICE))]

    def test_the_ai_names_the_database(self):
        reply = self.ask(sources=self.shops, sql="PLAN:\n- x\nDATABASE: Old shop\n---SQL---\nSELECT SUM(amount) AS amount FROM orders")
        self.assertEqual((reply["database"], reply["query_results"]), ("Old shop", [{"amount": 30.0}]))
        self.assertIn("DATABASE:", self.ai.prompts["sql"][0])

    def test_with_one_database_there_is_nothing_to_name(self):
        self.ask()
        self.assertNotIn("DATABASE:", self.ai.prompts["sql"][0])

    def test_two_databases_in_one_query_are_explained_to_the_ai(self):
        self.ask(sources=self.shops, sql="SELECT s.name, o.amount FROM orders o JOIN staff s ON s.id = o.id")
        self.assertIn("one database only", self.ai.prompts["sql"][1])


class TestExtras(GraphTest):
    def test_a_broken_chart_costs_a_chart(self):
        good = {"id": "a", "type": "bar", "title": "Good", "data_source_col_x": "region", "data_source_col_y": "revenue"}
        for layout, titles in (
            ({"title": "x", "charts": [good, {"type": "hologram", "title": "Bad"}, "nonsense"]}, ["Good"]),
            ({"title": "x", "charts": [{k: v for k, v in good.items() if k != "id"}]}, ["Good"]),  # an id is not needed
            ({"title": "x", "charts": [{**good, "data_source_col_y": "profit"}]}, None),
            ({"title": "x"}, None),
            ([{"id": "1"}], None),
            ("Sure! Here is your dashboard.", None),
            (AiProblem("busy"), None),
        ):
            reply = self.ask(layout=layout)
            self.assertEqual(len(reply["query_results"]), 4, layout)
            self.assertEqual([c["title"] for c in reply["dashboard"]["charts"]] if reply["dashboard"] else None, titles, layout)

    def test_late_charts_are_left_out_and_not_waited_for(self):
        with patch.object(graph, "LAYOUT_SECONDS", 0.3):
            started = time.time()
            reply = self.ask(slow_layout=3)
        self.assertLess(time.time() - started, 2)
        self.assertEqual((len(reply["query_results"]), reply["dashboard"]), (4, None))

    def test_a_calculation_that_fails_costs_only_itself(self):
        for name in ("findings", "forecast", "finished_periods"):
            with patch.object(graph, name, side_effect=ZeroDivisionError("x")):
                reply = self.ask("Forecast revenue", sql="SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month")
            self.assertEqual((len(reply["query_results"]), reply["dashboard"] is None), (30, True), name)
            self.assertTrue(reply["answer"], name)

    def test_the_page_is_told_when_there_is_no_real_answer(self):
        self.assertIsNone(self.ask()["problem"])
        self.assertEqual(self.ask(sql="DELETE FROM sales")["problem"], "security")
        self.assertEqual(self.ask(sql="SELECT profit FROM sales")["problem"], "sql")
        self.assertEqual(self.ask(intent=AiProblem("The AI is busy."))["problem"], "ai")
        self.assertEqual(self.ask(sql=AiProblem("The AI is busy."))["problem"], "ai")

    def test_a_missing_summary_is_replaced(self):
        reply = self.ask(answer=AiProblem("busy"))
        self.assertEqual(len(reply["query_results"]), 4)
        self.assertIn("4 rows", reply["answer"])

    def test_asking_for_a_forecast_makes_one(self):
        reply = self.ask("Forecast next month's revenue", sql="SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month")
        self.assertEqual(reply["forecast"]["horizon"], "next month (June 2026)")  # June has only begun
        self.assertIn("Unfinished", reply["insights"][0]["title"])
        self.assertEqual(len(reply["query_results"]), 30)  # the table still shows everything
        self.assertLess(reply["forecast"]["expected_number"], 3_000_000)
        self.assertIn(reply["forecast"]["expected_value"], self.ai.prompts["answer"][0])  # the summary knows it

    def test_a_forecast_uses_all_rows_and_not_only_the_ones_shown(self):
        reply = self.ask("Forecast revenue", sql="SELECT date, revenue FROM sales ORDER BY date")
        self.assertTrue(reply["cut"])
        self.assertIn("up to 2026-06-01", reply["forecast"]["drivers"][0])


class TestThingsThatAreAway(GraphTest):
    def test_the_ai_is_away(self):
        with patch.object(graph.ai, "ask", side_effect=AiProblem("The AI is busy at the moment.")) as asked:
            reply = graph.answer("Show revenue by region", [self.demo])
        self.assertEqual((reply["answer"], asked.call_count), ("The AI is busy at the moment.", 1))

    def test_the_database_is_away(self):
        import os

        address = sqlite_address(OFFICE)
        office = connect_source("Office", "SQLite", address)
        os.remove(address.removeprefix("sqlite:///"))
        office.engine.dispose()
        reply = self.ask(sources=[office], sql="SELECT name FROM staff")
        self.assertEqual(self.ai.calls["sql"], 1)  # there is nothing to correct
        self.assertIn("Office", reply["answer"])
        self.assertIsNotNone(office.problem)

    def test_nobody_is_listening_any_more(self):
        calls = ScriptedAi()
        with patch.object(graph.ai, "ask", calls):
            with self.assertRaises(graph.Abandoned):
                graph.answer("Show revenue by region", [self.demo], stop=lambda: calls.calls.get("intent", 0) >= 1)
        self.assertEqual(calls.calls, {"intent": 1})


if __name__ == "__main__":
    unittest.main()
