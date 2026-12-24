"""The API as a browser uses it: over HTTP, with cookies."""

import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from backend.container import Container
from backend.settings import Settings
from backend.tests.helpers import MONTHS, NEW_SHOP, OFFICE, REGIONS, ScriptedModel, sqlite_address
from backend.web.app import create_app


class ApiTest(unittest.TestCase):
    settings: dict = {}

    def setUp(self):
        self.model = ScriptedModel()
        self.start()

    def start(self, **more):
        """Starts the server, or starts it again: nothing in memory survives."""
        settings = Settings(**{"session_secret": "for the tests", **self.settings, **more})
        self.container = Container(settings, model=self.model)
        self.addCleanup(self.container.close)
        self.app = create_app(self.container)

    def local(self, cookies=None):
        return TestClient(self.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000), cookies=cookies)

    def far(self, address="203.0.113.7", cookies=None):
        return TestClient(self.app, base_url="https://pilot.example", client=(address, 5000), cookies=cookies)

    def names(self, visitor):
        return [d["name"] for d in visitor.get("/api/databases").json()["databases"]]

    def add(self, visitor, name="Office", script=OFFICE):
        return visitor.post("/api/databases", json={"name": name, "kind": "SQLite", "address": sqlite_address(script)})

    def events(self, visitor, question="Show revenue by region", **more):
        with visitor.stream("POST", "/api/questions", json={"question": question, **more}) as reply:
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.headers["content-type"], "text/event-stream; charset=utf-8")
            return [json.loads(line[6:]) for line in reply.iter_lines() if line.startswith("data: ")]

    def ask(self, visitor, question="Show revenue by region", **more):
        events = self.events(visitor, question, **more)
        self.assertEqual(events[-1]["type"], "done")
        return {key: value for e in events if e["type"] == "part" for key, value in e["data"].items()}


class TestQuestions(ApiTest):
    def test_the_answer_arrives_piece_by_piece(self):
        events = self.events(self.local())
        parts = [set(e["data"]) for e in events if e["type"] == "part"]
        with_table = next(i for i, p in enumerate(parts) if "result" in p)
        with_words = next(i for i, p in enumerate(parts) if "answer" in p)
        self.assertLess(with_table, with_words)
        self.assertEqual(len([e for e in events if e["type"] == "step"]), 7)
        self.assertEqual(events[-1]["type"], "done")
        self.assertTrue(all("at" in e for e in events))

    def test_the_same_request_is_not_paid_twice(self):
        visitor = self.local()
        first = self.events(visitor, request_id="one")
        self.assertEqual(first, self.events(visitor, request_id="one"))
        self.assertEqual(self.model.calls["write"], 1)
        self.events(visitor, request_id="two")
        self.assertEqual(self.model.calls["write"], 2)

    def test_a_request_number_belongs_to_one_visitor(self):
        self.events(self.local(), request_id="one")
        self.events(self.local(), request_id="one")
        self.assertEqual(self.model.calls["write"], 2)

    def test_the_question_before_is_sent_along(self):
        self.ask(self.local(), "and by month?", previous={"question": "Show revenue by region", "sql": REGIONS})
        self.assertIn("Show revenue by region", self.model.prompts["understand"][0])
        self.assertIn(REGIONS, self.model.prompts["write"][0])

    def test_empty_and_endless_questions_are_refused(self):
        for question in ("", "   ", "x" * 2001):
            self.assertEqual(self.local().post("/api/questions", json={"question": question}).status_code, 422)


