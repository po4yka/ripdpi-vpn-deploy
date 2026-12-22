"""Operator scripts share code through opslib: no new dynamic import or private-write copy.

The baseline holds the remaining count for each file. A count can only fall, and the baseline follows it.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path

import pytest

from shipped_scripts import shipped_files

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tests/script-package-baseline.json"
LOADERS = {"spec_from_file_location", "SourceFileLoader"}
WRITERS = {"O_EXCL", "O_TRUNC", "mkstemp", "NamedTemporaryFile"}
HELPERS = {"module", "_module", "import_module"}
HYPHENATED = {path.name for path in (ROOT / "scripts").glob("*-*.py")}
SHARED_WRITER = "scripts/opslib/safe_io.py"


def _count(source: str, names: set[str]) -> int:
    return sum(
        (isinstance(node, ast.Attribute) and node.attr in names) or (isinstance(node, ast.Name) and node.id in names)
        for node in ast.walk(ast.parse(source))
    )


def _loads_by_file_name(source: str) -> int:
    """Count calls such as module("deploy-controller"), which pass a hyphenated script name to a loader."""
    total = 0
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if called in HELPERS:
            total += sum(
                isinstance(item, ast.Constant) and f"{item.value}.py" in HYPHENATED
                for argument in node.args for item in ast.walk(argument)
            )
    return total


def measure() -> dict[str, dict[str, int]]:
    listed = subprocess.run(["git", "ls-files", "scripts"], cwd=ROOT, capture_output=True, text=True, check=True)
    shipped = shipped_files()
    result: dict[str, dict[str, int]] = {"dynamic_imports": {}, "private_writes": {}}
    for name in listed.stdout.splitlines():
        path = ROOT / name
        if not name.endswith((".py", ".sh")) or path.is_symlink() or not path.is_file():
            continue
        text = path.read_text(errors="replace")
        if name.endswith(".sh"):
            counts = {"dynamic_imports": len(re.findall("|".join(sorted(LOADERS)), text))}
        else:
            counts = {"dynamic_imports": _count(text, LOADERS) + _loads_by_file_name(text)}
            if name not in shipped and name != SHARED_WRITER:
                counts["private_writes"] = _count(text, WRITERS)
        for kind, count in counts.items():
            if count:
                result[kind][name] = count
    return result


@pytest.mark.parametrize("kind", ["dynamic_imports", "private_writes"])
def test_no_new_copy_of_shared_code(kind: str) -> None:
    allowed = json.loads(BASELINE.read_text())[kind]
    current = measure()[kind]
    grown = {name: count for name, count in current.items() if count > allowed.get(name, 0)}
    assert grown == {}, (
        "import the code by name from scripts/opslib instead"
        if kind == "dynamic_imports"
        else "use write_private or create_private from scripts/opslib/safe_io.py instead"
    )
    stale = {name: count for name, count in allowed.items() if (ROOT / name).exists() and current.get(name, 0) < count}
    assert stale == {}, f"lower these counts in {BASELINE.name}"


def test_counter_sees_each_form() -> None:
    assert _count("import importlib.util\nimportlib.util.spec_from_file_location('a', 'b')", LOADERS) == 1
    assert _count("from importlib.machinery import SourceFileLoader\nSourceFileLoader('a', 'b')", LOADERS) == 1
    assert _count("import os\nos.open('a', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)", WRITERS) == 1
    assert _count("from tempfile import mkstemp\nmkstemp()", WRITERS) == 1
    assert _loads_by_file_name("module('deploy-controller')\nmodule('recovery_io')") == 1
    assert _count("import os\nos.open('a.lock', os.O_RDWR | os.O_CREAT, 0o600)", WRITERS) == 0
