"""The way of a question through all stations, with a scripted AI and real databases."""

import datetime
import os
import re
import time
import unittest
from unittest.mock import patch

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.database import SqlAlchemyDatabase
from backend.adapters.databases.demo import DemoShop
from backend.adapters.search.words import WordSearch
from backend.core.analysis.analyst import Analyst
from backend.core.analysis.findings import Findings
from backend.core.briefing import Briefing
from backend.core.data import SavedDatabase
from backend.core.ideas import QuestionIdeas
from backend.core.problems import Abandoned, AiProblem
from backend.core.sql.router import QueryRouter
from backend.services.pipeline.pipeline import QuestionPipeline
from backend.services.pipeline.state import Previous
from backend.services.pipeline.stations import Summarise
from backend.tests.helpers import MONTHS, NEW_SHOP, OFFICE, OLD_SHOP, REGIONS, ScriptedModel, connect, sqlite_address


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = DemoShop(Connector()).open()

    @classmethod
    def tearDownClass(cls):
        cls.demo.close()

    def ask(self, question="Show revenue by region", sources=None, previous=None, stop=lambda: False, **script):
        """Asks, and returns everything the page got, put together."""
        self.model, self.events = ScriptedModel(**script), []
        pipeline = QuestionPipeline(self.model, Briefing(WordSearch()), QueryRouter(), Analyst(), QuestionIdeas())
        pipeline.run(question, sources or [self.demo], notify=lambda event: self.events.append({**event, "after": time.monotonic()}), stop=stop, previous=previous)
        return {key: value for event in self.events if event["type"] == "part" for key, value in event["data"].items()}

    @property
    def stations(self):
        return [e["station"] for e in self.events if e["type"] == "step"]


class TestNormalWay(PipelineTest):
    def test_a_clear_question(self):
        reply = self.ask(answer="North America leads.", sql=f"MEANS: The revenue of all sales per region.\nPLAN:\n- add up\nCHART: bars\n---SQL---\n{REGIONS}")
        self.assertEqual(self.model.calls, {"understand": 1, "write": 1, "answer": 1})
        self.assertEqual((reply["answer"], reply["database"], reply["problem"]), ("North America leads.", "Demo shop", None))
        self.assertEqual((reply["meaning"], reply["plan"], reply["chart"], reply["sql"]), ("The revenue of all sales per region.", "- add up", "bars", REGIONS))
        self.assertEqual(reply["result"]["rows"][0], ["North America", 12412440.0])
        self.assertFalse(reply["result"]["more"])
        self.assertEqual(reply["result"]["columns"][1], {"name": "revenue", "kind": "number", "adds_up": True, "unit": "$", "total": 32632140.0})
        self.assertEqual(reply["can"], {"forecast": False, "drivers": True})
        self.assertEqual([idea["text"] for idea in reply["next"]], ["Show revenue by month", "Show revenue by category", "Show revenue by month for each region"])

    def test_every_station_reports_when_it_begins(self):
        self.ask()
        self.assertEqual((self.stations[0], set(self.stations[1:3]), self.stations[3:]), ("find_tables", {"understand", "write_sql"}, ["check_sql", "run_query", "analyse", "summarise"]))
        self.assertEqual([e["text"] for e in self.events if e.get("station") == "run_query"], ["Asking Demo shop"])

    def test_what_does_not_depend_on_each_other_happens_at_the_same_time(self):
        started = time.monotonic()
        self.ask(pause=0.4)
        times = {e["station"]: e["after"] - started for e in self.events if e["type"] == "step"}
        table = next(e["after"] - started for e in self.events if e["type"] == "part" and "result" in e["data"])
        self.assertLess(times["check_sql"], 0.7)  # one reply, not two
        self.assertLess(table, 0.8)  # the table does not wait for the summary
        self.assertLess(self.events[-1]["after"] - started, 1.3)  # two replies for three questions

    def test_a_large_result_is_cut_and_says_so(self):
        reply = self.ask(sql="SELECT * FROM sales -- everything")
        self.assertEqual((len(reply["result"]["rows"]), reply["result"]["more"]), (1000, True))
        self.assertIn("more than 1,000", self.model.prompts["answer"][0])

    def test_long_texts_are_not_sent_to_the_ai(self):
        reply = self.ask(sql="SELECT id, hex(zeroblob(5000)) AS log FROM sales LIMIT 30")
        self.assertEqual(len(reply["result"]["rows"][0][1]), 10_000)  # the user still gets all of it
        self.assertLess(len(self.model.prompts["answer"][0]), 20_000)

    def test_the_ai_knows_todays_date(self):
        self.ask("Show revenue of the last month")
        self.assertIn(datetime.date.today().isoformat(), self.model.prompts["write"][0])

    def test_the_summary_sees_more_than_the_first_rows(self):
        self.ask(sql=MONTHS)
        told = self.model.prompts["answer"][0]
        self.assertIn("30 rows", told)
        self.assertIn("highest $1,991,060", told)  # March 2026, which is not among the first rows

    def test_one_number_needs_one_sentence(self):
        """With two, the second one said that the first one was a number."""
        self.ask(sql="SELECT name, price FROM products ORDER BY price LIMIT 1")
        told = self.model.prompts["answer"][0]
        self.assertIn("in one short sentence", told)
        self.assertIn("- price: $120\n", told)  # and not three times: lowest, highest and average
        self.assertIn('"price": 120}', told)  # people do not write 120.0
        self.ask(sql=REGIONS)
        self.assertIn("2 or 3 short sentences", self.model.prompts["answer"][0])

    def test_the_ai_knows_what_is_money(self):
        self.ask(sql=REGIONS)
        self.assertIn("such as $12.4 million", self.model.prompts["answer"][0])
        self.ask(sql="SELECT category, SUM(quantity) AS items FROM sales GROUP BY category")
        self.assertNotIn("$", self.model.prompts["answer"][0])

    def test_the_ai_is_told_when_rows_are_single_records(self):
        """The SQL shows it. An AI that had to guess took 118 monthly totals for a list of records."""
        for sql, are_records in {
            REGIONS: False,
            "SELECT id, date, revenue FROM sales ORDER BY revenue DESC LIMIT 5": True,
            "SELECT name, price FROM products ORDER BY price LIMIT 1": False,  # one record is an answer
        }.items():
            with self.subTest(sql):
                self.ask(sql=sql)
                self.assertEqual("single records" in self.model.prompts["answer"][0], are_records)

    def test_no_rows(self):
        reply = self.ask(sql="SELECT region, revenue FROM sales WHERE region = 'Mars'")
        self.assertEqual((reply["result"]["rows"], reply["answer"]), ([], "The query worked, but no rows match this question."))
        self.assertNotIn("answer", self.model.calls)


