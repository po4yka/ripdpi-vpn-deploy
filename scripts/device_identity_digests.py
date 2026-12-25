#!/usr/bin/env python3
"""Digest the device identities of a secrets document; no credential or device name leaves this process."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import sys

from device_lifecycle_credentials import collections

IDENTITY = {"xray": "uuid", "hysteria": "password", "awg": "public_key", "snell": "userkey", "naive": "password"}


def digest(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def seconds(value: object) -> int | None:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return int((moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp())


def identities(document: dict) -> dict[str, dict]:
    admitted: dict[str, set[str]] = {}
    issued: dict[str, int | None] = {}
    retired: dict[str, int] = {}
    for kind, block, field in collections(document):
        for row in block.get(field) or []:
            if value := row.get(IDENTITY[kind]):
                name = digest("name", str(row.get("name") or ""))
                admitted.setdefault(name, set()).add(digest(kind, str(value).lower() if kind == "xray" else str(value)))
    for name, entry in (document.get("client_registry") or {}).items():
        moment = seconds(entry.get("issued_at"))
        if entry.get("status") in ("revoked", "burned"):
            retired[digest("name", name)] = moment or 0
        else:
            issued[digest("name", name)] = moment
    return {"admitted": {name: sorted(items) for name, items in admitted.items()}, "issued": issued, "retired": retired}


if __name__ == "__main__":
    json.dump(identities(json.load(sys.stdin)), sys.stdout)
