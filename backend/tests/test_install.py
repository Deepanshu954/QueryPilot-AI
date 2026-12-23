"""The list of packages has to give the same program today and next year."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class TestPinnedPackages(unittest.TestCase):
    def lines(self, name: str) -> list[str]:
        text = (ROOT / name).read_text()
        return [line.split(";")[0].strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]

    def test_every_package_has_an_exact_version(self):
        for name in ("requirements.txt", "backend/requirements.txt"):
            loose = [line for line in self.lines(name) if not re.fullmatch(r"[\w.\-]+(\[[\w,\-]+\])?==[\w.+!\-]+", line)]
            self.assertEqual(loose, [], f"{name} has packages without an exact version")

    def test_packages_of_packages_are_pinned_too(self):
        names = {re.split(r"[\[=]", line)[0].lower() for line in self.lines("requirements.txt")}
        self.assertIn("tokenizers", names)  # a package of ChromaDB: its version 1.0 stopped the project in December 2026

    def test_both_lists_are_the_same(self):
        self.assertEqual((ROOT / "requirements.txt").read_text(), (ROOT / "backend/requirements.txt").read_text())


if __name__ == "__main__":
    unittest.main()
