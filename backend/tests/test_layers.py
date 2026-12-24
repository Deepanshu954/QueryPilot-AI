"""The arrows of the architecture, checked in the code itself.

    web ──> services ──> core <── adapters

An import against an arrow makes this test fail. See docs/HLD.md.
"""

import ast
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]

# What each layer may use from this project.
MAY_USE = {
    "core": {"core"},
    "services": {"services", "core"},
    "adapters": {"adapters", "core", "settings"},
    "web": {"web", "services", "core", "settings", "container"},
    "settings": set(),
    "container": {"adapters", "services", "core", "settings"},
}
# Libraries that belong to one layer only. Nobody else may know them.
BELONGS_TO = {"fastapi": "web", "starlette": "web", "cryptography": "web", "sqlalchemy": "adapters", "langgraph": "services", "dotenv": "settings"}


def imports_of(file: Path) -> set[tuple[str, ...]]:
    """Every import as its full path: ("backend", "core", "data") or ("fastapi",)."""
    package = file.relative_to(BACKEND.parent).with_suffix("").parts[:-1]
    found = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.Import):
            found |= {tuple(alias.name.split(".")) for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else ()
            path = (*base, *(node.module or "").split(".")) if node.module else base
            found |= {(*path, alias.name) for alias in node.names} if path == ("backend",) else {path}
    return found


class TestLayers(unittest.TestCase):
    def files(self):
        for file in BACKEND.rglob("*.py"):
            layer = file.relative_to(BACKEND).parts[0].removesuffix(".py")
            if layer in MAY_USE:
                yield layer, file

    def test_no_layer_reaches_where_it_should_not(self):
        wrong = []
        for layer, file in self.files():
            for path in imports_of(file):
                if path[0] == "backend" and path[1] not in MAY_USE[layer]:
                    wrong.append(f"{file.relative_to(BACKEND)} uses {'.'.join(path)}")
        self.assertEqual(wrong, [])

    def test_libraries_stay_in_their_layer(self):
        wrong = [f"{file.relative_to(BACKEND)} uses {path[0]}" for layer, file in self.files() for path in imports_of(file) if BELONGS_TO.get(path[0], layer) != layer]
        self.assertEqual(wrong, [])

    def test_only_the_container_puts_the_layers_together(self):
        builders = {file.name for _, file in self.files() if {p[1] for p in imports_of(file) if p[0] == "backend"} >= {"adapters", "services"}}
        self.assertEqual(builders, {"container.py"})

    def test_every_file_is_small_enough_to_have_one_job(self):
        long = {str(file.relative_to(BACKEND)): count for _, file in self.files() if (count := len(file.read_text().splitlines())) > 330}
        self.assertEqual(long, {})


if __name__ == "__main__":
    unittest.main()
