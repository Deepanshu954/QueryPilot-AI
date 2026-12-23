"""The API as a browser uses it: over HTTP, with cookies."""

import json
import os
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import agent_graph as graph, main
from backend.tests.helpers import NEW_SHOP, OFFICE, ScriptedAi, sqlite_address


class ApiTest(unittest.TestCase):
    settings: dict[str, str] = {}

    def setUp(self):
        names = ("DATABASE_URL", "DB_HOST", "DB_USER", "DB_NAME", "APP_PASSWORD", "ALLOWED_ORIGINS", "QUESTIONS_PER_HOUR", "VERCEL")
        environment = {k: v for k, v in os.environ.items() if k not in names} | {"SESSION_SECRET": "for the tests"} | self.settings
        for patcher in (patch.dict(os.environ, environment, clear=True),):
            patcher.start()
            self.addCleanup(patcher.stop)
        main.reset()
        self.ai = ScriptedAi()
        patcher = patch.object(graph.ai, "ask", lambda prompt: self.ai(prompt))
        patcher.start()
        self.addCleanup(patcher.stop)

    def local(self):
        return TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000))

    def far(self, address="203.0.113.7"):
        return TestClient(main.app, base_url="https://pilot.example", client=(address, 5000))

    def names(self, visitor):
        return [s["name"] for s in visitor.get("/api/sources").json()["sources"]]

    def add(self, visitor, name="Office", script=OFFICE):
        return visitor.post("/api/sources", json={"name": name, "source_type": "SQLite", "connection_string": sqlite_address(script)})

    def events(self, visitor, question="Show revenue by region", **more):
        with visitor.stream("POST", "/api/chat/stream", json={"query": question, **more}) as reply:
            self.assertEqual(reply.status_code, 200)
            return [json.loads(line[6:]) for line in reply.iter_lines() if line.startswith("data: ")]


class TestQuestions(ApiTest):
    def test_the_answer_arrives_step_by_step(self):
        events = self.events(self.local())
        self.assertEqual([e["node"] for e in events if e["type"] == "progress"], ["clarify", "schema", "plan_and_sql", "sql_guard", "execute", "post_analysis", "synthesize"])
        self.assertEqual([e["type"] for e in events][-1], "complete")
        self.assertEqual(len(events[-1]["data"]["query_results"]), 4)

    def test_the_same_request_is_not_paid_twice(self):
        visitor = self.local()
        first = self.events(visitor, request_id="one")
        again = self.events(visitor, request_id="one")
        self.assertEqual(first, again)
        self.assertEqual(self.ai.calls["sql"], 1)
        self.events(visitor, request_id="two")
        self.assertEqual(self.ai.calls["sql"], 2)

    def test_a_request_number_belongs_to_one_visitor(self):
        self.events(self.local(), request_id="one")
        self.events(self.local(), request_id="one")
        self.assertEqual(self.ai.calls["sql"], 2)

    def test_when_everybody_leaves_the_work_stops(self):
        self.ai = ScriptedAi(slow_layout=0.4)
        with patch.object(main.jobs, "SECONDS_ALONE", 0.05):
            job = main.jobs.Job(lambda notify, stop: graph.answer("Show revenue by region", main.first_databases()[0], notify=notify, stop=stop))
            job.start()
            job.thread.join(5)
        self.assertNotIn("answer", self.ai.calls)

    def test_a_crash_is_told_without_details(self):
        self.ai = ScriptedAi(intent=RuntimeError("secret detail"))
        event = self.events(self.local())[-1]
        self.assertEqual(event["type"], "error")
        self.assertNotIn("secret", event["message"])

    def test_the_question_before_is_sent_along(self):
        self.events(self.local(), "and by month?", previous="Show revenue by region")
        self.assertIn("Show revenue by region", self.ai.prompts["intent"][0])

    def test_empty_and_endless_questions_are_refused(self):
        for question in ("", "   ", "x" * 2001):
            self.assertEqual(self.local().post("/api/chat", json={"query": question}).status_code, 422)

    def test_the_answer_in_one_piece(self):
        self.assertEqual(self.local().post("/api/chat", json={"query": "Show revenue by region"}).json()["database"], "Demo Sales Warehouse")


