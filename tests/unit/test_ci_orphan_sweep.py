"""Leftover disposable CI server sweep against a fake UpCloud API (the only faked boundary)."""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ci_orphan_sweep", ROOT / "scripts/ci-orphan-sweep.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

# main() reads the real clock, so the fixtures are relative to it.
NOW = datetime.now(timezone.utc)
OLD = int(NOW.timestamp()) - 5 * 3600
FRESH = int(NOW.timestamp()) - 30 * 60


def server(number, hostname, labels, created, titles=None, state="started"):
    uuid = f"00000000-0000-4000-8000-{number:012x}"
    titles = [hostname + "-root", hostname + "-ssh-seed"] if titles is None else titles
    return {"uuid": uuid, "hostname": hostname, "state": state, "created": created,
            "labels": {"label": [{"key": k, "value": v} for k, v in labels.items()]},
            "storage_devices": {"storage_device": [
                {"storage": f"00000000-0000-4000-9000-{number:08x}{index:04x}", "storage_title": t, "type": "disk"}
                for index, t in enumerate(titles)]}}


def ci_server(number, env, created, **kwargs):
    return server(number, f"vpn-{env}.ci.test", {"managed_by": "terraform", "env": env}, created, **kwargs)


class FakeUpCloud:
    def __init__(self, servers, *, list_status=200, stops=True, deletes=True):
        self.servers = {s["uuid"]: s for s in servers}
        self.storages = {d["storage"] for s in servers for d in s["storage_devices"]["storage_device"]}
        self.list_status, self.stops, self.deletes = list_status, stops, deletes
        self.calls = []

    def request(self, path, *, method="GET", body=None):
        assert MODULE._allowed(method, path), (method, path)
        self.calls.append((method, path))
        if path.startswith("/1.3/server?"):
            if self.list_status != 200:
                return self.list_status, {"error": {"error_code": "INTERNAL"}}
            offset = int(path.rsplit("=", 1)[1])
            page = [{k: copy.deepcopy(v) for k, v in s.items() if k not in {"created", "storage_devices"}}
                    for s in list(self.servers.values())[offset:offset + 100]]
            return 200, {"servers": {"server": page}}
        uuid = path.split("/")[3].split("?")[0]
        if path.startswith("/1.3/storage/"):
            return (200, {"storage": {"uuid": uuid}}) if uuid in self.storages else (404, {})
        if uuid not in self.servers:
            return 404, {"error": {"error_code": "SERVER_NOT_FOUND"}}
        if method == "POST":
            self.servers[uuid]["state"] = "stopped" if self.stops else "started"
            return 200, {"server": copy.deepcopy(self.servers[uuid])}
        if method == "DELETE":
            assert self.servers[uuid]["state"] == "stopped" and body is None
            if self.deletes:
                removed = self.servers.pop(uuid)
                self.storages -= {d["storage"] for d in removed["storage_devices"]["storage_device"]}
            return 204, {}
        return 200, {"server": copy.deepcopy(self.servers[uuid])}

    def mutations(self):
        return [call for call in self.calls if call[0] != "GET"]


def other_servers():
    return [server(90, "vpn-prod-a.example", {"managed_by": "terraform", "env": "prod"}, OLD),
            server(91, "vpn-ci-staging-run1", {"managed_by": "terraform", "env": "ci-staging-run1"}, OLD,
                   titles=["vpn-ci-staging-run1-root"]),
            server(92, "unlabelled", {}, OLD, titles=["unlabelled-root"])]


def test_list_mode_selects_only_old_ci_servers_and_changes_nothing():
    fake = FakeUpCloud([ci_server(1, "ci-staging-" + "a" * 16, OLD),
                        ci_server(2, "ci-staging-" + "b" * 16, FRESH), *other_servers()])
    report, ok = MODULE.sweep(fake.request, apply=False, now=NOW)
    assert ok
    assert report["expired"] == ["ci-staging-" + "a" * 16]
    assert (report["fresh_ci_servers"], report["other_servers"], report["removed"]) == (1, 3, [])
    assert fake.mutations() == []


def test_apply_removes_old_ci_server_with_its_disks_and_keeps_every_other_server(monkeypatch):
    monkeypatch.setattr(MODULE.time, "sleep", lambda seconds: None)
    old, fresh = ci_server(1, "ci-staging-" + "a" * 16, OLD), ci_server(2, "ci-staging-" + "b" * 16, FRESH)
    fake = FakeUpCloud([old, fresh, *other_servers()])
    report, ok = MODULE.sweep(fake.request, apply=True, now=NOW)
    assert ok and report["removed"] == ["ci-staging-" + "a" * 16] and report["failed"] == []
    path = "/1.3/server/" + old["uuid"]
    assert fake.mutations() == [("POST", path + "/stop"), ("DELETE", path + "?storages=1&backups=delete")]
    assert set(fake.servers) == {fresh["uuid"], *(s["uuid"] for s in other_servers())}


