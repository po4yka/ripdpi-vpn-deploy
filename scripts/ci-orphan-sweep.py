#!/usr/bin/env python3
"""Remove disposable CI servers that outlived the run that created them.

The disposable deploy keeps its Terraform state in the hosted runner's private
work directory. When the runner is lost, or its cleanup step is stopped, no
state is left to destroy from, so this sweep reads the provider API directly.

Selection is fail-closed. It completes before any deletion and selects only a
server that carries the exact identity `scripts/ci-real-deploy.py` gives it:
hostname `vpn-<env>.ci.test`, labels exactly `managed_by=terraform` and
`env=<env>` with `<env>` = `ci-staging-<16 hex>`, and only its own root and
SSH seed disks attached. It must also be older than MIN_AGE. A listing or
detail error, an unexpected response shape, an unparseable creation time or a
server that carries part of that identity but not all of it stops the sweep
before it deletes anything.
"""
from __future__ import annotations

import argparse
import http.client
import importlib.util
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("staging_cleanup_guard", ROOT / "scripts/staging-cleanup-guard.py")
guard = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(guard)
GuardError = guard.GuardError

# A disposable job runs for at most 120 minutes and its cleanup step for 20 more
# (.github/workflows/ci-disposable-deploy.yml). A server older than this cannot
# belong to a run that is still alive.
MIN_AGE = timedelta(hours=4)
PAGE = 100
MAX_PAGES = 50
MAX_BYTES = 1024 * 1024
ENV_RE = re.compile(r"ci-staging-[0-9a-f]{16}")
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
STOP_WAIT_SECONDS = 180

Request = Callable[..., tuple[int, dict[str, Any]]]


def _allowed(method: str, path: str) -> bool:
    server = r"/1\.3/server/" + UUID_RE.pattern
    return any(method == m and re.fullmatch(p, path) for m, p in (
        ("GET", r"/1\.3/server\?limit=100&offset=[0-9]{1,5}"),
        ("GET", server),
        ("POST", server + r"/stop"),
        ("DELETE", server + r"\?storages=1&backups=delete"),
        ("GET", r"/1\.3/storage/" + UUID_RE.pattern),
    ))


