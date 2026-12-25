from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

DECRYPT_SECRETS = Path(__file__).resolve().parents[1] / "decrypt-secrets.sh"


def credentials_from_file(path: Path) -> tuple[str, str]:
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, encoding="utf-8") as handle:
            metadata = os.fstat(handle.fileno())
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_uid != os.getuid()
                or metadata.st_mode & 0o077
            ):
                return "", ""
            value = yaml.safe_load(handle) or {}
    except (OSError, yaml.YAMLError):
        return "", ""
    if not isinstance(value, dict) or not isinstance(value.get("watchdog_secrets"), dict):
        return "", ""
    watchdog = value["watchdog_secrets"]
    return str(watchdog.get("ntfy_topic") or ""), str(watchdog.get("ntfy_token") or "")


def notification_credentials() -> tuple[str, str]:
    topic = os.environ.get("NTFY_TOPIC", "")
    token = os.environ.get("NTFY_TOKEN", "")
    if topic:
        return topic, token
    materialized = os.environ.get("VPN_SECRETS_FILE", "")
    if materialized:
        return credentials_from_file(Path(materialized))
    sops_file = os.environ.get("SOPS_FILE", "")
    if not sops_file or not Path(sops_file).is_file():
        return "", ""
    with tempfile.TemporaryDirectory(prefix="vpn-ntfy-credentials-") as directory:
        secrets_file = Path(directory) / "secrets.yaml"
        environment = os.environ.copy()
        environment.update(
            {
                "VPN_RUNTIME_DIR": directory,
                "SECRETS_FILE": str(secrets_file),
                "SOPS_FILE": sops_file,
            }
        )
        try:
            result = subprocess.run(
                [str(DECRYPT_SECRETS)],
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
                env=environment,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "", ""
        if result.returncode != 0:
            return "", ""
        return credentials_from_file(secrets_file)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: ntfy_credentials.py --check | COMMAND", file=sys.stderr)
        return 2
    command = sys.argv[1]
    topic, token = notification_credentials()
    if not topic:
        print(
            "ntfy-credentials: no alert was sent; no topic in NTFY_TOPIC, VPN_SECRETS_FILE or SOPS_FILE",
            file=sys.stderr,
        )
        return 1
    if any(mark in value for value in (topic, token) for mark in "\r\n"):
        print("ntfy-credentials: a notification value contains a line break", file=sys.stderr)
        return 1
    if command != "--check":
        os.execve(command, [command], {**os.environ, "NTFY_TOPIC": topic, "NTFY_TOKEN": token})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