class TestDatabases(ApiTest):
    def test_the_start_page_gets_everything_it_needs(self):
        reply = self.local().get("/api/databases").json()
        shop = reply["databases"][0]
        self.assertEqual((shop["name"], shop["kind"], shop["own"], shop["problem"]), ("Demo shop", "SQLite", False, None))
        self.assertEqual([t["name"] for t in shop["tables"]], ["products", "sales"])
        self.assertEqual(shop["tables"][0]["columns"][2], {"name": "price", "type": "REAL", "about": "price of one item, in dollars"})
        self.assertEqual(reply["ideas"][0], {"text": "Show revenue by region", "shows": "bars"})
        self.assertIn("PostgreSQL", [k["kind"] for k in reply["kinds"]])
        self.assertIsNone(reply["notice"])

    def test_own_databases_are_seen_by_nobody_else(self):
        asha, ravi = self.local(), self.local()
        self.assertEqual(self.add(asha).json(), {"name": "Office", "kind": "SQLite", "tables": ["staff"], "columns": 2})
        self.assertEqual(self.names(asha), ["Demo shop", "Office"])
        self.assertEqual(self.names(ravi), ["Demo shop"])
        self.assertEqual(ravi.get("/api/databases/Office/tables/staff").status_code, 404)
        self.assertNotIn("Office", ravi.get("/api/databases").text)

    def test_databases_survive_a_restart(self):
        visitor = self.local()
        self.add(visitor)
        self.start()
        self.assertEqual(self.names(self.local(visitor.cookies)), ["Demo shop", "Office"])

    def test_the_address_never_leaves_the_server_in_the_open(self):
        visitor = self.local()
        reply = self.add(visitor)
        for text in (reply.text, visitor.get("/api/databases").text, str(dict(visitor.cookies))):
            self.assertNotIn("sqlite:////", text)
        self.assertIn("httponly", reply.headers["set-cookie"].lower())
        self.assertIn("samesite=lax", reply.headers["set-cookie"].lower())

    def test_a_form_with_single_fields(self):
        path = sqlite_address(OFFICE).removeprefix("sqlite:///")
        visitor = self.local()
        self.assertEqual(visitor.post("/api/databases", json={"name": "Office", "kind": "SQLite", "fields": {"file": path}}).status_code, 200)
        reply = visitor.post("/api/databases", json={"name": "Shop", "kind": "MySQL", "fields": {"user": "root"}})
        self.assertEqual((reply.status_code, reply.json()["detail"]), (400, "Please fill in: host and database."))

    def test_removing(self):
        visitor = self.local()
        self.add(visitor)
        self.assertEqual(visitor.delete("/api/databases/Demo shop").status_code, 200)
        self.assertEqual(self.names(visitor), ["Office"])
        self.assertEqual(visitor.delete("/api/databases/Office").status_code, 200)
        self.assertEqual(self.names(visitor), ["Demo shop"])  # never empty-handed
        self.assertEqual(visitor.delete("/api/databases/Office").status_code, 404)

    def test_two_databases_cannot_share_a_name(self):
        visitor = self.local()
        self.add(visitor)
        reply = self.add(visitor, name="office", script=NEW_SHOP)
        self.assertEqual(reply.status_code, 400)
        self.assertIn("already", reply.json()["detail"])

    def test_problems_when_connecting_are_explained(self):
        reply = self.local().post("/api/databases", json={"name": "x", "kind": "PostgreSQL", "address": "postgresql://me:Secret99@127.0.0.1:9/x"})
        self.assertEqual(reply.status_code, 400)
        self.assertIn("does not answer", reply.json()["detail"])
        self.assertNotIn("Secret99", reply.text)

    def test_a_cookie_has_room_for_so_many(self):
        visitor = self.local()
        long = sqlite_address(OFFICE)
        codes = [visitor.post("/api/databases", json={"name": f"Office {i} {'x' * 60}", "kind": "SQLite", "address": long}).status_code for i in range(40)]
        self.assertIn(400, codes)
        self.assertEqual(len(self.names(visitor)), 1 + codes.count(200))

    def test_a_database_that_went_away_does_not_block_the_others(self):
        visitor, address = self.local(), sqlite_address(OFFICE)
        visitor.post("/api/databases", json={"name": "Office", "kind": "SQLite", "address": address})
        os.remove(address.removeprefix("sqlite:///"))
        self.start()
        visitor = self.local(visitor.cookies)
        self.assertIn("There is no SQLite file", visitor.get("/api/databases").json()["databases"][1]["problem"])
        self.assertIn("result", self.ask(visitor))

    def test_a_table_can_be_looked_at(self):
        visitor = self.local()
        look = visitor.get("/api/databases/Demo shop/tables/sales").json()
        self.assertEqual((len(look["rows"]), look["more"], look["count"]), (100, True, 1244))
        self.assertEqual([c["name"] for c in look["columns"][:3]], ["id", "date", "product_id"])
        self.assertEqual(visitor.get("/api/databases/Demo shop/tables/x; DROP TABLE sales").status_code, 404)


