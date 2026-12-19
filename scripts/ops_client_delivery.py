#!/usr/bin/env python3
"""Build the client configurations of a merged deliver-device request and encrypt each to its device's recipient key.

Usage:
  ops_client_delivery.py deliver --root OPS --request REQUEST_ID --out DIR
  ops_client_delivery.py check DIR

deliver decrypts the targets' encrypted secrets documents in memory, builds one sing-box configuration per device from the
shared client payload code, encrypts it with age to the delivery_recipient that issue-device or set-recipient stored in the registry entry, and
writes only ASCII-armored ciphertext, one DIR/<device>.json.age per device, into a new owner-only directory. It prints one JSON object
that lists the device names and the SHA-256 of each file, and no configuration, URL or QR code. check refuses any file in DIR that is
not age ciphertext, so an upload step can run it before anything leaves the runner. A refusal prints one category on stderr and
exits 1.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import re
import stat
import subprocess
import sys
from pathlib import Path

import device_lifecycle_credentials as credentials
from client_payload import materialize, options
from fleet_inspection import InspectionError, select_hosts
from ops_secrets_prepare import CATEGORY, Refused, decrypt, fleet, validated_request
from private_client_artifact import new_output

ARMOR = re.compile(
    r"-----BEGIN AGE ENCRYPTED FILE-----\n(?:[A-Za-z0-9+/]{64}\n)*[A-Za-z0-9+/]{1,64}={0,2}\n-----END AGE ENCRYPTED FILE-----\n")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}\.json\.age")
MAX_CIPHERTEXT = 2 * 1024 * 1024


def endpoints(root: Path, targets: list[str]) -> dict[str, str]:
    result = {}
    for host in select_hosts(str(root / "config/inventories/current.ini"), targets, include_variables=True, read_key=False):
        key = f"{host['variables'].get('provider')}:{host['variables'].get('env')}"
        try:
            result[key] = str(ipaddress.ip_address(host["service"]))
        except ValueError:
            raise Refused("device-service-address-invalid") from None
    return result


def devices(documents: dict, requested: str | None) -> dict[str, tuple[str, list[str]]]:
    found = {}
    for key, document in documents.items():
        for name, entry in document.get("client_registry", {}).items():
            if requested not in (None, name) or not isinstance(entry, dict) or entry.get("status") not in credentials.ACTIVE:
                continue
            found.setdefault(name, []).append((key, entry))
    if requested is not None and requested not in found:
        raise Refused("device-not-active-in-targets")
    result = {}
    for name, rows in sorted(found.items()):
        recipients = {entry.get("delivery_recipient") for _, entry in rows}
        if len(recipients) != 1 or None in recipients:
            raise Refused("device-without-recipient")
        hosts = rows[0][1]["hosts"]
        if not set(hosts) <= set(documents) or {key for key, _ in rows} != set(hosts):
            raise Refused("delivery-targets-must-cover-device-hosts")
        result[name] = (next(iter(recipients)), list(hosts))
    if not result:
        raise Refused("no-device-to-deliver")
    return result


def encrypt(recipient: str, plaintext: bytes) -> bytes:
    done = subprocess.run(["age", "--armor", "--recipient", recipient], input=plaintext, capture_output=True, timeout=60, check=False)
    if done.returncode or len(done.stdout) > MAX_CIPHERTEXT or not ARMOR.fullmatch(done.stdout.decode("ascii", "replace")):
        raise Refused("encryption-failed")
    return done.stdout


def deliver(root: Path, request_id: str, out: Path) -> dict:
    request = validated_request(root, request_id)
    if request["operation"] != "deliver-device":
        raise Refused("unsupported-operation")
    nodes, paths, _ = fleet(root, request["targets"])
    documents = {key: decrypt(path) for key, path in paths.items()}
    if any(record.get("phase") != "complete" for doc in documents.values() for record in doc.get("device_operations", {}).values()):
        raise Refused("device-operation-in-progress")
    selected = devices(documents, request.get("parameters", {}).get("device"))
    addresses = endpoints(root, request["targets"])
    delivered = []
    for name, (recipient, hosts) in selected.items():
        chosen = options("singbox", hosts=hosts, cohorts=[nodes[host]["cohort"] for host in hosts], awg_host="", expires="", utls="")
        payload, _ = materialize(name, chosen, documents={str(paths[host].absolute()): documents[host] for host in hosts},
                                 source_paths=[str(paths[host].absolute()) for host in hosts], private_only=True,
                                 endpoints={host: addresses[host] for host in hosts})
        ciphertext = encrypt(recipient, json.dumps(payload).encode())
        with new_output(out / f"{name}.json.age") as (write, _):
            write(ciphertext.decode("ascii"))
        delivered.append({"device": name, "file": f"{name}.json.age", "sha256": hashlib.sha256(ciphertext).hexdigest()})
    return {"delivered": delivered}


def check(directory: Path) -> int:
    count = 0
    for entry in sorted(directory.iterdir()):
        info = entry.lstat()
        if not stat.S_ISREG(info.st_mode) or not NAME.fullmatch(entry.name) or info.st_size > MAX_CIPHERTEXT:
            raise Refused("delivery-file-not-ciphertext")
        if not ARMOR.fullmatch(entry.read_bytes().decode("ascii", "replace")):
            raise Refused("delivery-file-not-ciphertext")
        count += 1
    if count == 0:
        raise Refused("no-delivery-files")
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("deliver")
    run.add_argument("--root", type=Path, required=True)
    run.add_argument("--request", required=True)
    run.add_argument("--out", type=Path, required=True)
    verify = commands.add_parser("check")
    verify.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            result = {"files": check(args.directory)}
        else:
            result = deliver(args.root.resolve(), args.request, args.out.absolute())
    except (Refused, ValueError, InspectionError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        text = str(error)
        print(text if isinstance(error, (Refused, ValueError)) and CATEGORY.fullmatch(text) else "refused", file=sys.stderr)
        return 1
    except Exception:
        print("ops_client_delivery: refused", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