class TestUnderstanding(PipelineTest):
    def test_only_a_greeting_is_a_greeting(self):
        for words in ("hello!", "Hey", "good morning", "Thanks."):
            self.assertIn("Hello", self.ask(words)["answer"])
            self.assertEqual(self.model.calls, {})
        for words in ("Hey show me revenue by region", "Thanks now show it by month", "Good morning team, revenue by region please"):
            self.assertIn("result", self.ask(words), words)

    def test_a_vague_question_gets_complete_suggestions(self):
        reply = self.ask("sales", intent={"kind": "vague", "suggestions": ["Show total sales by month", "Show total sales by region"]})
        self.assertEqual(reply["suggestions"], ["Show total sales by month", "Show total sales by region"])
        self.assertNotIn("result", reply)  # what was written in the meantime is not used
        self.assertNotIn("answer", self.model.calls)
        self.assertNotIn("check_sql", self.stations)

    def test_a_follow_up_is_read_together_with_the_question_and_the_query_before(self):
        reply = self.ask("and now by month", previous=Previous("Show revenue by region", REGIONS), sql=MONTHS, intent={"kind": "data", "question": "Show revenue by month"})
        self.assertIn("Show revenue by region", self.model.prompts["understand"][0])
        self.assertIn(REGIONS, self.model.prompts["write"][0])
        self.assertIn("Show revenue by month", self.model.prompts["answer"][0])
        self.assertEqual(reply["question"], "Show revenue by month")

    def test_without_a_question_before_the_users_own_words_are_kept(self):
        self.assertEqual(self.ask("revenue by region pls", intent={"kind": "data", "question": "Something else"})["question"], "revenue by region pls")

    def test_off_topic(self):
        reply = self.ask("write a poem", intent={"kind": "other", "reason": "Only data, please."})
        self.assertEqual((reply["answer"], "result" in reply), ("Only data, please.", False))

    def test_a_reply_that_is_not_json_is_taken_as_a_data_question(self):
        self.assertIn("result", self.ask(intent="Sure, happy to help!"))

    def test_json_inside_a_sentence_is_found(self):
        reply = self.ask("sales", intent='Here you are:\n```json\n{"kind": "vague", "suggestions": ["A?"]}\n```')
        self.assertEqual(reply["suggestions"], ["A?"])

    def test_when_only_the_understanding_fails_the_question_goes_on(self):
        self.assertIn("result", self.ask(intent=AiProblem("x", "busy")))