class TestDatabases(ApiTest):
    def test_a_visitor_starts_with_the_demo_shop(self):
        reply = self.local().get("/api/sources").json()
        self.assertEqual(reply["sources"], [{"name": "Demo Sales Warehouse", "kind": "SQLite", "tables": ["products", "sales"], "problem": None, "own": False}])
        self.assertIsNone(reply["notice"])

    def test_own_databases_are_seen_by_nobody_else(self):
        asha, ravi = self.local(), self.local()
        self.assertEqual(self.add(asha).status_code, 200)
        self.assertEqual(self.names(asha), ["Demo Sales Warehouse", "Office"])
        self.assertEqual(self.names(ravi), ["Demo Sales Warehouse"])
        self.assertEqual(ravi.get("/api/preview", params={"source": "Office"}).status_code, 404)
        self.assertNotIn("Office", ravi.get("/api/sources").text)

    def test_databases_survive_a_restart(self):
        visitor = self.local()
        self.add(visitor)
        main.reset()
        self.assertEqual(self.names(visitor), ["Demo Sales Warehouse", "Office"])

    def test_the_address_never_leaves_the_server_in_the_open(self):
        visitor = self.local()
        reply = self.add(visitor)
        path = "/tmp"
        for text in (reply.text, visitor.get("/api/sources").text, str(dict(visitor.cookies))):
            self.assertNotIn("sqlite:///" + path, text)
        self.assertIn("httponly", reply.headers["set-cookie"].lower())
        self.assertIn("samesite=lax", reply.headers["set-cookie"].lower())

    def test_removing(self):
        visitor = self.local()
        self.add(visitor)
        self.assertEqual(visitor.delete("/api/sources/Demo Sales Warehouse").status_code, 200)
        self.assertEqual(self.names(visitor), ["Office"])
        self.assertEqual(visitor.delete("/api/sources/Office").status_code, 200)
        self.assertEqual(self.names(visitor), ["Demo Sales Warehouse"])  # never empty-handed
        self.assertEqual(visitor.delete("/api/sources/Office").status_code, 404)

    def test_two_databases_cannot_share_a_name(self):
        visitor = self.local()
        self.add(visitor)
        reply = self.add(visitor, name="office", script=NEW_SHOP)
        self.assertEqual(reply.status_code, 400)
        self.assertIn("already", reply.json()["detail"])

    def test_problems_when_connecting_are_explained(self):
        reply = self.local().post("/api/sources", json={"name": "x", "source_type": "PostgreSQL", "connection_string": "postgresql://me:Secret99@127.0.0.1:9/x"})
        self.assertEqual(reply.status_code, 400)
        self.assertIn("does not answer", reply.json()["detail"])
        self.assertNotIn("Secret99", reply.text)

    def test_a_database_that_went_away_does_not_block_the_others(self):
        visitor, address = self.local(), sqlite_address(OFFICE)
        visitor.post("/api/sources", json={"name": "Office", "source_type": "SQLite", "connection_string": address})
        os.remove(address.removeprefix("sqlite:///"))
        main.reset()
        sources = visitor.get("/api/sources").json()["sources"]
        self.assertIn("There is no SQLite file", sources[1]["problem"])
        self.assertTrue(self.events(visitor)[-1]["data"]["sql_ran"])

    def test_a_table_can_be_looked_at(self):
        visitor = self.local()
        first = visitor.get("/api/preview", params={"source": "Demo Sales Warehouse", "table": "sales"}).json()
        self.assertEqual((first["table"], first["tables"], len(first["rows"]), first["cut"]), ("sales", ["products", "sales"], 100, True))
        self.assertEqual(first["columns"][:3], ["id", "date", "product_id"])
        self.assertEqual(visitor.get("/api/preview", params={"source": "Demo Sales Warehouse"}).json()["table"], "products")
        self.assertEqual(visitor.get("/api/preview", params={"source": "Demo Sales Warehouse", "table": "x; DROP TABLE sales"}).status_code, 404)


