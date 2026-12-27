"""Asking your own spreadsheet: a CSV file becomes a small database that only its owner can reach."""

import unittest

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.files import CsvFile, FileShelf, read_csv
from backend.core.sql.guard import SqlGuard
from backend.core.problems import DatabaseProblem
from backend.tests.helpers import ScriptedModel
from backend.tests.web.test_api import ApiTest

CITIES = "City;Visitors;Opened on\nPune;1.200;2026-01-31\nDelhi;800;2026-02-28\nMumbai;;2026-03-31\n"


class TestReading(unittest.TestCase):
    def types(self, text):
        table = read_csv(text.encode())
        return {name: str(table[name].dtype) for name in table.columns}

    def test_numbers_dates_and_words(self):
        table = read_csv("day,Net Amount,shop\n2026-01-01,10.5,North\n2026-01-02,20,South\n".encode())
        self.assertEqual(list(table.columns), ["day", "net_amount", "shop"])
        self.assertEqual(table["net_amount"].tolist(), [10.5, 20.0])
        self.assertEqual(table["day"].tolist(), ["2026-01-01", "2026-01-02"])

    def test_semicolons_and_european_numbers(self):
        table = read_csv(CITIES.encode())
        self.assertEqual(list(table.columns), ["city", "visitors", "opened_on"])
        self.assertEqual(table["visitors"].fillna(-1).tolist(), [1200, 800, -1])
        self.assertEqual(read_csv("a;b\nx;1.234,50\ny;0,5\n".encode())["b"].tolist(), [1234.5, 0.5])
        self.assertEqual(read_csv('a,b\nx,"1,234.50"\ny,"2,000"\n'.encode())["b"].tolist(), [1234.5, 2000])

    def test_money_and_percent_signs(self):
        self.assertEqual(read_csv("a,b,c\nx,$1200,5%\ny,$80.50,12.5%\n".encode())["b"].tolist(), [1200, 80.5])
        self.assertEqual(read_csv("a,b,c\nx,$1200,5%\ny,$80.50,12.5%\n".encode())["c"].tolist(), [5, 12.5])

    def test_dates_in_other_forms_become_dates_that_sort(self):
        self.assertEqual(read_csv("d,x\n31/01/2026,1\n28/02/2026,2\n".encode())["d"].tolist(), ["2026-01-31", "2026-02-28"])
        self.assertEqual(read_csv("d,x\n01/31/2026,1\n02/28/2026,2\n".encode())["d"].tolist(), ["2026-01-31", "2026-02-28"])
        self.assertEqual(read_csv("d,x\n2026-01-31 10:00,1\n2026-02-28 11:30,2\n".encode())["d"].tolist(), ["2026-01-31 10:00:00", "2026-02-28 11:30:00"])

    def test_numbers_that_are_names_stay_text(self):
        self.assertEqual(read_csv("zip,phone\n01067,+49351\n80331,+4989\n".encode())["zip"].tolist(), ["01067", "80331"])

    def test_strange_headings_and_signs(self):
        table = read_csv("id,id,,select,Umsatz (€)\n1,2,3,4,5\n".encode())
        self.assertEqual(list(table.columns), ["id", "id_2", "column_3", "select_", "umsatz"])
        self.assertEqual(read_csv("Größe,b\nä,1\n".encode("cp1252"))["grosse"].tolist(), ["ä"])

    def test_every_word_can_be_a_heading(self):
        # All words that mean something to SQLite. Each column has to be usable in a query, for the guard too.
        words = """abort action add after all alter always analyze and as asc attach autoincrement before begin between by cascade case cast check
            collate column commit conflict constraint create cross current current_date current_time current_timestamp database default deferrable deferred
            delete desc detach distinct do drop each else end escape except exclude exclusive exists explain fail false filter first following for foreign from
            full generated glob group groups having if ignore immediate in index indexed initially inner insert instead intersect into is isnull join key
            last left like limit match materialized natural no not nothing notnull null nulls of offset on or order others outer over partition plan pragma
            preceding primary query raise range recursive references regexp reindex release rename replace restrict returning right rollback row rows
            savepoint select set table temp temporary then ties to transaction trigger true unbounded union unique update using vacuum values view virtual
            when where window with without interval date month user""".split()
        shelf = FileShelf()
        source = Connector([CsvFile(shelf)]).connect("Words", "", shelf.put("order.csv", f"{','.join(words)}\n{','.join('5' for _ in words)}\n".encode()))
        self.addCleanup(source.close)
        (table,) = source.tables.values()
        self.assertEqual(len(table.columns), len(words))
        for column in table.columns:
            sql = f"SELECT {column.name}, MAX({column.name}) AS most FROM {table.name} WHERE {column.name} > 1 GROUP BY {column.name} ORDER BY {column.name}"
            SqlGuard().check(sql, source.language, source.tables)
            self.assertEqual(source.run(sql).rows.values.tolist(), [[5, 5]], sql)

    def test_the_text_files_of_excel(self):
        table = read_csv("Stadt\tBesucher\nKöln\t5\n".encode("utf-16"))
        self.assertEqual(table.values.tolist(), [["Köln", 5]])

    def test_what_is_not_a_table_is_refused(self):
        for data in (b"", b"just one line", b"\x89PNG\r\n\x1a\n\x00\x00", b"a,b\n"):
            with self.assertRaises(DatabaseProblem, msg=data):
                read_csv(data)

    def test_the_first_line_must_not_be_data(self):
        self.assertEqual(list(read_csv(b"2026-01-01,10\n2026-01-02,20\n").columns), ["column_1", "column_2"])


