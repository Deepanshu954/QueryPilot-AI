"""ASGI entrypoint supporting both repo-root (`backend.asgi:app`) and service-root (`asgi:app`) execution."""

import importlib.util
import sys
from pathlib import Path

_pkg_dir = Path(__file__).resolve().parent
if "backend" not in sys.modules:
    _init_file = _pkg_dir / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        "backend",
        str(_init_file) if _init_file.exists() else None,
        submodule_search_locations=[str(_pkg_dir)],
    )
    if spec is not None:
        pkg = importlib.util.module_from_spec(spec)
        sys.modules["backend"] = pkg
        if spec.loader is not None:
            spec.loader.exec_module(pkg)

from backend.main import app  # noqa: E402, F401
