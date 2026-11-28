#!/usr/bin/env python3
"""Adopt existing Porkbun DNS records into terraform/ops/porkbun without changing them.

fetch   read the live records of the managed domains (read-only API call) into a
        private JSON file; keys come from PORKBUN_API_KEY and
        PORKBUN_SECRET_API_KEY and calls honour HTTPS_PROXY.
blocks  match the records a plan would create (`tofu show -json` of a plan made
        without imports) with the live records and write one import block per
        record. Every reviewed record needs exactly one identical live record, and
        every live record must be reviewed or excluded by `--exclude domain:id`.
check   accept a plan made with those import blocks only if it imports exactly the
        expected IDs and changes nothing.

Errors name record keys, domains and IDs, never record content or credentials.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

API = "https://api.porkbun.com/api/json/v3/dns/retrieve/"
ADDRESS = re.compile(r'^porkbun_dns_record\.this\["([a-z0-9][a-z0-9_-]{0,63})"\]$')
DOMAIN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.[a-z]{2,63}$")
IMPORT = re.compile(r'import \{\s*to = (porkbun_dns_record\.this\["[a-z0-9_-]+"\])\s*id = "([a-z0-9.-]+:[0-9]+)"\s*\}')


class AdoptionError(Exception):
    """A categorical refusal."""


def _write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)  # an existing file keeps its mode through O_CREAT
    with os.fdopen(fd, "w") as handle:
        handle.write(text)


def fetch(domains: list[str], out: Path) -> int:
    keys = {"apikey": os.environ.get("PORKBUN_API_KEY", ""), "secretapikey": os.environ.get("PORKBUN_SECRET_API_KEY", "")}
    if not all(keys.values()):
        raise AdoptionError("PORKBUN_API_KEY and PORKBUN_SECRET_API_KEY are required")
    live = {}
    for domain in domains:
        if not DOMAIN.fullmatch(domain):
            raise AdoptionError(f"invalid domain {domain!r}")
        request = urllib.request.Request(API + domain, data=json.dumps(keys).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read())
        if body.get("status") != "SUCCESS" or not isinstance(body.get("records"), list):
            raise AdoptionError(f"{domain}: record retrieval refused")
        live[domain] = body["records"]
    _write_private(out, json.dumps(live, indent=1, sort_keys=True) + "\n")
    return sum(len(records) for records in live.values())


def _integer(value, default: int) -> int:
    return default if value in (None, "") else int(value)


def _desired(plan: dict) -> dict[str, tuple]:
    desired = {}
    for change in plan.get("resource_changes", []):
        if change.get("type") != "porkbun_dns_record":
            continue
        # Records adopted earlier stay unchanged while a new domain is adopted.
        if change["change"]["actions"] == ["no-op"]:
            continue
        match = ADDRESS.fullmatch(change.get("address", ""))
        if not match or change["change"]["actions"] != ["create"]:
            raise AdoptionError(f"{change.get('address')}: the plan without imports must only create records")
        after = change["change"]["after"]
        desired[match[1]] = (after["domain"], after.get("subdomain") or "", after["type"], after["content"],
                             _integer(after.get("ttl"), 600), _integer(after.get("prio"), 0))
    if not desired:
        raise AdoptionError("the plan creates no porkbun_dns_record")
    return desired


def _live(live: dict) -> dict[str, tuple]:
    records = {}
    for domain, entries in live.items():
        for entry in entries:
            name = entry["name"]
            if name == domain:
                subdomain = ""
            elif name.endswith("." + domain):
                subdomain = name[: -len(domain) - 1]
            else:
                raise AdoptionError(f"{domain}:{entry['id']}: record name outside its domain")
            records[f"{domain}:{entry['id']}"] = (domain, subdomain, entry["type"], entry["content"],
                                                  _integer(entry.get("ttl"), 600), _integer(entry.get("prio"), 0))
    return records


def blocks(plan: dict, live: dict, excluded: set[str]) -> str:
    desired = _desired(plan)
    records = _live(live)
    unknown = sorted(excluded - records.keys())
    if unknown:
        raise AdoptionError(f"excluded IDs are not live records: {', '.join(unknown)}")
    missing_domains = sorted({value[0] for value in desired.values()} - live.keys())
    if missing_domains:
        raise AdoptionError(f"no live inventory for: {', '.join(missing_domains)}")
    matched = {}
    for key, value in sorted(desired.items()):
        candidates = [record_id for record_id, record in records.items() if record == value and record_id not in excluded]
        if len(candidates) != 1:
            raise AdoptionError(f"{key}: {len(candidates)} identical live records, expected exactly 1")
        matched[key] = candidates[0]
    if len(set(matched.values())) != len(matched):
        raise AdoptionError("two reviewed records match the same live record")
    unreviewed = sorted(records.keys() - set(matched.values()) - excluded)
    if unreviewed:
        raise AdoptionError(f"live records neither reviewed nor excluded: {', '.join(unreviewed)}")
    return "".join(f'import {{\n  to = porkbun_dns_record.this["{key}"]\n  id = "{record_id}"\n}}\n\n'
                   for key, record_id in sorted(matched.items())).rstrip("\n") + "\n"


def check(plan: dict, imports: str) -> int:
    expected = dict(IMPORT.findall(imports))
    if not expected:
        raise AdoptionError("no import blocks to check")
    seen = {}
    for change in plan.get("resource_changes", []):
        actions = change["change"]["actions"]
        if actions != ["no-op"]:
            raise AdoptionError(f"{change['address']}: planned {'+'.join(actions)}, expected no change")
        importing = change["change"].get("importing")
        if importing is not None:
            seen[change["address"]] = importing.get("id")
    if seen != expected:
        missing = sorted(expected.keys() - seen.keys())
        wrong = sorted(address for address in seen if expected.get(address) != seen[address])
        raise AdoptionError(f"import set differs: missing {missing}, unexpected or wrong {wrong}")
    return len(seen)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--domain", action="append", required=True)
    f.add_argument("--out", type=Path, required=True)
    b = sub.add_parser("blocks")
    b.add_argument("--plan", type=Path, required=True)
    b.add_argument("--live", type=Path, required=True)
    b.add_argument("--exclude", action="append", default=[])
    b.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("check")
    c.add_argument("--plan", type=Path, required=True)
    c.add_argument("--imports", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "fetch":
            print(f"fetched {fetch(args.domain, args.out)} live records")
        elif args.mode == "blocks":
            text = blocks(json.loads(args.plan.read_text()), json.loads(args.live.read_text()), set(args.exclude))
            args.out.write_text(text)
            print(f"wrote {text.count('import {')} import blocks")
        else:
            print(f"import-only plan: {check(json.loads(args.plan.read_text()), args.imports.read_text())} records, no changes")
        return 0
    except (AdoptionError, KeyError, TypeError, ValueError, OSError) as error:
        print(f"porkbun adoption refused: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