class TestShelf(unittest.TestCase):
    def test_a_file_is_found_by_its_content(self):
        shelf = FileShelf()
        address = shelf.put("Cities 2026.csv", CITIES.encode())
        self.assertRegex(address, r"^csv://[0-9a-f]{64}/cities_2026$")
        self.assertEqual(address, shelf.put("Cities 2026.csv", CITIES.encode()))

    def test_only_so_many_are_kept(self):
        shelf = FileShelf(most=2)
        self.addCleanup(shelf.clear)
        shelf.clear()
        first, *_ = [shelf.put("x.csv", f"a,b\n{i},{i}\n1,1\n".encode()) for i in range(3)]
        with self.assertRaisesRegex(DatabaseProblem, "choose the file again"):
            shelf.path(first)


    def test_they_never_fill_the_disk(self):
        shelf = FileShelf(most_bytes=60_000)
        self.addCleanup(shelf.clear)
        shelf.clear()
        rows = "".join(f"{i},{i}\n" for i in range(3000))
        addresses = [shelf.put("x.csv", f"a,b\n{n},{n}\n{rows}".encode()) for n in range(3)]
        with self.assertRaises(DatabaseProblem):
            shelf.path(addresses[0])
        self.assertTrue(shelf.path(addresses[-1]))  # the newest one always stays


class TestUpload(ApiTest):
    def upload(self, visitor, name="Cities.csv", data=CITIES.encode()):
        return visitor.post("/api/files", params={"name": name}, content=data)

    def test_a_guest_can_ask_their_own_file(self):
        self.model = ScriptedModel(sql="DATABASE: Cities\n---SQL---\nSELECT city, visitors FROM cities ORDER BY visitors DESC LIMIT 1")
        self.start()
        guest = self.far()
        reply = self.upload(guest).json()
        self.assertEqual((reply["name"], reply["tables"], reply["columns"], reply["rows"]), ("Cities", ["cities"], 3, 3))
        self.assertRegex(reply["file"], r"^[0-9a-f]{64}$")
        listed = guest.get("/api/databases").json()["databases"]
        self.assertEqual([(d["name"], d["kind"], d["own"]) for d in listed], [("Demo shop", "SQLite", False), ("Cities", "CSV file", True)])
        self.assertEqual(self.ask(guest, "Which city has most visitors?")["result"]["rows"], [["Pune", 1200]])
        self.assertEqual([d["name"] for d in self.far("203.0.113.9").get("/api/databases").json()["databases"]], ["Demo shop"])

    def test_a_guest_can_take_it_away_again(self):
        guest = self.far()
        self.upload(guest)
        self.assertEqual(guest.delete("/api/databases/Cities").status_code, 200)
        self.assertEqual(self.names(guest), ["Demo shop"])
        self.assertEqual(guest.delete("/api/databases/Demo shop").status_code, 403)

    def test_a_server_that_does_not_know_the_file_asks_for_it_again(self):
        # On Vercel, the next request may reach another machine, which has never seen the file.
        guest = self.far()
        file = self.upload(guest).json()["file"]
        self.container.files.clear()
        self.start()
        guest = self.far(cookies=guest.cookies)
        lost = guest.get("/api/databases").json()["databases"][1]
        self.assertEqual((lost["name"], lost["file"]), ("Cities", {"mark": file, "missing": True}))
        reply = guest.post("/api/questions", json={"question": "How many cities?"})
        self.assertEqual((reply.status_code, reply.json()["missing_files"]), (410, [file]))
        self.assertEqual(self.upload(guest).json()["file"], file)  # the page sends it again, and nothing else changes
        self.assertEqual([(d["name"], d["file"]) for d in guest.get("/api/databases").json()["databases"]], [("Demo shop", None), ("Cities", {"mark": file, "missing": False})])

    def test_two_files_with_one_name(self):
        guest = self.far()
        self.upload(guest)
        self.assertEqual(self.upload(guest, data=b"a,b\n1,2\n3,4\n").json()["name"], "Cities 2")

    def test_what_cannot_be_read_is_explained(self):
        reply = self.upload(self.far(), "photo.png", b"\x89PNG\r\n\x1a\n\x00\x00")
        self.assertEqual(reply.status_code, 400)
        self.assertIn("CSV", reply.json()["detail"])

    def test_a_large_file_is_refused(self):
        reply = self.upload(self.far(), data=b"a,b\n" + b"1,2\n" * 1_100_000)
        self.assertEqual(reply.status_code, 400)
        self.assertIn("4 MB", reply.json()["detail"])

    def test_the_file_is_read_only_too(self):
        guest = self.far()
        self.upload(guest)
        self.assertEqual(guest.post("/api/sql", json={"sql": "DELETE FROM cities", "database": "Cities"}).status_code, 403)

    def test_a_guest_cannot_reach_other_files_with_an_address(self):
        reply = self.far().post("/api/databases", json={"name": "x", "kind": "CSV file", "address": "csv://" + "0" * 64 + "/x"})
        self.assertEqual(reply.status_code, 403)


if __name__ == "__main__":
    unittest.main()
