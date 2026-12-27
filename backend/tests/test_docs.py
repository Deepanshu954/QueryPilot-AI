"""Documents that name a class or a file that is gone are worse than none. This keeps the names true."""

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = [ROOT / "README.md", ROOT / "docs" / "HLD.md", ROOT / "docs" / "LLD.md", ROOT / "frontend" / "README.md"]


def known_names() -> set[str]:
    """Every class, function, method and constant of the project."""
    names = set()
    for file in (ROOT / "backend").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                names.add(node.id)
    for file in (ROOT / "frontend" / "src").rglob("*.ts*"):
        names |= set(re.findall(r"(?:class|interface|function|const|type)\s+(\w+)", file.read_text()))
    return names


class TestDocuments(unittest.TestCase):
    def test_every_file_they_name_exists(self):
        places = [ROOT, ROOT / "backend", ROOT / "frontend", *(p for p in (ROOT / "backend").rglob("*") if p.is_dir()), *(p for p in (ROOT / "frontend" / "src").rglob("*") if p.is_dir())]
        for document in DOCS:
            for name in re.findall(r"`([\w./-]+(?:\.py|\.tsx?|\.css|\.json|/))`", document.read_text()):
                self.assertTrue(any((place / name).exists() for place in places), f"{document.name} names {name}")

    def test_every_class_they_name_exists(self):
        known = known_names()
        example = {"NoSalaries"}  # shown as something one could add
        for document in DOCS:
            text = re.sub(r"```python.*?```", "", document.read_text(), flags=re.DOTALL)
            named = set(re.findall(r"`([A-Z][a-z]+(?:[A-Z][a-z]+)*)(?:\(\))?`", text)) | set(re.findall(r"<\|(?:\.\.|--) (\w+)", text))
            self.assertEqual(named - known - example, set(), document.name)

    def test_every_method_they_name_exists(self):
        known = known_names()
        for document in DOCS:
            for owner, method in re.findall(r"`([A-Z]\w+)\.(\w+)`", document.read_text()):
                self.assertTrue({owner, method} <= known, f"{document.name} names {owner}.{method}")

    def test_links_lead_somewhere(self):
        for document in DOCS:
            text = document.read_text()
            headings = {re.sub(r"[^\w\- ]", "", h).strip().lower().replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, re.MULTILINE)}
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if target.startswith("#"):
                    self.assertIn(target[1:], headings, document.name)
                elif "://" not in target:
                    self.assertTrue((document.parent / target.split("#")[0]).exists(), f"{document.name} links to {target}")

    def test_every_address_of_the_api_is_described(self):
        from backend.container import Container
        from backend.settings import Settings
        from backend.web.app import create_app

        real = {path for path in create_app(Container(Settings.read({}))).openapi()["paths"]}
        described = {re.sub(r"\?.*", "", path) for path in re.findall(r"`(?:GET|POST|DELETE) (/api/[^`]*)`", (ROOT / "docs" / "HLD.md").read_text())}
        self.assertEqual(described, real)


if __name__ == "__main__":
    unittest.main()
