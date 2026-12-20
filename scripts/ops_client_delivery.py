#!/usr/bin/env python3
"""Build the client configurations of a merged deliver-device request and encrypt each to its device's recipient key.

Usage:
  ops_client_delivery.py deliver --root OPS --request REQUEST_ID --out DIR
  ops_client_delivery.py check DIR

deliver decrypts the fleet's encrypted secrets documents in memory, builds the enabled client configurations from the
shared client payload code, encrypts each with age to the delivery_recipient that issue-device or set-recipient stored in the registry entry, and
writes only ASCII-armored ciphertext, one file per artifact, into a new owner-only directory. It prints one JSON object
that lists the device names and the SHA-256 of each file, and no configuration, URL or QR code. check refuses any file in DIR that is
not age ciphertext, so an upload step can run it before anything leaves the runner. A refusal prints one category on stderr and
exits 1.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from fleet_inspection import InspectionError
from ops_device_artifacts import ARMOR, MAX_CIPHERTEXT, NAME, Refused, artifacts, endpoints
from ops_device_transaction import verify
from ops_secrets_prepare import CATEGORY, snapshot
from private_client_artifact import new_output


def deliver(root: Path, request_id: str, out: Path) -> dict:
    directory = out.lstat()
    if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.getuid()
            or stat.S_IMODE(directory.st_mode) != 0o700 or any(out.iterdir())):
        raise Refused("unsafe-recipient-output")
    with snapshot(root, request_id, {"deliver-device"}) as state:
        request, nodes, paths, _, documents, versions = state
        requested = request.get("parameters", {}).get("device")
        delivered = []
        with tempfile.TemporaryDirectory(dir=out.parent) as staging:
            for name, filename, ciphertext in artifacts(nodes, paths, documents, endpoints(nodes), requested):
                with new_output(Path(staging) / filename) as (write, _):
                    write(ciphertext.decode("ascii"))
                delivered.append({"device": name, "file": filename,
                                  "sha256": hashlib.sha256(ciphertext).hexdigest()})
            check(Path(staging))
            verify(versions)
            if not os.path.samestat(out.lstat(), directory):
                raise Refused("recipient-output-changed")
            os.replace(staging, out)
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
