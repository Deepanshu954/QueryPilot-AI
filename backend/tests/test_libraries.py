"""Large libraries are loaded on first use, and never two at the same time."""

import threading
import time
import unittest
from unittest.mock import patch

from backend import libraries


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

    def test_no_module_loads_a_large_library_on_its_own(self):
        import re
        from pathlib import Path

        folder = Path(libraries.__file__).parent
        large = r"^\s+(?:from|import) (prophet|shap|xgboost|sklearn|statsmodels|chromadb|langchain)"
        found = [f"{p.name}: {m.group(0).strip()}" for p in folder.glob("*.py") for m in re.finditer(large, p.read_text(), re.MULTILINE)]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