class TestManyVisitors(ApiTest):
    def test_visitors_at_the_same_time_never_get_mixed_up(self):
        from concurrent.futures import ThreadPoolExecutor

        self.ai = ScriptedAi(sql="PLAN:\n- x\nDATABASE: Office\n---SQL---\nSELECT name FROM staff", layout={})

        def visit(number):
            visitor = self.local()
            self.assertEqual(self.add(visitor, script=f"CREATE TABLE staff(name TEXT); INSERT INTO staff VALUES ('person {number}');").status_code, 200)
            return [self.events(visitor, "Who works here?")[-1]["data"]["query_results"] for _ in range(3)]

        with ThreadPoolExecutor(10) as pool:
            self.assertEqual(list(pool.map(visit, range(10))), [[[{"name": f"person {n}"}]] * 3 for n in range(10)])


class TestSettings(ApiTest):
    settings = {"DATABASE_URL": "postgresql://nobody:Secret99@127.0.0.1:9/none"}

    def test_a_broken_setting_is_shown_to_the_owner(self):
        reply = self.local().get("/api/sources")
        self.assertEqual(self.names(self.local()), ["Demo Sales Warehouse"])
        self.assertIn("does not answer", reply.json()["notice"])
        self.assertNotIn("Secret99", reply.text)


class TestGuests(ApiTest):
    def setUp(self):
        self.settings = {"DATABASE_URL": sqlite_address(OFFICE), "QUESTIONS_PER_HOUR": "3"}
        super().setUp()

    def test_without_a_password_strangers_only_get_the_demo_shop(self):
        self.assertEqual(self.names(self.local()), ["Primary SQLite"])
        guest = self.far()
        self.assertEqual(self.names(guest), ["Demo Sales Warehouse"])
        self.assertEqual(guest.get("/api/session").json(), {"access": "guest", "can_connect": False, "password_needed": False})
        reply = self.add(guest)
        self.assertEqual(reply.status_code, 403)
        self.assertIn("APP_PASSWORD", reply.json()["detail"])
        self.assertTrue(self.events(guest)[-1]["data"]["sql_ran"])

    def test_where_there_is_no_password_nobody_can_log_in(self):
        reply = self.far().post("/api/login", json={"password": ""})
        self.assertEqual(reply.status_code, 400)

    def test_strangers_have_a_limit(self):
        guest = self.far()
        for _ in range(3):
            self.events(guest)
        reply = guest.post("/api/chat/stream", json={"query": "Show revenue by region"})
        self.assertEqual(reply.status_code, 429)
        self.assertIn("3 questions", reply.json()["detail"])
        self.assertTrue(self.events(self.far("203.0.113.8")))
        for _ in range(4):
            self.events(self.local())

    def test_looking_at_an_answer_again_is_not_a_question(self):
        guest = self.far()
        for _ in range(6):
            self.events(guest, request_id="same")

    def test_a_header_does_not_make_a_new_visitor(self):
        codes = [self.far().post("/api/chat", json={"query": "hi"}, headers={"x-forwarded-for": f"1.1.1.{i}", "x-real-ip": f"1.1.1.{i}"}).status_code for i in range(5)]
        self.assertEqual(codes[-1], 429)


