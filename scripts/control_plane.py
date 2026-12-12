from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import stat
import sys
import uuid

from device_lifecycle_io import parse_manifest, safe_path
from device_migration_io import encoded, private_bytes
from opslib.safe_io import load_strict_json, write_private


@dataclass(frozen=True)
class Fleet:
    schema_version: int
    inventory: str
    known_hosts: str
    journal_host: str
    nodes: list[dict]
    publishers: list[dict]
    probe: dict
    delivery: dict

    @classmethod
    def read(cls, path):
        profile = cls(**load_strict_json(private_bytes(path, 131072)))
        if not isinstance(profile.delivery, dict) or set(profile.delivery) != {"hosts", "awg_host", "format"}:
            raise ValueError("invalid-fleet-delivery")
        return profile


@dataclass(frozen=True)
class DeviceRequest:
    action: str
    device: str
    output: str | None
    expires: str

    def create(self, fleet: Fleet, destination: Path):
        directory = destination.parent.stat()
        if directory.st_uid != os.getuid() or stat.S_IMODE(directory.st_mode) != 0o700:
            raise ValueError("private-request-directory-required")
        if (self.action == "revoke" and self.output) or (self.action in {"refresh", "revoke"} and self.expires):
            raise ValueError("unexpected-delivery-arguments")
        if self.output and Path(safe_path(self.output)) == destination:
            raise ValueError("recipient-and-request-path-conflict")
        manifest = asdict(fleet)
        manifest.update(id=str(uuid.uuid4()), action=self.action, device=self.device)
        if self.action == "revoke":
            manifest["delivery"] = None
        else:
            manifest["delivery"].update(output=self.output, expires=self.expires)
        raw = encoded(manifest)
        parse_manifest(raw)
        write_private(destination, raw, publish="no-replace")
        return {"operation_id": manifest["id"], "action": self.action, "phase": "created"}


def main():
    try:
        fleet = Fleet.read(safe_path(os.environ["REQUEST_FLEET"]))
        request = DeviceRequest(os.environ["REQUEST_ACTION"], os.environ["REQUEST_DEVICE"],
                                os.environ["REQUEST_OUTPUT"] or None, os.environ["REQUEST_EXPIRES"])
        result = request.create(fleet, Path(safe_path(os.environ["REQUEST_MANIFEST"])))
    except FileExistsError:
        print("device-request: destination exists. Select a new operation file.", file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("device-request: check the private fleet profile, delivery options and paths.", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
