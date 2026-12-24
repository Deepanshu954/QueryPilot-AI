"""Small databases and stand-ins for the tests."""

import json
import os
import sqlite3
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from backend.adapters.databases.connector import Connector
from backend.core.data import DataSource
from backend.core.ports import LanguageModel

_folder = tempfile.TemporaryDirectory()
_count = 0

OLD_SHOP = "CREATE TABLE orders(id INTEGER, amount REAL); INSERT INTO orders VALUES (1,10),(2,20);"
NEW_SHOP = "CREATE TABLE orders(id INTEGER, total REAL, buyer TEXT); INSERT INTO orders VALUES (1,5,'Asha');"
OFFICE = "CREATE TABLE staff(id INTEGER, name TEXT); INSERT INTO staff VALUES (1,'Asha'),(2,'Ravi');"
MONTHS = "SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month"
REGIONS = "SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region ORDER BY revenue DESC"


def sqlite_address(script: str) -> str:
    """Makes a new SQLite file from a script and returns its address."""
    global _count
    _count += 1
    path = os.path.join(_folder.name, f"{_count}.db")
    connection = sqlite3.connect(path)
    connection.executescript(script)
    connection.close()
    return f"sqlite:///{path}"


def connect(name: str, script: str) -> DataSource:
    return Connector().connect(name, "SQLite", sqlite_address(script))


class FakeGemini:
    """A small server that behaves like Google's Gemini API. The project's real client talks to it.

    `answers` decides what comes back: a list of (status, text), used one after the other, or a function
    that gets the prompt and returns (status, text).
    """

    NAMES = {429: "RESOURCE_EXHAUSTED", 404: "NOT_FOUND", 503: "UNAVAILABLE", 500: "INTERNAL", 400: "INVALID_ARGUMENT"}

    def __init__(self, answers):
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
                good = {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]}
                bad = {"error": {"code": status, "message": text, "status": fake.NAMES.get(status, "UNKNOWN")}}
                data = json.dumps(good if status == 200 else bad).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.environment = {"GOOGLE_GEMINI_BASE_URL": f"http://127.0.0.1:{self.server.server_port}", "NO_PROXY": "127.0.0.1"}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class ScriptedModel(LanguageModel):
    """Stands in for the AI: recognises which of the three prompts it got and gives the reply written for it.

    A reply can be a text, a dictionary, an exception, or a list of these for one try after the other.
    """

    def __init__(self, sql=REGIONS, intent=None, answer="A summary.", pause: float = 0.0):
        self.replies = {"understand": intent or {"kind": "data"}, "write": sql, "answer": answer}
        self.prompts: dict[str, list[str]] = {"understand": [], "write": [], "answer": []}
        self.pause = pause
        self._lock = threading.Lock()

    @property
    def calls(self) -> dict[str, int]:
        return {kind: len(prompts) for kind, prompts in self.prompts.items() if prompts}

    def ask(self, prompt: str) -> str:
        kind = "understand" if "Sort the message" in prompt else "write" if "---SQL---" in prompt else "answer"
        with self._lock:
            self.prompts[kind].append(prompt)
            count = len(self.prompts[kind])
        time.sleep(self.pause)
        reply = self.replies[kind]
        if isinstance(reply, list):
            reply = reply[min(count, len(reply)) - 1]
        if isinstance(reply, Exception):
            raise reply
        if kind == "write" and "---SQL---" not in reply:
            reply = f"MEANS: What was asked.\nPLAN:\n- read\n---SQL---\n{reply}"
        return reply if isinstance(reply, str) else json.dumps(reply)