class TestPassword(ApiTest):
    settings = {"APP_PASSWORD": "open sesame"}

    def test_nothing_is_shown_before_the_login(self):
        for visitor in (self.far(), self.local()):
            self.assertEqual(visitor.get("/api/session").json(), {"access": "locked", "can_connect": False, "password_needed": True})
            self.assertEqual(visitor.get("/api/sources").status_code, 401)
            self.assertEqual(visitor.post("/api/chat", json={"query": "hi"}).status_code, 401)
            self.assertEqual(visitor.post("/api/chat/stream", json={"query": "hi"}).status_code, 401)
            self.assertEqual(visitor.get("/api/preview", params={"source": "x"}).status_code, 401)
            self.assertEqual(visitor.post("/api/forecast", json={"sql_query": "SELECT 1", "query": "x"}).status_code, 401)
        self.assertEqual(self.far().get("/api/health").status_code, 200)

    def test_with_the_password_everything_opens(self):
        visitor = self.far()
        self.assertEqual(visitor.post("/api/login", json={"password": "wrong"}).status_code, 401)
        reply = visitor.post("/api/login", json={"password": "open sesame"})
        self.assertEqual(reply.json(), {"access": "full", "can_connect": True, "password_needed": True})
        self.assertIn("secure", reply.headers["set-cookie"].lower())
        self.assertEqual(self.add(visitor).status_code, 200)
        self.assertEqual(self.names(visitor), ["Demo Sales Warehouse", "Office"])
        visitor.post("/api/logout")
        self.assertEqual(visitor.get("/api/sources").status_code, 401)

    def test_guessing_is_slowed_down(self):
        visitor = self.far()
        codes = [visitor.post("/api/login", json={"password": str(i)}).status_code for i in range(12)]
        self.assertEqual((codes[0], codes[-1]), (401, 429))
        self.assertEqual(visitor.post("/api/login", json={"password": "open sesame"}).status_code, 429)

    def test_a_late_answer_does_not_bring_back_an_old_cookie(self):
        visitor = self.far()
        visitor.post("/api/login", json={"password": "open sesame"})
        for reply in (visitor.get("/api/sources"), visitor.post("/api/chat", json={"query": "hi"}), visitor.post("/api/chat/stream", json={"query": "hi"})):
            self.assertNotIn("set-cookie", reply.headers)

    def test_a_new_password_ends_old_logins(self):
        visitor = self.far()
        visitor.post("/api/login", json={"password": "open sesame"})
        os.environ["APP_PASSWORD"] = "another"
        self.assertEqual(visitor.get("/api/sources").status_code, 401)


class TestOfficeWithPassword(ApiTest):
    settings = {"APP_PASSWORD": "open sesame", "QUESTIONS_PER_HOUR": "2"}

    def test_colleagues_behind_one_address_have_a_limit_each(self):
        def colleague():
            visitor = self.far()
            visitor.post("/api/login", json={"password": "open sesame"})
            return [visitor.post("/api/chat", json={"query": "hi"}).status_code for _ in range(3)]

        self.assertEqual([colleague(), colleague()], [[200, 200, 429]] * 2)


class TestOtherWebsites(ApiTest):
    settings = {"ALLOWED_ORIGINS": "https://pages.example, *"}

    def test_a_foreign_page_cannot_act_for_the_visitor(self):
        reply = self.local().post("/api/chat", json={"query": "hi"}, headers={"origin": "https://evil.example"})
        self.assertEqual(reply.status_code, 403)
        self.assertNotIn("access-control-allow-origin", reply.headers)

    def test_a_page_from_the_settings_may(self):
        reply = self.far().get("/api/sources", headers={"origin": "https://pages.example"})
        self.assertEqual(reply.headers["access-control-allow-origin"], "https://pages.example")
        reply = self.far().post("/api/chat", json={"query": "hi"}, headers={"origin": "https://pages.example"})
        self.assertEqual(reply.status_code, 200)
        self.assertIn("samesite=none", reply.headers["set-cookie"].lower())


class TestCalculations(ApiTest):
    MONTHS = "SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month"

    def test_forecast(self):
        reply = self.local().post("/api/forecast", json={"sql_query": self.MONTHS, "query": "forecast", "database": "Demo Sales Warehouse"}).json()
        self.assertEqual(reply["horizon"], "next month (June 2026)")
        self.assertLess(reply["expected_number"], 3_000_000)

    def test_drivers_use_all_rows(self):
        reply = self.local().post("/api/explain", json={"sql_query": "SELECT * FROM sales", "query": "why"}).json()
        self.assertIn("1,244 rows", reply["impact"])

    def test_what_is_not_possible_is_explained(self):
        reply = self.local().post("/api/explain", json={"sql_query": "SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region", "query": "why"})
        self.assertEqual(reply.status_code, 400)
        self.assertIn("30 rows", reply.json()["detail"])

    def test_the_guard_stands_here_too(self):
        for path in ("/api/forecast", "/api/explain"):
            self.assertEqual(self.local().post(path, json={"sql_query": "DELETE FROM sales", "query": "x"}).status_code, 403)
            self.assertEqual(self.local().post(path, json={"sql_query": "SELECT load_extension('x')", "query": "x"}).status_code, 400)
            self.assertEqual(self.local().post(path, json={"sql_query": "SELECT * FROM secrets", "query": "x"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
