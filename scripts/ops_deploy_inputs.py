#!/usr/bin/env python3
"""Validate and materialize the per-node deploy inputs kept in the ops repository.

Usage: ops_deploy_inputs.py --root <ops checkout> --out <private directory> <inventory alias>

Layout in the ops repository:

  config/deploy/<alias>/ssh-contexts.json   required: the 2-8 SSH contexts of the node
  config/deploy/<alias>/extra-vars.yml      optional: the node's non-secret extra variables
  sites/<bundle>/                           public site trees named by the extra variables

Site directory values are paths relative to the ops checkout (`sites/<bundle>`).
Materializing resolves them to absolute paths and writes the mode-0600 files that
`make dry-run` and `make deploy` read as ANSIBLE_EXTRA_VARS_FILE and
DEPLOY_SSH_CONTEXTS_FILE, after the canonical validators accept them. The command
prints only the written paths. Findings name the path and the rule, never a value.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import yaml

import fleet_inspection
from sshd_contexts import ContextError, bind_contexts, validate_contexts

SCRIPTS = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("validate_ansible_extra_vars", SCRIPTS / "validate-ansible-extra-vars.py")
extra_vars = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(extra_vars)

SITE_KEYS = ("nginx_xhttp_public_site_dir", "reality_self_steal_public_site_dir", "hysteria_public_site_dir")
SITE_VALUE = re.compile(r"sites/[a-z0-9][a-z0-9._-]{0,62}")
INPUT_FILES = {"ssh-contexts.json", "extra-vars.yml"}


class InputError(ValueError):
    """A deploy input in the ops repository would be refused by a deploy."""


def inventory_host(root: Path, alias: str) -> dict | None:
    """The node as the deploy controller reads it from an ops inventory, or None."""
    for path in sorted((root / "config/inventories").glob("*.ini")):
        try:
            return fleet_inspection.select_hosts(str(path), [alias], read_key=False)[0]
        except fleet_inspection.InspectionError:
            continue
    return None


def _unique_object(pairs):
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("repeated key")
    return dict(pairs)


def _write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def materialize(root: Path, alias: str, out: Path) -> dict[str, str]:
    """Write the validated private input files for one node into out and return their paths."""
    base = root / "config/deploy" / alias
    relative = f"config/deploy/{alias}"
    host = inventory_host(root, alias)
    if host is None:
        raise InputError(f"{relative}: not a vpn host of an inventory")
    if base.resolve() != base or not base.is_dir():
        raise InputError(f"{relative}: missing deploy input directory or a symbolic link on its path")
    unknown = sorted(entry.name for entry in base.iterdir() if entry.name not in INPUT_FILES)
    if unknown:
        raise InputError(f"{relative}: unexpected files {unknown}")
    written: dict[str, str] = {}

    contexts_path = base / "ssh-contexts.json"
    if contexts_path.is_symlink() or not contexts_path.is_file():
        raise InputError(f"{relative}/ssh-contexts.json: missing")
    try:
        contexts = json.loads(contexts_path.read_text(), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as error:
        raise InputError(f"{relative}/ssh-contexts.json: not valid JSON or has a repeated key") from error
    try:
        validate_contexts(contexts)
    except ContextError as error:
        raise InputError(f"{relative}/ssh-contexts.json: not a valid list of 2-8 SSH contexts") from error

    document: dict = {}
    extra_path = base / "extra-vars.yml"
    if extra_path.exists() or extra_path.is_symlink():
        if extra_path.is_symlink() or not extra_path.is_file():
            raise InputError(f"{relative}/extra-vars.yml: not a regular file")
        try:
            document = yaml.load(extra_path.read_text(), Loader=extra_vars.UniqueKeyLoader)
        except (yaml.YAMLError, ValueError) as error:
            raise InputError(f"{relative}/extra-vars.yml: not valid YAML or has a repeated key") from error
        if not isinstance(document, dict):
            raise InputError(f"{relative}/extra-vars.yml: must be a mapping")
        for key in SITE_KEYS:
            if key not in document:
                continue
            value = document[key]
            site = root / str(value)
            if (not isinstance(value, str) or SITE_VALUE.fullmatch(value) is None
                    or site.is_symlink() or not site.is_dir()):
                raise InputError(f"{relative}/extra-vars.yml: {key} must name an existing sites/<bundle> directory")
            document[key] = str(site)
        target = out / "extra-vars.yml"
        _write_private(target, yaml.safe_dump(document, sort_keys=True).encode())
        try:
            extra_vars.validate(target)
        except Exception as error:
            target.unlink()
            reason = error if isinstance(error, (OSError, UnicodeError, yaml.YAMLError, ValueError)) else "refused"
            raise InputError(f"{relative}/extra-vars.yml: {reason}") from error
        written["ANSIBLE_EXTRA_VARS_FILE"] = str(target)

    # The deploy binds the contexts to the public address and to the management transport and
    # port, which the extra variables may override, exactly as here.
    try:
        bind_contexts(contexts, host["address"], document.get("ansible_host", host["transport"]),
                      document.get("ansible_port", host["port"]))
    except ContextError as error:
        for path in written.values():
            Path(path).unlink()
        raise InputError(f"{relative}/ssh-contexts.json: contexts do not match the node's public and "
                         "management addresses and SSH port") from error

    target = out / "ssh-contexts.json"
    _write_private(target, json.dumps({alias: contexts}, sort_keys=True).encode())
    written["DEPLOY_SSH_CONTEXTS_FILE"] = str(target)
    return written


def validate(root: Path) -> list[str]:
    """Return a finding for every config/deploy entry that a deploy would refuse."""
    deploy = root / "config/deploy"
    if not deploy.is_dir():
        return []
    findings = []
    for entry in sorted(deploy.iterdir()):
        with tempfile.TemporaryDirectory() as scratch:
            try:
                materialize(root, entry.name, Path(scratch))
            except InputError as error:
                findings.append(str(error))
    return findings


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("alias")
    args = parser.parse_args(argv)
    out = args.out
    if not out.is_dir() or out.is_symlink() or out.stat().st_mode & 0o077 or any(out.iterdir()):
        print("ops_deploy_inputs: --out must be an empty private directory (mode 0700)", file=sys.stderr)
        return 2
    try:
        written = materialize(args.root.resolve(), args.alias, out.resolve())
    except InputError as error:
        print(f"ops_deploy_inputs: {error}", file=sys.stderr)
        return 1
    print(json.dumps(written, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