def upcloud_request(authorization: str, *, timeout: float = 15.0) -> Request:
    """The only provider boundary: a fixed allowlist of sweep calls, no redirects."""

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args: Any) -> None:
            return None

    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()),
                                         NoRedirect())

    def request(path: str, *, method: str = "GET", body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        if not _allowed(method, path):
            raise GuardError("provider request is outside the sweep allowlist")
        headers = {"Authorization": authorization, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(guard.API_ROOT + path, data=data, headers=headers, method=method)
        try:
            response = opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as exc:
            response = exc
        except (OSError, urllib.error.URLError) as exc:
            raise GuardError("provider request failed") from exc
        try:
            status = int(response.status)
            raw = response.read(MAX_BYTES + 1)
        except (OSError, http.client.HTTPException) as exc:
            raise GuardError("provider request failed") from exc
        finally:
            response.close()
        if len(raw) > MAX_BYTES:
            raise GuardError("provider response exceeds size limit")
        return status, guard._json_object(raw, "provider response") if raw else {}

    return request


def _labels(value: Any) -> dict[str, str]:
    """Server labels as a dict; a malformed or repeated label is a listing error."""
    items = value.get("label") if isinstance(value, dict) and set(value) == {"label"} else None
    if not isinstance(items, list):
        raise GuardError("provider server labels are malformed")
    labels: dict[str, str] = {}
    for item in items:
        if (not isinstance(item, dict) or set(item) != {"key", "value"}
                or not isinstance(item["key"], str) or not isinstance(item["value"], str)
                or item["key"] in labels):
            raise GuardError("provider server labels are malformed")
        labels[item["key"]] = item["value"]
    return labels


def list_servers(request: Request) -> list[dict[str, Any]]:
    """Every server of the account; a short page is the only accepted end of the list."""
    servers: list[dict[str, Any]] = []
    for number in range(MAX_PAGES):
        status, payload = request(f"/1.3/server?limit={PAGE}&offset={number * PAGE}")
        wrapper = payload.get("servers") if status == 200 and set(payload) == {"servers"} else None
        page = wrapper.get("server") if isinstance(wrapper, dict) and set(wrapper) == {"server"} else None
        if not isinstance(page, list) or len(page) > PAGE:
            raise GuardError("provider server listing is invalid")
        for server in page:
            if (not isinstance(server, dict) or not isinstance(server.get("uuid"), str)
                    or not UUID_RE.fullmatch(server["uuid"]) or not isinstance(server.get("hostname"), str)):
                raise GuardError("provider server listing is invalid")
            server["labels"] = _labels(server.get("labels"))
        servers.extend(page)
        if len(page) < PAGE:
            if len({server["uuid"] for server in servers}) != len(servers):
                raise GuardError("provider server listing changed during pagination")
            return servers
    raise GuardError("provider server listing exceeds the page limit")


def _ci_environment(server: dict[str, Any]) -> str | None:
    """The CI environment of an exact CI server; None for a server with no CI marker at all."""
    hostname, labels = server["hostname"], server["labels"]
    env = labels.get("env", "")
    # Operator staging also uses ci-staging-<run> names, but never the CI host domain.
    if not hostname.endswith(".ci.test") and not ENV_RE.fullmatch(env):
        return None
    if hostname == "vpn-" + env + ".ci.test" and labels == {"managed_by": "terraform", "env": env}:
        return env
    raise GuardError("a server carries part of the disposable CI identity")


def _details(request: Request, uuid: str, hostname: str, env: str) -> dict[str, Any]:
    status, payload = request(f"/1.3/server/{uuid}")
    server = payload.get("server") if status == 200 else None
    if (not isinstance(server, dict) or server.get("uuid") != uuid or server.get("hostname") != hostname
            or _labels(server.get("labels")) != {"managed_by": "terraform", "env": env}):
        raise GuardError("provider server details do not match the listing")
    devices = server.get("storage_devices")
    devices = devices.get("storage_device") if isinstance(devices, dict) else None
    if not isinstance(devices, list) or not all(isinstance(d, dict) for d in devices):
        raise GuardError("provider server details do not match the listing")
    titles = sorted(str(d.get("storage_title")) for d in devices)
    if (titles not in ([hostname + "-root"], [hostname + "-root", hostname + "-ssh-seed"])
            or any(d.get("type") != "disk" or not isinstance(d.get("storage"), str)
                   or not UUID_RE.fullmatch(d["storage"]) for d in devices)):
        raise GuardError("a CI server has storage that the CI deploy did not create")
    return server


def select(request: Request, now: datetime) -> tuple[list[dict[str, Any]], int, int]:
    """Return (expired CI servers, fresh CI servers, servers without a CI marker)."""
    expired, fresh, foreign = [], 0, 0
    for server in list_servers(request):
        env = _ci_environment(server)
        if env is None:
            foreign += 1
            continue
        detail = _details(request, server["uuid"], server["hostname"], env)
        created = guard._authenticated_server_created(lambda path, known=detail: (200, {"server": known}),
                                                      server_uuid=server["uuid"], hostname=server["hostname"],
                                                      now=now)
        if now - created < MIN_AGE:
            fresh += 1
        else:
            expired.append({"uuid": server["uuid"], "environment": env, "state": detail.get("state"),
                            "storages": [d["storage"] for d in detail["storage_devices"]["storage_device"]]})
    return expired, fresh, foreign


def remove(request: Request, server: dict[str, Any]) -> None:
    path = "/1.3/server/" + server["uuid"]
    state = server["state"]
    if state == "started":
        status, _ = request(path + "/stop", method="POST", body={"stop_server": {"stop_type": "hard"}})
        if status != 200:
            raise GuardError("provider refused to stop the server")
    deadline = time.monotonic() + STOP_WAIT_SECONDS
    while state != "stopped":
        if time.monotonic() >= deadline:
            raise GuardError("server did not stop in time")
        time.sleep(5)
        status, payload = request(path)
        detail = payload.get("server") if status == 200 else None
        if not isinstance(detail, dict) or detail.get("uuid") != server["uuid"]:
            raise GuardError("provider server state could not be read")
        state = detail.get("state")
    status, _ = request(path + "?storages=1&backups=delete", method="DELETE")
    if status != 204:
        raise GuardError("provider refused to delete the server")
    status, _ = request(path)
    if status != 404:
        raise GuardError("provider still lists the deleted server")
    if any(request("/1.3/storage/" + storage)[0] != 404 for storage in server["storages"]):
        raise GuardError("provider still lists a disk of the deleted server")


def sweep(request: Request, *, apply: bool, now: datetime) -> tuple[dict[str, Any], bool]:
    expired, fresh, foreign = select(request, now)
    report: dict[str, Any] = {"schema_version": 1, "mode": "apply" if apply else "list",
                              "min_age_hours": MIN_AGE.total_seconds() / 3600,
                              "fresh_ci_servers": fresh, "other_servers": foreign,
                              "expired": sorted(server["environment"] for server in expired),
                              "removed": [], "failed": []}
    if apply:
        for server in sorted(expired, key=lambda item: item["environment"]):
            try:
                remove(request, server)
            except GuardError as exc:
                report["failed"].append({"environment": server["environment"], "error": str(exc)})
            else:
                report["removed"].append(server["environment"])
    return report, not report["failed"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="Remove the selected servers; without it, only list them")
    args = parser.parse_args(argv)
    try:
        request = upcloud_request(guard._provider_authorization())
        report, ok = sweep(request, apply=args.apply, now=datetime.now(timezone.utc))
    except GuardError as exc:
        print(f"::error::CI orphan sweep refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    if not args.apply and report["expired"]:
        print(f"::warning::{len(report['expired'])} leftover CI server(s) would be removed", file=sys.stderr)
    if report["removed"]:
        print(f"::warning::Removed {len(report['removed'])} leftover CI server(s)", file=sys.stderr)
    if not ok:
        print("::error::Some leftover CI servers could not be removed", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
