"""Load a repository file that has no import name, such as a hyphenated script."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def load_script(relative: str, *, name: str | None = None, register: bool = False) -> ModuleType:
    """Execute one repository file as a fresh module.

    Each call returns a new module object, so a change to one test's module
    does not reach another. The module goes into sys.modules only when
    register is true (dataclasses and pickling need it).
    """
    path = ROOT / relative
    module_name = name or path.stem.replace("-", "_")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {relative}")
    module = importlib.util.module_from_spec(spec)
    if register:
        sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if register:
            sys.modules.pop(module_name, None)
        raise
    return module
