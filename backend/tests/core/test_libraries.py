"""Large libraries are loaded on first use, and never two at the same time."""

import ast
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.core import libraries


class TestLibraries(unittest.TestCase):
    def test_two_first_visitors_do_not_load_at_the_same_time(self):
        # Without this, about one fresh server in seven failed with KeyError: 'scipy'.
        inside, most, lock = 0, 0, threading.Lock()

        def slow_import(name):
            nonlocal inside, most
            with lock:
                inside += 1
                most = max(most, inside)
            time.sleep(0.02)
            with lock:
                inside -= 1
            return name

        with patch("importlib.import_module", slow_import):
            threads = [threading.Thread(target=libraries.load, args=(name,)) for name in ("a", "b", "c", "a")]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(most, 1)

    def test_nobody_loads_a_large_library_in_another_way(self):
        large = {"prophet", "shap", "xgboost", "sklearn", "statsmodels", "chromadb", "langchain_google_genai", "langchain_groq"}
        found = []
        for file in Path(libraries.__file__).parents[1].rglob("*.py"):
            for node in ast.walk(ast.parse(file.read_text())):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                found += [f"{file.name}: {name}" for name in names if name.split(".")[0] in large]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