def test_ci_server_on_a_later_listing_page_is_found():
    fillers = [server(100 + n, f"node-{n}.example", {}, OLD, titles=[]) for n in range(100)]
    fake = FakeUpCloud([*fillers, ci_server(1, "ci-staging-" + "c" * 16, OLD, state="stopped")])
    report, _ = MODULE.sweep(fake.request, apply=False, now=NOW)
    assert report["expired"] == ["ci-staging-" + "c" * 16]
    assert ("GET", "/1.3/server?limit=100&offset=100") in fake.calls


def _near_miss_label(servers):
    servers[0]["labels"]["label"].append({"key": "owner", "value": "someone"})


def _ci_domain_without_ci_env(servers):
    servers[0]["hostname"] = "vpn-manual.ci.test"


def _foreign_disk(servers):
    servers[0]["storage_devices"]["storage_device"].append(
        {"storage": "00000000-0000-4000-9000-00000000ffff", "storage_title": "data", "type": "disk"})


def _ci_env_outside_ci_domain(servers):
    servers[0]["hostname"] = "vpn-other.example"


def _string_creation_time(servers):
    servers[0]["created"] = "2026-11-30T07:00:00Z"


def _missing_creation_time(servers):
    del servers[0]["created"]


@pytest.mark.parametrize("damage", [_near_miss_label, _ci_domain_without_ci_env, _ci_env_outside_ci_domain,
                                    _foreign_disk, _string_creation_time, _missing_creation_time])
def test_any_ambiguous_ci_server_deletes_nothing(damage):
    servers = [ci_server(1, "ci-staging-" + "d" * 16, OLD), ci_server(2, "ci-staging-" + "e" * 16, OLD)]
    damage(servers)
    fake = FakeUpCloud(servers)
    with pytest.raises(MODULE.GuardError):
        MODULE.sweep(fake.request, apply=True, now=NOW)
    assert fake.mutations() == []


def _full_page(offset):
    return [{"uuid": f"00000000-0000-4000-8000-{offset + n:012x}", "hostname": f"node-{offset + n}.example",
             "labels": {"label": []}} for n in range(100)]


@pytest.mark.parametrize("pages", [
    lambda offset: {"servers": {}},
    lambda offset: {"servers": {"server": [{"uuid": "x"}]}},
    lambda offset: {},
    lambda offset: {"servers": {"server": _full_page(0) + _full_page(100)[:1]}},  # more than one page
    lambda offset: {"servers": {"server": _full_page(0) if offset == 0 else _full_page(0)[:1]}},  # repeated UUID
    lambda offset: {"servers": {"server": _full_page(offset)}},  # never ends within the page limit
], ids=["no-list", "bad-item", "no-wrapper", "oversized-page", "duplicate-uuid", "page-limit"])
def test_malformed_listing_deletes_nothing(pages):
    calls = []

    def request(path, **kwargs):
        calls.append(path)
        assert path.startswith("/1.3/server?"), path
        return 200, pages(int(path.rsplit("=", 1)[1]))

    with pytest.raises(MODULE.GuardError):
        MODULE.sweep(request, apply=True, now=NOW)
    assert len(calls) <= MODULE.MAX_PAGES


