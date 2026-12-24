"""Loads large libraries when they are first needed, one after the other.

Together they take seconds, so a server starts without them. Python can fail when two threads load
libraries that share a part, for example SHAP and Prophet with SciPy: one of them sees it half-loaded.
"""

import importlib
from threading import Lock
from types import ModuleType

_one_at_a_time = Lock()


def load(name: str) -> ModuleType:
    with _one_at_a_time:
        return importlib.import_module(name)
