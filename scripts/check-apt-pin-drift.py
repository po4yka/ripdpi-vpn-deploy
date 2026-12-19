#!/usr/bin/env python3
"""Fail when an exact apt pin lags the newest update or security version of its release.

Exit codes: 0 no drift, 1 at least one pin lags, 2 the check could not run.
"""

from __future__ import annotations

import argparse
import lzma
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

ROLE_RELEASE = {
    "nginx-xhttp": "noble",
    "payload_origin": "trixie",
    "egress-proxy": "trixie",
}
THIRD_PARTY_ROLES = {"tailnet-management", "warp-outbound"}
RELEASE_TEMPLATE = re.compile(
    r"^\{\{\s*([\w.]+)\[ansible_facts\['distribution_release'\]\]\s*\}\}$"
)
SIMPLE_TEMPLATE = re.compile(r"^\{\{\s*([\w.]+)\s*\}\}$")

POCKETS = {
    "noble": [
        (f"noble-{pocket}", f"http://archive.ubuntu.com/ubuntu/dists/noble-{pocket}/{component}/binary-amd64/Packages.xz")
        for pocket in ("security", "updates")
        for component in ("main", "universe")
    ],
    "trixie": [
        ("trixie-security", "https://deb.debian.org/debian-security/dists/trixie-security/main/binary-amd64/Packages.xz"),
        ("trixie-updates", "https://deb.debian.org/debian/dists/trixie-updates/main/binary-amd64/Packages.xz"),
    ],
}


class CheckError(Exception):
    pass


def _order(char: str) -> int:
    if char == "~":
        return -1
    if char.isalpha():
        return ord(char)
    return ord(char) + 256


def _compare_part(left: str, right: str) -> int:
    while left or right:
        left_text = re.match(r"\D*", left).group()
        right_text = re.match(r"\D*", right).group()
        for a, b in zip(left_text.ljust(len(right_text), "\0"), right_text.ljust(len(left_text), "\0")):
            weight_a = 0 if a == "\0" else _order(a)
            weight_b = 0 if b == "\0" else _order(b)
            if weight_a != weight_b:
                return -1 if weight_a < weight_b else 1
        left, right = left[len(left_text):], right[len(right_text):]
        left_num = re.match(r"\d*", left).group()
        right_num = re.match(r"\d*", right).group()
        left, right = left[len(left_num):], right[len(right_num):]
        if int(left_num or 0) != int(right_num or 0):
            return -1 if int(left_num or 0) < int(right_num or 0) else 1
    return 0


def _split_version(version: str) -> tuple[int, str, str]:
    epoch, sep, rest = version.partition(":")
    if not sep:
        epoch, rest = "0", version
    upstream, _, revision = rest.rpartition("-") if "-" in rest else (rest, "", "")
    return int(epoch), upstream, revision


def compare_versions(left: str, right: str) -> int:
    left_epoch, left_up, left_rev = _split_version(left)
    right_epoch, right_up, right_rev = _split_version(right)
    if left_epoch != right_epoch:
        return -1 if left_epoch < right_epoch else 1
    return _compare_part(left_up, right_up) or _compare_part(left_rev, right_rev)


def parse_packages(text: str) -> dict[str, str]:
    newest: dict[str, str] = {}
    for stanza in text.split("\n\n"):
        fields = dict(re.findall(r"^(Package|Version): (\S+)$", stanza, re.MULTILINE))
        name, version = fields.get("Package"), fields.get("Version")
        if name and version and (name not in newest or compare_versions(version, newest[name]) > 0):
            newest[name] = version
    return newest


def fetch_index(url: str) -> str:
    last: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return lzma.decompress(response.read()).decode("utf-8")
        except (urllib.error.URLError, OSError, lzma.LZMAError) as error:
            last = error
            time.sleep(2 * attempt)
    raise CheckError(f"cannot fetch {url}: {last}")


def _role_defaults(root: Path, role: str) -> dict:
    path = root / "ansible" / "roles" / role / "defaults" / "main.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {} if path.is_file() else {}


def _lookup(variables: dict, dotted: str):
    value = variables
    for key in dotted.split("."):
        if not isinstance(value, dict) or key not in value:
            raise CheckError(f"cannot resolve {dotted}")
        value = value[key]
    return value


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def discover_pins(root: Path) -> list[tuple[str, str, str, str]]:
    pins = []
    for path in sorted((root / "ansible" / "roles").glob("*/tasks/*.yml")):
        role = path.parent.parent.name
        rel = path.relative_to(root).as_posix()
        for task in _walk(yaml.safe_load(path.read_text(encoding="utf-8"))):
            module = task.get("ansible.builtin.apt")
            if not isinstance(module, dict):
                continue
            names = module.get("name")
            for entry in names if isinstance(names, list) else [names]:
                if not isinstance(entry, str) or "=" not in entry:
                    continue
                package, _, version = entry.partition("=")
                if role in THIRD_PARTY_ROLES:
                    continue
                variables = _role_defaults(root, role)
                match = RELEASE_TEMPLATE.match(version)
                if match:
                    for release, resolved in _lookup(variables, match.group(1)).items():
                        pins.append((rel, release, package, str(resolved)))
                    continue
                match = SIMPLE_TEMPLATE.match(version)
                if match:
                    version = str(_lookup(variables, match.group(1)))
                elif "{{" in version:
                    raise CheckError(f"{rel}: unsupported template in pin {entry}")
                if role not in ROLE_RELEASE:
                    raise CheckError(f"{rel}: classify role {role} in ROLE_RELEASE or THIRD_PARTY_ROLES")
                pins.append((rel, ROLE_RELEASE[role], package, version))
    return pins


def find_drift(pins, load_pocket) -> list[str]:
    cache: dict[str, dict[str, tuple[str, str]]] = {}
    problems = []
    for rel, release, package, pinned in pins:
        if release not in POCKETS:
            raise CheckError(f"{rel}: no pockets known for release {release}")
        if release not in cache:
            merged: dict[str, tuple[str, str]] = {}
            for pocket, url in POCKETS[release]:
                for name, version in parse_packages(load_pocket(url)).items():
                    if name not in merged or compare_versions(version, merged[name][0]) > 0:
                        merged[name] = (version, pocket)
            cache[release] = merged
        newest = cache[release].get(package)
        if newest and compare_versions(newest[0], pinned) > 0:
            problems.append(
                f"{rel}: {package}={pinned} ({release}) lags {newest[1]} {newest[0]}"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    try:
        pins = discover_pins(args.root)
        problems = find_drift(pins, fetch_index)
    except CheckError as error:
        print(f"apt pin drift check could not run: {error}", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    if problems:
        print(f"{len(problems)} apt pin(s) lag the archive; bump them in the same change as the node upgrade.")
        return 1
    print(f"{len(pins)} apt pin(s) match the newest update and security versions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
