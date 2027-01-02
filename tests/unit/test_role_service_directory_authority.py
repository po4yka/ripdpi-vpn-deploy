from __future__ import annotations

from pathlib import Path, PurePosixPath
import re

import yaml


ROLES = Path(__file__).resolve().parents[2] / "ansible/roles"
DEFAULTED = re.compile(r"\{\{[^{}]*?default\('([^']*)'\)[^{}]*\}\}")
QUOTED_PATH = re.compile(r"'(/[^']*)'")


def _tasks(items):
    for task in items or []:
        yield task
        for key in ("block", "rescue", "always"):
            yield from _tasks(task.get(key))


def _loop_items(loop):
    if isinstance(loop, str):
        return [path + "item" if path.endswith("/") else path for path in QUOTED_PATH.findall(loop)]
    return loop


def _expanded(arguments, item) -> dict[str, str]:
    values = {"{{ item }}": item} if isinstance(item, str) else {}
    if isinstance(item, dict):
        values = {"{{ item." + key + " }}": str(value) for key, value in item.items()}
    result = {}
    for name, value in arguments.items():
        text = str(value)
        for expression, replacement in values.items():
            text = text.replace(expression, replacement)
        result[name] = DEFAULTED.sub(r"\1", text)
    return result


def _file_operations():
    for source in sorted(ROLES.glob("*/tasks/**/*.yml")):
        document = yaml.safe_load(source.read_text())
        for task in _tasks(document if isinstance(document, list) else []):
            arguments = task.get("ansible.builtin.file")
            if not isinstance(arguments, dict):
                continue
            for item in _loop_items(task.get("loop", [None])):
                operation = _expanded(arguments, item)
                path = operation.get("path", operation.get("dest", ""))
                if path.startswith("/"):
                    yield str(source.relative_to(ROLES)), task, PurePosixPath(path), operation


def _service_writable(operation) -> bool:
    mode = operation.get("mode", "")
    shared = bool(re.fullmatch(r"[0-7]{3,5}", mode)) and bool(int(mode, 8) & 0o022)
    return operation.get("state") == "directory" and (shared or operation.get("owner", "root") != "root")


def test_root_never_follows_a_link_inside_a_service_writable_directory() -> None:
    operations = list(_file_operations())
    writable = {path for _, _, path, operation in operations if _service_writable(operation)}
    nested = [(source, task["name"], str(path), operation.get("follow"))
              for source, task, path, operation in operations
              if operation.get("state") not in {"absent", "link"} and "become_user" not in task
              and writable.intersection(path.parents)]

    assert {"Transfer existing Xray diagnostic textfile to the exporter account",
            "Ensure subscription dir, routes, and durable bootstrap consumption state",
            "Create the live page state directories"} <= {name for _, name, _, _ in nested}
    assert [entry[:3] for entry in nested if entry[3] != "False"] == []