class TestWrongQueries(PipelineTest):
    def test_an_error_goes_back_to_the_ai(self):
        reply = self.ask(sql=["SELECT DATE_TRUNC('month', date) AS m FROM sales", MONTHS])
        self.assertEqual((self.model.calls, len(reply["result"]["rows"])), ({"understand": 1, "write": 2, "answer": 1}, 30))
        second = self.model.prompts["write"][1]
        self.assertIn("no such function: DATE_TRUNC", second)
        self.assertIn("SELECT DATE_TRUNC", second)
        self.assertIn("Writing the SQL again, try 2 of 3", [e.get("text") for e in self.events])
        self.assertIsNone(reply["problem"])

    def test_three_tries_and_a_readable_ending(self):
        reply = self.ask(sql="SELECT profit FROM sales")
        self.assertEqual((self.model.calls["write"], reply["problem"], "result" in reply), (3, "sql", False))
        self.assertEqual(reply["answer"], "I could not write a working query for this question after 3 tries. The last problem was: no such column: profit")

    def test_an_unknown_table_never_reaches_the_database(self):
        with patch.object(SqlAlchemyDatabase, "run", side_effect=AssertionError("asked")):
            reply = self.ask(sql="SELECT name FROM customers")
        self.assertEqual(self.model.calls["write"], 3)
        self.assertIn("customers", reply["answer"])

    def test_changing_data_is_refused_at_once(self):
        with patch.object(SqlAlchemyDatabase, "run", side_effect=AssertionError("asked")):
            reply = self.ask("Delete the sales of 2024", sql="DELETE FROM sales")
        self.assertEqual(self.model.calls, {"understand": 1, "write": 1})
        self.assertEqual((reply["problem"], reply["answer"]), ("security", "I can only read data, so I did not run this. Only reading is allowed. This statement is DELETE."))
        self.assertEqual(reply["sql"], "DELETE FROM sales")

    def test_a_function_that_is_not_allowed_can_be_replaced(self):
        self.assertIn("result", self.ask(sql=["SELECT load_extension('x')", REGIONS]))

    def test_words_in_data_are_harmless(self):
        self.assertIn("result", self.ask(sql="SELECT COUNT(*) AS n FROM sales WHERE category = 'Drop Shipping'"))

    def test_a_column_called_error_is_a_column(self):
        logs = connect("Logs", "CREATE TABLE logs(id INTEGER, error TEXT); INSERT INTO logs VALUES (1,'timeout'),(2,'disk full');")
        reply = self.ask(sources=[logs], sql="SELECT error, COUNT(*) AS n FROM logs GROUP BY error")
        self.assertEqual((self.model.calls["write"], len(reply["result"]["rows"])), (1, 2))


class TestTheWritersReply(PipelineTest):
    def test_sql_in_a_code_block_is_unpacked(self):
        reply = self.ask(sql="PLAN:\n- x\n---SQL---\n```sql\nSELECT region FROM sales;\n```\nThis lists the regions.")
        self.assertEqual(reply["sql"], "SELECT region FROM sales")

    def test_a_bare_query_is_enough(self):
        self.model = None
        with patch.object(ScriptedModel, "ask", side_effect=lambda prompt: "SELECT region FROM sales" if "---SQL---" in prompt else "{}"):
            reply = self.ask()
        self.assertEqual((reply["sql"], reply["meaning"], reply["chart"]), ("SELECT region FROM sales", None, None))

    def test_a_chart_nobody_knows_is_left_to_the_page(self):
        self.assertIsNone(self.ask(sql=f"CHART: hologram\n---SQL---\n{REGIONS}")["chart"])
        self.assertEqual(self.ask(sql=f"**CHART:** Shares\n---SQL---\n{REGIONS}")["chart"], "shares")


class TestSeveralDatabases(PipelineTest):
    def setUp(self):
        self.shops = [connect(n, s) for n, s in (("Old shop", OLD_SHOP), ("New shop", NEW_SHOP), ("Office", OFFICE))]

    def test_the_ai_names_the_database(self):
        reply = self.ask(sources=self.shops, sql="PLAN:\n- x\nDATABASE: Old shop\n---SQL---\nSELECT SUM(amount) AS amount FROM orders")
        self.assertEqual((reply["database"], reply["result"]["rows"]), ("Old shop", [[30.0]]))
        self.assertIn("DATABASE:", self.model.prompts["write"][0])

    def test_with_one_database_there_is_nothing_to_name(self):
        self.ask()
        self.assertNotIn("DATABASE:", self.model.prompts["write"][0])

    def test_two_databases_in_one_query_are_explained_to_the_ai(self):
        self.ask(sources=self.shops, sql="SELECT s.name, o.amount FROM orders o JOIN staff s ON s.id = o.id")
        self.assertIn("one database only", self.model.prompts["write"][1])


