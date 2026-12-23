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
