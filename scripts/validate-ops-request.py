#!/usr/bin/env python3
"""Validate ops repository request files before any credential is loaded.

Usage:
  validate-ops-request.py --root OPS [REQUEST ...]
  validate-ops-request.py --root OPS --pr BASE HEAD

An operation runs only from a reviewed file requests/<request-id>.yaml. Without
--pr, the named request files (default: every requests/*.yaml) are checked
against the targets the working tree of OPS defines. With --pr, the diff
BASE..HEAD of OPS is checked at HEAD: every added request is valid, no existing
request is changed or removed, and a change outside requests/ comes with at
least one new request (operation `none` included).

Exit 0 when clean, 1 with findings (printed one per line), 2 on usage or
repository errors. Findings name fields and paths, never field values.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

import yaml

from ops_recipient import AGE_RECIPIENT, valid_recipient

REQUEST_PATH = re.compile(r"requests/([a-z0-9][a-z0-9-]{2,62})\.yaml")
TFVARS_PATH = re.compile(r"config/tfvars/([a-z0-9-]+)/([A-Za-z0-9][A-Za-z0-9-]*)\.tfvars")
INVENTORY_PATH = re.compile(r"config/inventories/[^/]+\.ini")
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}")
DEVICE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
UNGATED = re.compile(r"(requests/.*|receipts/.*|README\.md|.*/README\.md)")

TOFU = {"plan", "apply", "destroy", "dns"}
HOSTS = {"dry-run", "deploy", "verify", "acceptance", "rotate-credentials", "issue-device", "revoke-device", "set-recipient",
         "deliver-device"}
NO_TARGETS = {"tailnet-policy", "none"}
OPERATIONS = TOFU | HOSTS | NO_TARGETS
COHORT_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
AWG_INSTANCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}")
OPTIONAL = {"issue-device": {"xray_cohorts", "awg_instance"}, "deliver-device": {"device"}}
PARAMETERS = {
    "issue-device": {"device": DEVICE, "recipient": AGE_RECIPIENT, "xray_cohorts": COHORT_NAME, "awg_instance": AWG_INSTANCE},
    "revoke-device": {"device": DEVICE},
    "set-recipient": {"device": DEVICE, "recipient": AGE_RECIPIENT},
    "deliver-device": {"device": DEVICE},
}
FIELDS = {"schema_version", "request_id", "operation", "targets", "parameters", "reason", "reconciles"}

TEMPLATE = re.compile(r"\{\{|\{%|\{#|\$|`|;|\||&|<|>|\\")
SECRET = re.compile(
    r"(-----BEGIN|AGE-SECRET-KEY-|tskey-|ghp_|gho_|ghs_|github_pat_|xox[abps]-|AKIA[0-9A-Z]{12}|"
    r"(?:pk|sk)1_[0-9a-f]{16}|[A-Za-z0-9+/=_-]{40,})"
)


class UniqueKeyLoader(yaml.SafeLoader):
    """A safe loader that refuses a repeated mapping key."""


def _mapping(loader: UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False) -> dict:
    keys = [loader.construct_object(key, deep=deep) for key, _ in node.value]
    if len(keys) != len(set(map(repr, keys))):
        raise yaml.constructor.ConstructorError(None, None, "repeated key", node.start_mark)
    return loader.construct_mapping(node, deep=deep)


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


class Tree:
    """Read paths from a working tree, or from one commit when `revision` is set."""

    def __init__(self, root: Path, revision: str | None = None):
        self.root, self.revision = root, revision

    def paths(self) -> list[str]:
        if self.revision is None:
            return sorted(str(path.relative_to(self.root)) for path in self.root.rglob("*")
                          if path.is_file() and ".git" not in path.relative_to(self.root).parts)
        result = git(self.root, "ls-tree", "-r", "-z", "--name-only", self.revision)
        if result.returncode:
            raise SystemExit("validate-ops-request: cannot list the tree")
        return sorted(path for path in result.stdout.split("\0") if path)

    def read(self, path: str) -> str:
        if self.revision is None:
            return (self.root / path).read_text()
        result = git(self.root, "show", f"{self.revision}:{path}")
        if result.returncode:
            raise SystemExit(f"validate-ops-request: cannot read {path}")
        return result.stdout


def git(repository: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repository), *args], capture_output=True, text=True, check=False)


def known_targets(tree: Tree) -> tuple[set[str], set[str]]:
    roots, hosts = set(), set()
    for path in tree.paths():
        if match := TFVARS_PATH.fullmatch(path):
            roots.add(f"{match[1]}/{match[2]}")
        elif INVENTORY_PATH.fullmatch(path):
            for line in tree.read(path).splitlines():
                line = line.strip()
                if line and not line.startswith(("#", ";", "[")):
                    name = line.split()[0]
                    if HOST.fullmatch(name):
                        hosts.add(name)
    return roots, hosts


def _strings(node: object, where: str):
    if isinstance(node, str):
        yield where, node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(value, f"{where}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _strings(value, f"{where}[{index}]")


def check_request(path: str, text: str, roots: set[str], hosts: set[str]) -> list[str]:
    match = REQUEST_PATH.fullmatch(path)
    if not match:
        return [f"{path}: a request is requests/<request-id>.yaml with a lowercase id of 3 to 63 characters"]
    try:
        request = yaml.load(text, Loader=UniqueKeyLoader)
    except yaml.YAMLError:
        return [f"{path}: not valid YAML or has a repeated key"]
    if not isinstance(request, dict):
        return [f"{path}: a request is a mapping"]
    findings = []
    unknown = sorted(set(map(str, request)) - FIELDS)
    if unknown:
        findings.append(f"{path}: unknown fields {unknown}")
    missing = sorted({"schema_version", "request_id", "operation", "targets"} - set(request))
    if missing:
        findings.append(f"{path}: missing fields {missing}")
    if request.get("schema_version") != 1 or type(request.get("schema_version")) is not int:
        findings.append(f"{path}: schema_version must be 1")
    if request.get("request_id") != match[1]:
        findings.append(f"{path}: request_id must equal the file name")
    operation = request.get("operation")
    if operation not in OPERATIONS:
        return findings + [f"{path}: unknown operation"]
    if "reconciles" in request:
        previous = request["reconciles"]
        if (not isinstance(previous, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,62}", previous)
                or previous == match[1] or operation in {"plan", "dry-run", "verify", "acceptance", "none"}):
            findings.append(f"{path}: invalid reconciliation request")
    if "reason" in request and (not isinstance(request["reason"], str) or not 0 < len(request["reason"]) <= 500):
        findings.append(f"{path}: reason must be text of at most 500 characters")

    targets = request.get("targets")
    if not isinstance(targets, list) or not all(isinstance(target, str) for target in targets):
        findings.append(f"{path}: targets must be a list of names")
        targets = []
    elif len(set(targets)) != len(targets):
        findings.append(f"{path}: targets repeat a name")
    if operation in NO_TARGETS:
        if targets:
            findings.append(f"{path}: {operation} takes no targets")
    else:
        if not targets:
            findings.append(f"{path}: {operation} needs at least one target")
        known = roots if operation in TOFU else hosts
        kind = "provider/environment with a tfvars file" if operation in TOFU else "inventory host"
        for index, target in enumerate(targets):
            if target not in known:
                findings.append(f"{path}: targets[{index}] is not a known {kind}")
            elif operation == "dns" and not target.startswith("porkbun/"):
                findings.append(f"{path}: targets[{index}] is not a porkbun root, the only root that dns may apply")
            elif operation == "destroy" and not re.fullmatch(r"(upcloud|hetzner|vultr|scaleway)/(?!ci-staging-).+", target):
                findings.append(f"{path}: targets[{index}] is not a server root that destroy supports")

    parameters = request.get("parameters", {})
    allowed = PARAMETERS.get(operation, {})
    if not isinstance(parameters, dict):
        findings.append(f"{path}: parameters must be a mapping")
        parameters = {}
    for key in sorted(set(map(str, parameters)) - set(allowed)):
        findings.append(f"{path}: parameters.{key} is not accepted by {operation}")
    for key, pattern in allowed.items():
        value = parameters.get(key)
        if key in OPTIONAL.get(operation, ()) and key not in parameters:
            continue
        if key == "xray_cohorts":
            valid = (isinstance(value, list) and len(value) <= 32 and len(set(map(repr, value))) == len(value)
                     and all(isinstance(item, str) and pattern.fullmatch(item) for item in value))
        else:
            valid = isinstance(value, str) and pattern.fullmatch(value) is not None
        if key == "recipient" and valid:
            valid = valid_recipient(value)
        if not valid:
            findings.append(f"{path}: parameters.{key} is missing or malformed")

    for where, value in _strings(request, "request"):
        if where == "request.parameters.recipient" and AGE_RECIPIENT.fullmatch(value):
            continue
        if TEMPLATE.search(value):
            findings.append(f"{path}: {where} contains template or shell syntax")
        if SECRET.search(value):
            findings.append(f"{path}: {where} looks like a secret")
    return findings


GENERATION = "config/device-generation"
PREPARED = re.compile(r"requests/prepared-[0-9a-f]{16}\.yaml")
DEVICE_DOCUMENT = re.compile(r"config/[a-z0-9][a-z0-9_-]*\.secrets\.sops\.yaml")


def check_generation(tree: Tree, changes: list[tuple[str, str]] | None = None) -> list[str]:
    invalid = [f"{GENERATION}: invalid device preparation"]
    if changes is not None and not any(path == GENERATION or PREPARED.fullmatch(path) for _, path in changes):
        return []
    paths = tree.paths()
    if GENERATION not in paths:
        return invalid if changes is not None else []
    marker = tree.read(GENERATION)
    if not re.fullmatch(r"prepared-[0-9a-f]{16}\n", marker):
        return invalid
    prepared = f"requests/{marker.strip()}.yaml"
    sources = [path for path in paths if (match := REQUEST_PATH.fullmatch(path))
               and hashlib.sha256(match[1].encode()).hexdigest()[:16] == marker.strip()[9:]]
    if prepared not in paths or len(sources) != 1:
        return invalid
    try:
        source = yaml.load(tree.read(sources[0]), Loader=UniqueKeyLoader)
        record = yaml.load(tree.read(prepared), Loader=UniqueKeyLoader)
    except yaml.YAMLError:
        return invalid
    if (not isinstance(source, dict) or source.get("operation") not in ("issue-device", "rotate-credentials", "revoke-device", "set-recipient")
            or not isinstance(record, dict) or record.get("operation") != "none" or record.get("request_id") != marker.strip()):
        return invalid
    if changes is not None:
        documents = [(status, path) for status, path in changes if DEVICE_DOCUMENT.fullmatch(path)]
        if (not documents or len(changes) != len(documents) + 2 or ("A", prepared) not in changes
                or any(status not in ("A", "M") for status, _ in changes)
                or not any(path == GENERATION for _, path in changes)):
            return invalid
    return []


def check_files(root: Path, names: list[str]) -> list[str]:
    tree = Tree(root)
    roots, hosts = known_targets(tree)
    paths = names or [path for path in tree.paths() if path.startswith("requests/") and path.endswith(".yaml")]
    findings = check_generation(tree)
    for path in paths:
        relative = str(Path(path).resolve().relative_to(root.resolve())) if Path(path).is_absolute() else path
        findings += check_request(relative, tree.read(relative), roots, hosts)
    return findings


def check_pr(root: Path, base: str, head: str) -> list[str]:
    for revision in (base, head):
        if git(root, "cat-file", "-e", f"{revision}^{{commit}}").returncode:
            raise SystemExit(f"validate-ops-request: unknown commit {revision}")
    raw = git(root, "diff", "--name-status", "--no-renames", "-z", base, head)
    if raw.returncode:
        raise SystemExit("validate-ops-request: git diff failed")
    fields = [field for field in raw.stdout.split("\0") if field]
    changes = list(zip(fields[0::2], fields[1::2]))
    tree = Tree(root, head)
    roots, hosts = known_targets(tree)
    findings, added, gated = check_generation(tree, changes), [], []
    for status, path in changes:
        if path.startswith("requests/") and path.endswith(".yaml"):
            if status == "A":
                added.append(path)
                findings += check_request(path, tree.read(path), roots, hosts)
            else:
                findings.append(f"{path}: a merged request is immutable; add a new request instead")
        elif not UNGATED.fullmatch(path):
            gated.append(path)
    if gated and not added:
        findings.append(f"{len(gated)} changed path(s) outside requests/ need a request file (operation none included)")
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate ops repository request files.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--pr", nargs=2, metavar=("BASE", "HEAD"))
    parser.add_argument("requests", nargs="*")
    args = parser.parse_args(argv)
    if not args.root.is_dir() or (args.pr and args.requests):
        parser.error("--root must be a directory, and --pr takes no request files")
    try:
        findings = check_pr(args.root, *args.pr) if args.pr else check_files(args.root, args.requests)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"validate-ops-request: {type(error).__name__}", file=sys.stderr)
        return 2
    for finding in findings:
        print(finding)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