class TestManyAtOnce(PipelineTest):
    def test_visitors_never_get_parts_of_each_others_answers(self):
        """All visitors share the same stations, so a station must not remember anything."""
        from concurrent.futures import ThreadPoolExecutor

        def reply(prompt):
            number = re.search(r"question (\d+)", prompt).group(1)
            if "Sort the message" in prompt:
                return "{}"
            return f"---SQL---\nSELECT {number} AS number, date, revenue FROM sales LIMIT {number}" if "---SQL---" in prompt else f"answer {number}"

        class Model(ScriptedModel):
            def ask(self, prompt):
                time.sleep(0.01)
                return reply(prompt)

        pipeline = QuestionPipeline(Model(), Briefing(WordSearch()), QueryRouter(), Analyst(), QuestionIdeas())

        def visit(number):
            events = []
            pipeline.run(f"question {number}", [self.demo], notify=events.append)
            got = {key: value for event in events if event["type"] == "part" for key, value in event["data"].items()}
            return got["answer"], len(got["result"]["rows"]), got["can"]["forecast"]

        with ThreadPoolExecutor(12) as pool:
            self.assertEqual(list(pool.map(visit, range(1, 25))), [(f"answer {n}", n, n >= 7) for n in range(1, 25)])


class TestExtras(PipelineTest):
    def test_a_calculation_that_fails_costs_only_itself(self):
        with patch.object(Findings, "look", side_effect=ZeroDivisionError("x")), patch.object(QuestionIdeas, "after", side_effect=ZeroDivisionError("x")):
            reply = self.ask(sql=MONTHS)
        self.assertEqual((len(reply["result"]["rows"]), reply["answer"]), (30, "A summary."))

    def test_nobody_waits_long_for_the_words(self):
        class Silent(ScriptedModel):
            def ask(self, prompt):
                if "Answer the user's question" in prompt:
                    time.sleep(3)
                return super().ask(prompt)

        events, started = [], time.monotonic()
        pipeline = QuestionPipeline(Silent(), Briefing(WordSearch()), QueryRouter(), Analyst(), QuestionIdeas())
        with patch.object(Summarise, "PATIENCE", 0.3):
            pipeline.run("Show revenue by region", [self.demo], notify=events.append)
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(events[-1]["data"], {"answer": "Here is the result: 4 rows.", "problem": None})

    def test_a_missing_summary_is_replaced(self):
        reply = self.ask(answer=AiProblem("busy", "busy"))
        self.assertEqual((len(reply["result"]["rows"]), reply["answer"], reply["problem"]), (4, "Here is the result: 4 rows.", None))

    def test_asking_for_a_forecast_makes_one(self):
        reply = self.ask("Forecast next month's revenue", sql=MONTHS)
        self.assertEqual(reply["forecast"]["horizon"], "next month (June 2026)")
        self.assertEqual(reply["findings"][0]["kind"], "unfinished")
        self.assertEqual(len(reply["result"]["rows"]), 30)  # the table still shows everything
        self.assertIn("next month (June 2026)", self.model.prompts["answer"][0])  # the summary knows it


class TestThingsThatAreAway(PipelineTest):
    def test_the_ai_is_away(self):
        busy = AiProblem("The AI is busy at the moment.", "busy")
        reply = self.ask(intent=busy, sql=busy)
        self.assertEqual((reply["answer"], reply["problem"], self.model.calls), ("The AI is busy at the moment.", "ai", {"understand": 1, "write": 1}))

    def test_the_database_is_away(self):
        address = sqlite_address(OFFICE)
        office = Connector().connect("Office", "SQLite", address)
        os.remove(address.removeprefix("sqlite:///"))
        office.close()
        reply = self.ask(sources=[office], sql="SELECT name FROM staff")
        self.assertEqual((self.model.calls["write"], reply["problem"]), (1, "connection"))  # there is nothing to correct
        self.assertIn("“Office” does not answer", reply["answer"])
        self.assertIsNotNone(office.problem)

    def test_nobody_is_listening_any_more(self):
        with self.assertRaises(Abandoned):
            self.ask(stop=lambda: self.model.calls.get("write", 0) >= 1)
        self.assertNotIn("answer", self.model.calls)
        self.assertNotIn("run_query", self.stations)


class TestSavedDatabase(unittest.TestCase):
    def test_it_can_be_compared(self):
        self.assertEqual(SavedDatabase("a", "b", "c"), SavedDatabase("a", "b", "c"))


if __name__ == "__main__":
    unittest.main()