class TestManyVisitors(ApiTest):
    def test_visitors_at_the_same_time_never_get_mixed_up(self):
        self.model = ScriptedModel(sql="DATABASE: Office\n---SQL---\nSELECT name FROM staff")
        self.start()

        def visit(number):
            visitor = self.local()
            self.assertEqual(self.add(visitor, script=f"CREATE TABLE staff(name TEXT); INSERT INTO staff VALUES ('person {number}');").status_code, 200)
            return [self.ask(visitor, "Who works here?")["result"]["rows"] for _ in range(3)]

        with ThreadPoolExecutor(10) as pool:
            self.assertEqual(list(pool.map(visit, range(10))), [[[[f"person {n}"]]] * 3 for n in range(10)])


class TestSettings(ApiTest):
    settings = {"database_url": "postgresql://nobody:Secret99@127.0.0.1:9/none"}

    def test_a_broken_setting_is_shown_to_the_owner(self):
        reply = self.local().get("/api/databases")
        self.assertEqual([d["name"] for d in reply.json()["databases"]], ["Demo shop"])
        self.assertIn("does not answer", reply.json()["notice"])
        self.assertNotIn("Secret99", reply.text)
        self.assertIsNone(self.far().get("/api/databases").json()["notice"])


class TestGuests(ApiTest):
    def setUp(self):
        self.settings = {"database_url": sqlite_address(OFFICE), "questions_per_hour": 3}
        super().setUp()

    def test_without_a_password_strangers_only_get_the_demo_shop(self):
        self.assertEqual(self.names(self.local()), ["My SQLite database"])
        guest = self.far()
        self.assertEqual(self.names(guest), ["Demo shop"])
        self.assertEqual(guest.get("/api/session").json(), {"access": "guest", "can_connect": False, "password_needed": False})
        reply = self.add(guest)
        self.assertEqual(reply.status_code, 403)
        self.assertIn("APP_PASSWORD", reply.json()["detail"])
        self.assertIn("result", self.ask(guest))

    def test_where_there_is_no_password_nobody_can_log_in(self):
        self.assertEqual(self.far().post("/api/login", json={"password": ""}).status_code, 400)

    def test_strangers_have_a_limit(self):
        guest = self.far()
        for _ in range(3):
            self.ask(guest)
        reply = guest.post("/api/questions", json={"question": "Show revenue by region"})
        self.assertEqual(reply.status_code, 429)
        self.assertIn("3 questions", reply.json()["detail"])
        self.assertIn("result", self.ask(self.far("203.0.113.8")))
        self.model.replies["write"] = "SELECT name FROM staff"
        for _ in range(4):
            self.assertIn("result", self.ask(self.local()))

    def test_calculations_cost_no_question(self):
        guest = self.far()
        for _ in range(5):
            self.assertEqual(guest.post("/api/sql", json={"sql": REGIONS}).status_code, 200)
        self.assertIn("result", self.ask(guest))
        codes = [guest.post("/api/sql", json={"sql": REGIONS}).status_code for _ in range(12)]
        self.assertEqual((codes[0], codes[-1]), (200, 429))

    def test_looking_at_an_answer_again_is_not_a_question(self):
        guest = self.far()
        for _ in range(6):
            self.events(guest, request_id="same")

    def test_a_header_does_not_make_a_new_visitor(self):
        codes = [self.far().post("/api/questions", json={"question": "hi"}, headers={"x-forwarded-for": f"1.1.1.{i}", "x-real-ip": f"1.1.1.{i}"}).status_code for i in range(5)]
        self.assertEqual(codes[-1], 429)


