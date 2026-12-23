"""Small databases for the tests."""

import os
import sqlite3
import tempfile

_folder = tempfile.TemporaryDirectory()
_count = 0


def sqlite_address(script: str) -> str:
    """Makes a new SQLite file from a script and returns its address."""
    global _count
    _count += 1
    path = os.path.join(_folder.name, f"{_count}.db")
    connection = sqlite3.connect(path)
    connection.executescript(script)
    connection.close()
    return f"sqlite:///{path}"


OLD_SHOP = "CREATE TABLE orders(id INTEGER, amount REAL); INSERT INTO orders VALUES (1,10),(2,20);"
NEW_SHOP = "CREATE TABLE orders(id INTEGER, total REAL, buyer TEXT); INSERT INTO orders VALUES (1,5,'Asha');"
OFFICE = "CREATE TABLE staff(id INTEGER, name TEXT); INSERT INTO staff VALUES (1,'Asha'),(2,'Ravi');"


class FakeGemini:
    """A small server that behaves like Google's Gemini API. The project's real client talks to it.

    `answers` decides what comes back: a list of (status, text), used one after the other, or a function
    that gets the prompt and returns (status, text).
    """

    def __init__(self, answers):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        self.models: list[str] = []
        self.prompts: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                prompt = body["contents"][0]["parts"][0]["text"]
                fake.models.append(self.path.split("/models/")[1].split(":")[0])
                fake.prompts.append(prompt)
                status, text = answers(prompt) if callable(answers) else answers[min(len(fake.prompts), len(answers)) - 1]
                names = {429: "RESOURCE_EXHAUSTED", 404: "NOT_FOUND", 503: "UNAVAILABLE", 500: "INTERNAL", 400: "INVALID_ARGUMENT"}
                reply = {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]} if status == 200 else {"error": {"code": status, "message": text, "status": names.get(status, "UNKNOWN")}}
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.settings = {"GEMINI_API_KEY": "test-key", "GOOGLE_GEMINI_BASE_URL": f"http://127.0.0.1:{self.server.server_port}", "NO_PROXY": "127.0.0.1"}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class ScriptedAi:
    """Stands in for ai.ask: recognises which of the four prompts it got and gives the reply written for it."""

    def __init__(self, sql="SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region ORDER BY revenue DESC", intent=None, layout=None, answer="A summary.", slow_layout=0.0):
        self.sql = [sql] if isinstance(sql, (str, Exception)) else list(sql)
        self.intent = intent or {"intent": "data_query"}
        self.layout = layout if layout is not None else {"title": "Revenue", "charts": [{"id": "c1", "type": "bar", "title": "Revenue by region", "data_source_col_x": "region", "data_source_col_y": "revenue"}]}
        self.answer, self.slow_layout = answer, slow_layout
        self.prompts: dict[str, list[str]] = {"intent": [], "sql": [], "layout": [], "answer": []}

    @property
    def calls(self):
        return {kind: len(prompts) for kind, prompts in self.prompts.items() if prompts}

    def __call__(self, prompt):
        import json
        import time

        kind = "intent" if "Sort the message" in prompt else "sql" if "---SQL---" in prompt else "layout" if "Choose up to 4 charts" in prompt else "answer"
        self.prompts[kind].append(prompt)
        if kind == "layout":
            time.sleep(self.slow_layout)
        reply = {"intent": self.intent, "sql": self.sql[min(len(self.prompts["sql"]), len(self.sql)) - 1], "layout": self.layout, "answer": self.answer}[kind]
        if isinstance(reply, Exception):
            raise reply
        if kind == "sql" and "---SQL---" not in reply:
            reply = f"PLAN:\n- read\n---SQL---\n{reply}"
        return reply if isinstance(reply, str) else json.dumps(reply)
