#!/usr/bin/env python3
"""Install the pinned sing-box and Xray that the deploy controller checks into one directory.

Usage: install-liveness-engines.py DIRECTORY

A CI deploy proves liveness through a sentinel, and the controller refuses before any host
write unless the local sing-box and Xray match the pins in
ansible/roles/liveness-sentinel/files/runtime-pins.json. This command downloads the
linux-amd64 archives named there, verifies their SHA-256, writes each executable as
DIRECTORY/<engine> (mode 0755) and checks the version it reports. Put DIRECTORY first on PATH.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from recovery_io import module

provision = module("provision-disposable-liveness-runtime")


def install(directory: Path) -> None:
    directory.mkdir(mode=0o755, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        for name, engine in provision.ENGINES.items():
            archive_name, digest = engine["archives"]["amd64"]
            payload = provision.verified_download(
                engine["url"].format(version=engine["version"], archive=archive_name), digest, Path(work) / archive_name)
            binary = directory / name
            binary.write_bytes(provision.engine_binary(name, archive_name, payload, "amd64"))
            binary.chmod(0o755)
            output = subprocess.run([str(binary), "version"], capture_output=True, text=True, check=True).stdout
            if provision.version_of(output) != engine["version"]:
                raise provision.ProvisionError(f"{name}-version")


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: install-liveness-engines.py DIRECTORY", file=sys.stderr)
        return 2
    try:
        install(Path(argv[0]))
    except (provision.ProvisionError, OSError, subprocess.CalledProcessError) as error:
        print(f"install-liveness-engines: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