class TestPassword(ApiTest):
    settings = {"password": "open sesame"}

    def test_nothing_is_shown_before_the_login(self):
        for visitor in (self.far(), self.local()):
            self.assertEqual(visitor.get("/api/session").json(), {"access": "locked", "can_connect": False, "password_needed": True})
            self.assertEqual(visitor.get("/api/databases").status_code, 401)
            self.assertEqual(visitor.get("/api/databases/x/tables/y").status_code, 401)
            self.assertEqual(visitor.post("/api/questions", json={"question": "hi"}).status_code, 401)
            for path in ("sql", "forecast", "drivers"):
                self.assertEqual(visitor.post(f"/api/{path}", json={"sql": "SELECT 1"}).status_code, 401)
        self.assertEqual(self.far().get("/api/health").status_code, 200)

    def test_with_the_password_everything_opens(self):
        visitor = self.far()
        self.assertEqual(visitor.post("/api/login", json={"password": "wrong"}).status_code, 401)
        reply = visitor.post("/api/login", json={"password": "open sesame"})
        self.assertEqual(reply.json(), {"access": "full", "can_connect": True, "password_needed": True})
        self.assertIn("secure", reply.headers["set-cookie"].lower())
        self.assertEqual(self.add(visitor).status_code, 200)
        self.assertEqual(self.names(visitor), ["Demo shop", "Office"])
        visitor.post("/api/logout")
        self.assertEqual(visitor.get("/api/databases").status_code, 401)

    def test_guessing_is_slowed_down(self):
        visitor = self.far()
        codes = [visitor.post("/api/login", json={"password": str(i)}).status_code for i in range(12)]
        self.assertEqual((codes[0], codes[-1]), (401, 429))
        self.assertEqual(visitor.post("/api/login", json={"password": "open sesame"}).status_code, 429)

    def test_a_late_answer_does_not_bring_back_an_old_cookie(self):
        visitor = self.far()
        visitor.post("/api/login", json={"password": "open sesame"})
        for reply in (visitor.get("/api/databases"), visitor.post("/api/questions", json={"question": "hi"})):
            self.assertNotIn("set-cookie", reply.headers)

    def test_a_new_password_ends_old_logins(self):
        visitor = self.far()
        visitor.post("/api/login", json={"password": "open sesame"})
        self.start(password="another")
        self.assertEqual(self.far(cookies=visitor.cookies).get("/api/databases").status_code, 401)


class TestOfficeWithPassword(ApiTest):
    settings = {"password": "open sesame", "questions_per_hour": 2}

    def test_colleagues_behind_one_address_have_a_limit_each(self):
        def colleague():
            visitor = self.far()
            visitor.post("/api/login", json={"password": "open sesame"})
            return [visitor.post("/api/questions", json={"question": "hi"}).status_code for _ in range(3)]

        self.assertEqual([colleague(), colleague()], [[200, 200, 429]] * 2)


class TestOtherWebsites(ApiTest):
    settings = {"allowed_origins": ("https://pages.example",)}

    def test_a_foreign_page_cannot_act_for_the_visitor(self):
        reply = self.local().post("/api/questions", json={"question": "hi"}, headers={"origin": "https://evil.example"})
        self.assertEqual(reply.status_code, 403)
        self.assertNotIn("access-control-allow-origin", reply.headers)

    def test_a_page_from_the_settings_may(self):
        reply = self.far().get("/api/databases", headers={"origin": "https://pages.example"})
        self.assertEqual(reply.headers["access-control-allow-origin"], "https://pages.example")
        reply = self.far().post("/api/questions", json={"question": "hi"}, headers={"origin": "https://pages.example"})
        self.assertEqual(reply.status_code, 200)
        self.assertIn("samesite=none", reply.headers["set-cookie"].lower())


class TestCalculations(ApiTest):
    def post(self, path, sql, **more):
        return self.local().post(f"/api/{path}", json={"sql": sql, **more})

    def test_a_query_of_ones_own(self):
        reply = self.post("sql", REGIONS, database="Demo shop").json()
        self.assertEqual((reply["result"]["rows"][0], reply["database"], reply["sql"]), (["North America", 12412440.0], "Demo shop", REGIONS))
        self.assertEqual(reply["can"], {"forecast": False, "drivers": True})
        self.assertEqual(self.model.calls, {})  # no AI is involved

    def test_forecast(self):
        reply = self.post("forecast", MONTHS, database="Demo shop").json()
        self.assertEqual(reply["horizon"], "next month (June 2026)")
        self.assertLess(reply["expected"], 3_000_000)
        self.assertEqual(set(reply["future"][0]), {"label", "value", "low", "high"})

    def test_drivers_use_all_rows(self):
        reply = self.post("drivers", REGIONS).json()
        self.assertEqual((reply["rows"], reply["drivers"][0]["column"]), (1244, "category"))

    def test_what_is_not_possible_is_explained(self):
        reply = self.post("drivers", "SELECT name, price FROM products")
        self.assertEqual(reply.status_code, 400)
        self.assertIn("30 rows", reply.json()["detail"])

    def test_the_guard_stands_here_too(self):
        for path in ("sql", "forecast", "drivers"):
            self.assertEqual(self.post(path, "DELETE FROM sales").status_code, 403)
            self.assertEqual(self.post(path, "SELECT load_extension('x')").status_code, 400)
            self.assertEqual(self.post(path, "SELECT * FROM secrets").status_code, 400)
            self.assertIn("no such column: nope", self.post(path, "SELECT nope FROM sales").json()["detail"])


if __name__ == "__main__":
    unittest.main()
