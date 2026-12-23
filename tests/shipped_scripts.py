"""Find the Python files that run on a node or another host, where opslib does not exist."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _loop_items(node: object) -> set[str]:
    items: set[str] = set()
    if isinstance(node, list):
        for child in node:
            items |= _loop_items(child)
    elif isinstance(node, dict):
        loop = node.get("loop")
        if isinstance(loop, list) and "../scripts/" in json.dumps(node, default=str):
            items |= {f"scripts/{item}" for item in loop if isinstance(item, str) and item.endswith(".py")}
        for child in node.values():
            items |= _loop_items(child)
    return items


def shipped_files() -> set[str]:
    """Return repository paths that Ansible, CI install steps or a program sent over SSH copy out of the checkout."""

    def ls_files(*paths: str) -> list[str]:
        return subprocess.run(
            ["git", "ls-files", *paths], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.splitlines()

    tracked = ls_files("ansible")
    shipped = {name for name in tracked if re.fullmatch(r"ansible/roles/[^/]+/files/.+\.py", name)}
    install = re.compile(
        r"^[ \t]*(?:sudo[ \t]+(?:-\S+[ \t]+)*)?install[ \t](?:[^\n]*\\\n)*?[^\n]*?\bscripts/([A-Za-z0-9_.-]+\.py)",
        re.MULTILINE,
    )
    for name in ls_files(".github", "scripts/*.sh"):
        if (ROOT / name).is_file() and not (ROOT / name).is_symlink():
            shipped.update(f"scripts/{match}" for match in install.findall((ROOT / name).read_text(errors="replace")))
    source_read = re.compile(r"scripts/([A-Za-z0-9_.-]+\.py)['\"]\)\.read_(?:text|bytes)\(")
    revision_read = re.compile(r"['\"]:scripts/([A-Za-z0-9_.-]+\.py)['\"]")
    fenced_read = re.compile(r"read_fenced_input\(ROOT ?/ ?['\"]scripts/([A-Za-z0-9_.-]+\.py)['\"]\)")
    module_read = re.compile(r"Path\((\w+)\.__file__\)\.read_(?:text|bytes)\(")
    for name in ls_files("scripts/*.py"):
        if name.count("/") != 1:
            continue
        text = (ROOT / name).read_text(errors="replace")
        shipped.update(f"scripts/{match}" for match in source_read.findall(text))
        shipped.update(f"scripts/{match}" for match in revision_read.findall(text))
        shipped.update(f"scripts/{match}" for match in fenced_read.findall(text))
        for alias in module_read.findall(text):
            imported = re.search(rf"^\s*import\s+(\w+)\s+as\s+{alias}\s*$|^\s*import\s+({alias})\s*$", text, re.MULTILINE)
            assert imported, f"{name}: no import for {alias}"
            shipped.add(f"scripts/{imported.group(1) or imported.group(2)}.py")
    for name in tracked:
        if not name.endswith((".yml", ".yaml", ".j2")):
            continue
        text = (ROOT / name).read_text(errors="replace")
        shipped.update(f"scripts/{match}" for match in re.findall(r"\.\./scripts/([A-Za-z0-9_.-]+\.py)", text))
        if re.search(r"\.\./scripts/(?:\{\{\s*item|'+\s*~\s*item)", text):
            looped = _loop_items(yaml.safe_load(text))
            assert looped, f"{name}: no literal loop items for a ../scripts/ item reference"
            shipped |= looped
    return shipped