@pytest.mark.parametrize("fake_options,error", [
    ({"stops": False}, "server did not stop in time"),
    ({"deletes": False}, "provider still lists the deleted server"),
], ids=["never-stops", "still-listed"])
def test_unfinished_removal_is_reported_as_failed(monkeypatch, fake_options, error):
    clock = iter(range(0, 10_000, 60))
    monkeypatch.setattr(MODULE.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(MODULE.time, "monotonic", lambda: next(clock))
    fake = FakeUpCloud([ci_server(1, "ci-staging-" + "a" * 16, OLD)], **fake_options)
    report, ok = MODULE.sweep(fake.request, apply=True, now=NOW)
    assert not ok and report["removed"] == []
    assert report["failed"] == [{"environment": "ci-staging-" + "a" * 16, "error": error}]


def test_disk_left_after_server_delete_is_reported_as_failed():
    fake = FakeUpCloud([ci_server(1, "ci-staging-" + "a" * 16, OLD, state="stopped")])
    real = fake.request

    def keep_disks(path, *, method="GET", body=None):
        storages = set(fake.storages)
        result = real(path, method=method, body=body)
        if method == "DELETE":
            fake.storages = storages
        return result

    report, ok = MODULE.sweep(keep_disks, apply=True, now=NOW)
    assert not ok and report["failed"] == [{"environment": "ci-staging-" + "a" * 16,
                                            "error": "provider still lists a disk of the deleted server"}]


def test_minimum_age_outlasts_the_longest_disposable_run():
    # Age alone keeps a live run's server out of the sweep; the deploy limits must stay below it.
    job = yaml.safe_load((ROOT / ".github/workflows/ci-disposable-deploy.yml").read_text())["jobs"]["deploy"]
    longest = job["timeout-minutes"] + sum(step.get("timeout-minutes", 0) for step in job["steps"])
    assert MODULE.MIN_AGE > timedelta(minutes=longest)


def test_listing_failure_fails_the_job_and_deletes_nothing(monkeypatch, capsys):
    fake = FakeUpCloud([ci_server(1, "ci-staging-" + "a" * 16, OLD)], list_status=500)
    monkeypatch.setenv("UPCLOUD_TOKEN", "t" * 32)
    monkeypatch.setattr(MODULE, "upcloud_request", lambda authorization: fake.request)
    assert MODULE.main(["--apply"]) == 1
    assert "::error::CI orphan sweep refused" in capsys.readouterr().err
    assert fake.mutations() == []


def test_server_that_cannot_be_removed_fails_loudly(monkeypatch, capsys):
    monkeypatch.setattr(MODULE.time, "sleep", lambda seconds: None)
    old = ci_server(1, "ci-staging-" + "a" * 16, OLD, state="stopped")
    fake = FakeUpCloud([old])
    fake.request = lambda path, method="GET", body=None, real=fake.request: (
        (409, {}) if method == "DELETE" else real(path, method=method, body=body))
    monkeypatch.setenv("UPCLOUD_TOKEN", "t" * 32)
    monkeypatch.setattr(MODULE, "upcloud_request", lambda authorization: fake.request)
    assert MODULE.main(["--apply"]) == 1
    out, err = capsys.readouterr()
    assert json.loads(out)["failed"] == [{"environment": "ci-staging-" + "a" * 16,
                                          "error": "provider refused to delete the server"}]
    assert "could not be removed" in err and old["uuid"] not in out + err


@pytest.mark.parametrize("method,path", [("GET", "/1.3/account"), ("DELETE", "/1.3/storage/" + "0" * 36),
                                         ("DELETE", "/1.3/server/00000000-0000-4000-8000-000000000001"),
                                         ("GET", "/1.3/server?limit=100&offset=0&label=x")])
def test_request_outside_the_sweep_allowlist_is_refused_before_any_network_call(method, path):
    with pytest.raises(MODULE.GuardError, match="allowlist"):
        MODULE.upcloud_request("Bearer " + "t" * 32)(path, method=method)


def test_list_mode_warns_when_something_would_be_removed(monkeypatch, capsys):
    fake = FakeUpCloud([ci_server(1, "ci-staging-" + "a" * 16, OLD)])
    monkeypatch.setenv("UPCLOUD_TOKEN", "t" * 32)
    monkeypatch.setattr(MODULE, "upcloud_request", lambda authorization: fake.request)
    assert MODULE.main([]) == 0
    assert "::warning::1 leftover CI server(s) would be removed" in capsys.readouterr().err
    assert fake.mutations() == []


def _sweep_step():
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci-disposable-orphan-sweep.yml").read_text())
    [step] = [s for s in workflow["jobs"]["sweep"]["steps"] if "ci-orphan-sweep.py" in s.get("run", "")]
    return step


# (DRY_RUN as the workflow expression renders it, CI_ORPHAN_SWEEP_APPLY, deletes)
@pytest.mark.parametrize("dry_run,switch,deletes", [
    ("false", "", False),      # schedule before the owner enabled deletion
    ("false", "false", False),
    ("false", "True", False),  # only the exact value enables deletion
    ("true", "true", False),   # a dry-run dispatch never deletes
    ("false", "true", True),   # schedule, or dispatch with dry_run false, after the owner enabled it
])
def test_only_the_owner_switch_lets_the_workflow_delete(tmp_path, dry_run, switch, deletes):
    step = _sweep_step()
    assert step["env"]["APPLY_SWITCH"] == "${{ vars.CI_ORPHAN_SWEEP_APPLY }}"
    assert step["env"]["DRY_RUN"] == "${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}"
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "python3").write_text('#!/bin/sh\nprintf "%s\\n" "$*" > "$ARGS_FILE"\n')
    (stub / "python3").chmod(0o755)
    env = {"PATH": f"{stub}:/usr/bin:/bin", "ARGS_FILE": str(tmp_path / "args"),
           "UPCLOUD_TOKEN": "t" * 32, "DRY_RUN": dry_run, "APPLY_SWITCH": switch}
    result = subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert ("--apply" in (tmp_path / "args").read_text()) is deletes
