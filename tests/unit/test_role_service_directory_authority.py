from __future__ import annotations

from pathlib import Path, PurePosixPath
import re
import sys

from ansible.errors import AnsibleUndefinedVariable
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template
import yaml


ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "ansible/roles"
sys.path.insert(0, str(ROOT / "scripts"))
from template_render import merge_render_vars  # noqa: E402

SYSTEM_DIRECTORIES = {PurePosixPath(path) for path in (
    "/", "/etc", "/opt", "/run", "/srv", "/usr", "/usr/local", "/usr/local/lib", "/usr/local/libexec",
    "/var", "/var/cache", "/var/lib", "/var/log", "/var/www")}
PATH_KNOWN_ONLY_AT_RUN_TIME = {
    ("amneziawg/tasks/enable.yml", "Ensure pinned Go toolchain directories"),
    ("amneziawg/tasks/enable.yml", "Prepare immutable AmneziaWG acquisition directories"),
    ("backup/tasks/configure-only.yml", "Prepare private script staging directories"),
    ("baseline/tasks/main.yml", "Create the admin SSH directory"),
    ("liveness-sentinel/tasks/awg.yml", "Create the content-addressed correction directory the installer requires"),
    ("liveness-sentinel/tasks/engine.yml", "Make the staged binary executable by root only"),
    ("nginx-xhttp/tasks/enable.yml", "Prepare absent public asset parents with nginx-readable traversal"),
    ("observability_agent/tasks/main.yml", "Restrict private observability credential candidate"),
    ("reality-self-steal/tasks/configure.yml", "Prepare empty directory scaffold for private candidate binding"),
    ("runtime-release/tasks/main.yml", "Ensure runtime release directories"),
    ("runtime-release/tasks/source-build.yml", "Ensure runtime source-build receipt directory"),
    ("runtime-release/tasks/source-build.yml", "Ensure runtime source-build staging directory"),
    ("security_audit/tasks/main.yml", "Ensure security audit report directory"),
    ("transport-egress/tasks/destination-deny.yml", "Prepare private content-addressed deny data directory"),
    ("xray-runtime/tasks/main.yml", "Ensure Xray release directory"),
    ("xray-runtime/tasks/main.yml", "Ensure pinned Xray binary permissions"),
}


def _trusted(value):
    if isinstance(value, str):
        return trust_as_template(value)
    if isinstance(value, dict):
        return {key: _trusted(item) for key, item in value.items()}
    return [_trusted(item) for item in value] if isinstance(value, list) else value


def _tasks(items):
    for task in items or []:
        yield task
        for key in ("block", "rescue", "always"):
            yield from _tasks(task.get(key))


def _file_operations():
    shared = _trusted(merge_render_vars() | {"public_site_live": {"site": {"digest": "0" * 64}}})
    operations, runtime_only = [], set()
    for source in sorted(ROLES.glob("*/tasks/**/*.yml")):
        document = yaml.safe_load(source.read_text())
        name = str(source.relative_to(ROLES))
        for task in _tasks(document if isinstance(document, list) else []):
            arguments = task.get("ansible.builtin.file")
            if not isinstance(arguments, dict) or arguments.get("state") in {"absent", "link"}:
                continue
            templar = Templar(loader=DataLoader(), variables=shared | _trusted(task.get("vars", {})))
            variable = task.get("loop_control", {}).get("loop_var", "item")
            try:
                for item in templar.template(_trusted(task.get("loop", [None]))):
                    templar.available_variables = templar.available_variables | {variable: item}
                    operation = templar.template(_trusted(arguments))
                    path = operation.get("path", operation.get("dest"))
                    if path:
                        operations.append((name, task, PurePosixPath(path), operation))
                    else:
                        runtime_only.add((name, task["name"]))
            except AnsibleUndefinedVariable:
                runtime_only.add((name, task["name"]))
    return operations, runtime_only


def _service_writable(operation) -> bool:
    mode = str(operation.get("mode", ""))
    shared = bool(re.fullmatch(r"[0-7]{3,5}", mode)) and bool(int(mode, 8) & 0o022)
    return operation.get("state") == "directory" and (shared or operation.get("owner", "root") != "root")


def test_root_never_follows_a_link_inside_a_service_writable_directory() -> None:
    operations, runtime_only = _file_operations()
    declared = {path for _, _, path, operation in operations if operation.get("state") == "directory"}
    writable = {path for _, _, path, operation in operations if _service_writable(operation)}
    writable |= {parent for path in writable for parent in path.parents if parent not in declared | SYSTEM_DIRECTORIES}
    nested = [(source, task["name"], str(path), operation.get("follow"))
              for source, task, path, operation in operations
              if "become_user" not in task and writable.intersection(path.parents)]

    assert runtime_only == PATH_KNOWN_ONLY_AT_RUN_TIME
    assert {"Transfer existing Xray diagnostic textfile to the exporter account",
            "Ensure subscription dir, routes, and durable bootstrap consumption state",
            "Create the live page state directories",
            "Create the node-label relay shutdown queue",
            "Create observability agent private directories"} <= {name for _, name, _, _ in nested}
    assert [entry[:3] for entry in nested if entry[3] is not False] == []
