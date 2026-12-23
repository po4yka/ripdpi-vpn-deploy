"""Fleet rotation safety boundaries; external effects are isolated test doubles."""
from __future__ import annotations

import copy
import hashlib
import importlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def rotation(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("fleet_rotation")


@pytest.fixture
def plan(tmp_path):
    value = {
        "schema_version": 1, "id": "rotation-a", "min_active": 1,
        "health": {"config": "liveness.yaml", "nodes": [
            {"current": "upcloud:blue", "inventory_alias": "node-a"},
            {"current": "vultr:blue", "inventory_alias": "node-b"},
            {"current": "hetzner:spare", "inventory_alias": "node-c"},
        ]},
        "rotations": [
            {"current": "upcloud:blue", "new_env": "green", "green_sops_file": "target-a.sops.yaml",
             "migration_plan": "migration-a.json"},
            {"current": "vultr:blue", "new_env": "green", "new_zone": "zone-b", "green_sops_file": "target-b.sops.yaml",
             "migration_plan": "migration-b.json"},
        ],
    }
    path = tmp_path / "plan.yaml"
    path.write_text(yaml.safe_dump(value))
    return path


def journal_path(tmp_path):
    return tmp_path / ".fleet-state/fleet-rotate-rotation-a.json"


def run(rotation, plan, tmp_path, monkeypatch, *, answers=(True, True), **kwargs):
    calls, health = [], []
    replies = iter(answers)

    def collect(config, nodes, *, excluded=()):
        health.append(copy.deepcopy([node for node in nodes if node["inventory_alias"] not in excluded]))
        return {node["inventory_alias"] for node in nodes} - set(excluded)

    monkeypatch.setattr(rotation, "healthy_survivors", collect)
    def execute(entry, root, lock, admitted, approval=None):
        if approval is None:
            calls.append(entry)
            return "a" * 64
        assert approval == "a" * 64
        return None

    monkeypatch.setattr(rotation, "preflight_rotation", lambda *args, **kwargs: {})
    monkeypatch.setattr(rotation, "execute_rotation", execute)
    kwargs.setdefault("approve", lambda digest: digest == "a" * 64)
    result = rotation.run_plan(plan, root=tmp_path, confirm=lambda _: next(replies), **kwargs)
    return result, calls, health


def test_real_success_and_boundary_resume(rotation, plan, tmp_path, monkeypatch):
    result, calls, health = run(rotation, plan, tmp_path, monkeypatch, answers=(True, False))
    assert result == 1
    assert [entry["current"] for entry in calls] == ["upcloud:blue"]
    saved = json.loads(journal_path(tmp_path).read_text())
    assert saved["next_idx"] == 1 and saved["in_flight"] is None
    assert [[node["inventory_alias"] for node in nodes] for nodes in health] == [
        ["node-b", "node-c"], ["node-b", "node-c"], ["node-b", "node-c"], ["node-c"],
    ]
    result, calls, health = run(rotation, plan, tmp_path, monkeypatch, resume=True)
    assert result == 0
    assert [entry["current"] for entry in calls] == ["vultr:blue"]
    assert all([node["inventory_alias"] for node in nodes] == ["node-c"] for nodes in health)
    saved = json.loads(journal_path(tmp_path).read_text())
    assert saved["next_idx"] == 2 and saved["in_flight"] is None


def test_repeated_journal_key_refuses_resume(rotation, plan, tmp_path, monkeypatch):
    run(rotation, plan, tmp_path, monkeypatch, answers=(True, False))
    path = journal_path(tmp_path)
    path.write_text(path.read_text().rstrip()[:-1] + ',"next_idx":1}\n')
    original = path.read_bytes()
    monkeypatch.setattr(rotation, "healthy_survivors", lambda *_: pytest.fail("health before journal check"))
    with pytest.raises(rotation.RotationError, match="^invalid-journal$"):
        rotation.run_plan(plan, root=tmp_path, resume=True)
    assert path.read_bytes() == original


@pytest.mark.parametrize("mutation", ["order", "floor", "mapping", "config", "entry"])
def test_changed_plan_refuses_before_health(rotation, plan, tmp_path, monkeypatch, mutation):
    run(rotation, plan, tmp_path, monkeypatch, answers=(True, False))
    value = yaml.safe_load(plan.read_text())
    if mutation == "order":
        value["rotations"].reverse()
    elif mutation == "floor":
        value["health"]["nodes"].append({"current": "hetzner:extra", "inventory_alias": "node-d"})
        value["min_active"] = 2
    elif mutation == "mapping":
        value["health"]["nodes"][-1]["inventory_alias"] = "other"
    elif mutation == "config":
        value["health"]["config"] = "other.yaml"
    else:
        value["rotations"][-1]["new_env"] = "other"
    plan.write_text(yaml.safe_dump(value))
    original = journal_path(tmp_path).read_bytes()
    monkeypatch.setattr(rotation, "healthy_survivors", lambda *_: pytest.fail("health before identity"))
    with pytest.raises(rotation.RotationError, match="plan-mismatch"):
        rotation.run_plan(plan, root=tmp_path, resume=True)
    assert journal_path(tmp_path).read_bytes() == original


def test_confirmation_rechecks_health(rotation, plan, tmp_path, monkeypatch):
    results = iter(({"node-b", "node-c"}, set()))
    monkeypatch.setattr(rotation, "healthy_survivors", lambda *_, **_kwargs: next(results))
    monkeypatch.setattr(rotation, "preflight_rotation", lambda *args, **kwargs: {})
    monkeypatch.setattr(rotation, "execute_rotation", lambda *_: pytest.fail("unhealthy execution"))
    with pytest.raises(rotation.RotationError, match="survivor-floor"):
        rotation.run_plan(plan, root=tmp_path, confirm=lambda _: True)
    assert json.loads(journal_path(tmp_path).read_text())["in_flight"] is None


def test_interrupted_child_never_replays(rotation, plan, tmp_path, monkeypatch):
    monkeypatch.setattr(rotation, "healthy_survivors", lambda _config, nodes, *, excluded=(): {n["inventory_alias"] for n in nodes} - set(excluded))
    def interrupted(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr(rotation, "preflight_rotation", lambda *args, **kwargs: {})
    monkeypatch.setattr(rotation, "execute_rotation", interrupted)
    with pytest.raises(KeyboardInterrupt):
        rotation.run_plan(plan, root=tmp_path, confirm=lambda _: True)
    saved = journal_path(tmp_path).read_bytes()
    assert json.loads(saved)["in_flight"] == 0
    with pytest.raises(rotation.RotationError, match="in-flight"):
        rotation.run_plan(plan, root=tmp_path, resume=True)
    assert journal_path(tmp_path).read_bytes() == saved


def test_dry_run_has_no_state_or_health_reads(rotation, plan, tmp_path, monkeypatch):
    monkeypatch.setattr(rotation, "healthy_survivors", lambda *_: pytest.fail("health in dry-run"))
    assert rotation.run_plan(plan, root=tmp_path, dry_run=True) == 0
    assert not (tmp_path / ".fleet-state").exists()


BLOCKED_ALERT = {
    "labels": {"alertname": "FieldReportNetworkBlocked", "protocol": "xhttp", "network": "as64500", "country": "ZZ"},
    "annotations": {"stage_mix": "tls_handshake=3000 tcp_reset=1200 ",
                    "rotation_hint": "Network as64500 blocks xhttp while the sentinel sees it healthy."},
}


@pytest.mark.parametrize("document", [
    [{**BLOCKED_ALERT, "status": {"state": "active"}}, {"labels": {"alertname": "Other"}, "status": {"state": "active"}}],
    {"data": {"alerts": [{**BLOCKED_ALERT, "state": "firing"}, {**BLOCKED_ALERT, "state": "pending"}]}},
], ids=["alertmanager", "prometheus"])
def test_plan_mode_shows_block_hints_and_starts_no_rotation(rotation, plan, tmp_path, monkeypatch, capsys, document):
    hints = tmp_path / "alerts.json"
    hints.write_text(json.dumps(document))
    monkeypatch.setattr(rotation, "healthy_survivors", lambda *_: pytest.fail("health in dry-run"))
    monkeypatch.setattr(rotation, "execute_rotation", lambda *_: pytest.fail("rotation from a hint"))
    monkeypatch.setattr(rotation, "audit", lambda *_: pytest.fail("audit from a hint"))
    assert rotation.run_plan(plan, root=tmp_path, dry_run=True, hints=hints) == 0
    out = capsys.readouterr().out
    assert "blocked-network hints (advisory; nothing is rotated from them): 1\n" in out
    assert ("  hint: xhttp blocked in as64500 (ZZ); stages tls_handshake=3000 tcp_reset=1200; "
            "Network as64500 blocks xhttp while the sentinel sees it healthy.\n") in out
    assert not (tmp_path / ".fleet-state").exists()


def test_block_hints_are_refused_outside_plan_mode(rotation, plan, tmp_path, monkeypatch):
    hints = tmp_path / "alerts.json"
    hints.write_text("[]")
    monkeypatch.setattr(rotation, "execute_rotation", lambda *_: pytest.fail("rotation started"))
    with pytest.raises(rotation.RotationError, match="block-hints-require-dry-run"):
        rotation.run_plan(plan, root=tmp_path, hints=hints, confirm=lambda _: True)
    assert not (tmp_path / ".fleet-state").exists()


@pytest.mark.parametrize("stall_shape,expected", [
    ("download/silence/16k_to_20k=1200 ", "; stall shape download/silence/16k_to_20k=1200; "),
    ("none", "tcp_reset=1200; Network"),
])
def test_block_hint_prints_the_stall_shape_that_the_alert_action_names(rotation, plan, tmp_path, capsys,
                                                                       stall_shape, expected):
    alert = json.loads(json.dumps(BLOCKED_ALERT))
    alert["annotations"]["stall_shape"] = stall_shape
    hints = tmp_path / "alerts.json"
    hints.write_text(json.dumps([{**alert, "status": {"state": "active"}}]))
    assert rotation.run_plan(plan, root=tmp_path, dry_run=True, hints=hints) == 0
    out = capsys.readouterr().out
    assert expected in out and ("stall shape" in out) == (stall_shape != "none")


@pytest.mark.parametrize(("field", "value"), [("protocol", "x\x1b[2Jy"), ("stage_mix", "x\x1b[2Jy"), ("stage_mix", 5),
                                              ("stall_shape", "x\x1b[2Jy"), ("stall_shape", 5)])
def test_block_hint_fields_with_control_characters_are_not_printed(rotation, plan, tmp_path, capsys, field, value):
    alert = json.loads(json.dumps(BLOCKED_ALERT))
    (alert["labels"] if field == "protocol" else alert["annotations"])[field] = value
    hints = tmp_path / "alerts.json"
    hints.write_text(json.dumps([{**alert, "status": {"state": "active"}}]))
    assert rotation.run_plan(plan, root=tmp_path, dry_run=True, hints=hints) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out and "unprintable fields" in out


@pytest.mark.parametrize("text", ["{bad", '{"data": {}}', '{"data": []}', '{"data": "x"}', "[1]", '[{"labels": []}]'])
def test_malformed_block_hints_refuse(rotation, plan, tmp_path, text):
    hints = tmp_path / "alerts.json"
    hints.write_text(text)
    with pytest.raises(rotation.RotationError, match="block-hints-invalid"):
        rotation.run_plan(plan, root=tmp_path, dry_run=True, hints=hints)


@pytest.mark.parametrize("document", ["{}", '{"next_idx":1}', '{"schema_version":1,"next_idx":-1}', '{bad'])
def test_legacy_or_malformed_journal_preserved(rotation, plan, tmp_path, document):
    path = journal_path(tmp_path)
    path.parent.mkdir(mode=0o700)
    path.write_text(document)
    path.chmod(0o600)
    with pytest.raises(rotation.RotationError, match="^invalid-journal$"):
        rotation.run_plan(plan, root=tmp_path, resume=True)
    assert path.read_text() == document


def test_existing_progress_not_overwritten(rotation, plan, tmp_path, monkeypatch):
    run(rotation, plan, tmp_path, monkeypatch, answers=(True, False))
    previous = journal_path(tmp_path).read_bytes()
    with pytest.raises(rotation.RotationError, match="already-exists"):
        rotation.run_plan(plan, root=tmp_path)
    assert journal_path(tmp_path).read_bytes() == previous


@pytest.mark.parametrize("kind", ["journal", "lock"])
def test_symlink_refuses_without_touching_target(rotation, plan, tmp_path, kind):
    path = journal_path(tmp_path)
    path.parent.mkdir(mode=0o700)
    target = tmp_path / "unrelated"
    target.write_text("preserve")
    (path if kind == "journal" else path.with_suffix(".lock")).symlink_to(target)
    category = "invalid-journal" if kind == "journal" else "state-lock-unavailable"
    with pytest.raises(rotation.RotationError, match=f"^{category}$"):
        rotation.run_plan(plan, root=tmp_path, resume=True)
    assert target.read_text() == "preserve"


def test_concurrent_lock_refuses(rotation, plan, tmp_path):
    with rotation.Journal(tmp_path, "rotation-a"), pytest.raises(rotation.RotationError, match="lock"):
        rotation.run_plan(plan, root=tmp_path)


def test_duplicate_yaml_keys_refuse(rotation, plan, tmp_path):
    plan.write_text(plan.read_text() + "min_active: 0\n")
    with pytest.raises(rotation.RotationError):
        rotation.run_plan(plan, root=tmp_path, dry_run=True)
    assert not (tmp_path / ".fleet-state").exists()


def test_completion_write_failure_leaves_inflight(rotation, plan, tmp_path, monkeypatch):
    original = rotation.Journal.write
    def write(self, value):
        if value["next_idx"]:
            raise OSError("synthetic persistence failure")
        original(self, value)
    monkeypatch.setattr(rotation.Journal, "write", write)
    monkeypatch.setattr(rotation, "healthy_survivors", lambda _config, nodes, *, excluded=(): {n["inventory_alias"] for n in nodes} - set(excluded))
    calls = []
    def record(entry, root, lock, admitted, approval=None):
        calls.append((entry["current"], approval))
        return "a" * 64

    monkeypatch.setattr(rotation, "preflight_rotation", lambda *args, **kwargs: {})
    monkeypatch.setattr(rotation, "execute_rotation", record)
    with pytest.raises(OSError):
        rotation.run_plan(plan, root=tmp_path, confirm=lambda _: True, approve=lambda _: True)
    assert calls == [("upcloud:blue", None), ("upcloud:blue", "a" * 64)]
    assert json.loads(journal_path(tmp_path).read_text())["in_flight"] == 0


def test_state_files_are_private(rotation, plan, tmp_path, monkeypatch):
    run(rotation, plan, tmp_path, monkeypatch, answers=(False,))
    path = journal_path(tmp_path)
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.with_suffix(".lock").stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


@pytest.fixture
def liveness(rotation, tmp_path, monkeypatch):
    helper = importlib.import_module("fleet_rotation_liveness")
    live = helper.liveness_module()
    monkeypatch.setattr(helper, "liveness_module", lambda: live)
    key = tmp_path / "key"
    key.write_text("test-only-key")
    key.chmod(0o600)
    inventory = tmp_path / "inventory.ini"
    inventory.write_text("[vpn]\nnode-c provider=hetzner env=spare ansible_host=100.64.0.1 "
                         "vpn_service_address=192.0.2.9 vpn_host_address=192.0.2.8 ansible_user=deploy ansible_port=2222\n"
                         f"[vpn:vars]\nansible_ssh_private_key_file={key}\n")
    monkeypatch.setenv("FLEET_INVENTORY", str(inventory))
    target = {"inventory_alias": "node-c", "public_service_address_sha256":
              hashlib.sha256(b"192.0.2.9").hexdigest(), "deployable_digest": "f" * 64,
              "applied_at": 1_700_000_000}
    config = {"schema_version": 2, "probe_url": "https://probe.example.org/__throttle_probe", "expected_status": 200,
              "expected_runtime": {"awg": "1.0.0", "awg_toolchain": "a" * 64},
              "policies": [{"id": "udp", "required_profiles": ["p2-amneziawg"], "min_failed_vantages": 1}],
              "sentinels": [{"id": "witness", "ssh_target": "sentinel-a", "vantage": "external",
                             "policy": "udp", "target": target,
                             "awg_target": {"provider": "hetzner", "environment": "spare", "instance": "awg0"}}]}
    config_path = tmp_path / "liveness.yaml"
    config_path.write_text(yaml.safe_dump(config))
    report = {"schema_version": 2, "sentinel": "witness", "observed_at": int(time.time()),
              "control": {"verdict": "ok"}, "runtime": config["expected_runtime"],
              "provenance": {"controller_revision": "b" * 40, "runner_sha256": "c" * 64,
                             "public_profile_digest": "d" * 64, "vantage": "external",
                             "client_generation_id": "7f574d16-931e-42b4-a940-853b92f53a14"},
              "target_identity": {**target, "required_profiles": ["p2-amneziawg"],
                                  "source_revision": "b" * 40, "runner_sha256": "c" * 64,
                                  "public_profile_digest": "d" * 64},
              "profiles": [{"profile": "p2-amneziawg", "verdict": "ok", "payload_transport": "tcp-https",
                            "target_address_family": "dualstack", "dns_through_tunnel": True,
                            "authenticated_handshake": True, "fresh_handshake": True,
                            "family_results": {family: {"verdict": "ok", "payload_transport": "tcp-https"}
                                               for family in ("ipv4", "ipv6")}}]}
    monkeypatch.setattr(live, "pull_report", lambda *_: ("witness", json.dumps(report), ""))
    return helper, live, config_path, config, report, [{"current": "hetzner:spare", "inventory_alias": "node-c"}]


@pytest.mark.parametrize("ipv4_only,reason,ipv4,expected", [
    (True, "policy_refused", "ok", {"node-c"}),
    (False, "policy_refused", "ok", set()),
    (True, "timeout", "ok", set()),
    (True, "policy_refused", "throttled", set()),
])
def test_survivor_requires_policy_authorized_ipv6_refusal(liveness, ipv4_only, reason, ipv4, expected):
    helper, _live, path, config, report, nodes = liveness
    if ipv4_only:
        config["policies"][0]["awg_ipv6"] = "ipv4-only"
        path.write_text(yaml.safe_dump(config))
    profile = report["profiles"][0]
    profile.update(verdict="blocked", error_kind="policy_refused")
    profile["family_results"]["ipv4"]["verdict"] = ipv4
    profile["family_results"]["ipv6"].update(verdict="blocked", error_kind=reason)
    assert helper.healthy_survivors(path, nodes) == expected


def test_udp_only_survivor_uses_canonical_authenticated_evidence(liveness):
    helper, _live, path, _config, _report, nodes = liveness
    assert helper.healthy_survivors(path, nodes) == {"node-c"}


@pytest.mark.parametrize("mutation", ["stale", "future", "wrong-target", "runtime", "auth", "dns",
                                     "handshake", "control", "degraded", "family", "missing-profile"])
def test_canonical_invalid_or_degraded_reports_do_not_count(liveness, mutation):
    helper, _live, path, _config, report, nodes = liveness
    profile = report["profiles"][0]
    if mutation == "stale":
        report["observed_at"] -= 1000
    elif mutation == "future":
        report["observed_at"] += 1000
    elif mutation == "wrong-target":
        report["target_identity"]["deployable_digest"] = "0" * 64
    elif mutation == "runtime":
        report["runtime"]["awg"] = "0.0.1"
    elif mutation == "auth":
        profile["authenticated_handshake"] = False
    elif mutation == "dns":
        profile["dns_through_tunnel"] = False
    elif mutation == "handshake":
        profile["fresh_handshake"] = False
    elif mutation == "control":
        report["control"]["verdict"] = "unknown"
    elif mutation == "degraded":
        profile["verdict"] = "throttled"
    elif mutation == "family":
        profile["family_results"]["ipv6"]["verdict"] = "throttled"
    else:
        report["profiles"] = []
    assert helper.healthy_survivors(path, nodes) == set()


def test_wrong_public_target_refuses_before_probe(rotation, liveness, monkeypatch):
    helper, live, path, config, _report, nodes = liveness
    config["sentinels"][0]["target"]["public_service_address_sha256"] = "0" * 64
    path.write_text(yaml.safe_dump(config))
    monkeypatch.setattr(live, "pull_report", lambda *_: pytest.fail("unbound probe"))
    with pytest.raises(rotation.RotationError, match="public-target"):
        helper.healthy_survivors(path, nodes)


def test_wrong_alias_refuses_before_probe(rotation, liveness, monkeypatch):
    helper, live, path, _config, _report, nodes = liveness
    nodes[0]["inventory_alias"] = "other"
    monkeypatch.setattr(live, "pull_report", lambda *_: pytest.fail("unbound probe"))
    with pytest.raises(rotation.RotationError, match="inventory-binding"):
        helper.healthy_survivors(path, nodes)


def test_missing_witness_is_not_a_positive(rotation, liveness, monkeypatch):
    helper, live, path, _config, _report, nodes = liveness
    monkeypatch.setattr(live, "pull_report", lambda *_: ("witness", "", "unavailable"))
    assert helper.healthy_survivors(path, nodes) == set()


def test_new_live_generation_is_revalidated_not_frozen(liveness):
    helper, _live, path, config, report, nodes = liveness
    assert helper.healthy_survivors(path, nodes) == {"node-c"}
    config["sentinels"][0]["target"]["deployable_digest"] = "e" * 64
    report["target_identity"]["deployable_digest"] = "e" * 64
    path.write_text(yaml.safe_dump(config))
    assert helper.healthy_survivors(path, nodes) == {"node-c"}


def test_actual_directory_sync_failure_fences_resume(rotation, plan, tmp_path, monkeypatch):
    with rotation.Journal(tmp_path, "rotation-a") as journal:
        state = rotation.initial_state(rotation.load_plan(plan))
        journal.write(state)
        state["in_flight"] = 0
        journal.write(state)
        previous = journal.path.read_bytes()
        calls = 0
        original = journal.sync_directory
        def failing_sync():
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("synthetic directory sync failure after replace")
            original()
        monkeypatch.setattr(journal, "sync_directory", failing_sync)
        state.update(next_idx=1, completed=rotation.load_plan(plan)["rotations"][:1], in_flight=None)
        with pytest.raises(OSError):
            journal.write(state)
        assert journal.pending_path.read_bytes() == previous
    with pytest.raises(rotation.RotationError, match="publication-uncertain"):
        rotation.run_plan(plan, root=tmp_path, resume=True)


def test_execute_real_child_forces_real_mode_and_propagates_failure(rotation, tmp_path, monkeypatch):
    script = tmp_path / "scripts/blue-green.sh"
    script.parent.mkdir()
    output = tmp_path / "execution.json"
    script.write_text("#!/usr/bin/env python3\nimport json,os,sys\n"
                      "if sys.argv[1] == '--fleet-review-fd': os.write(int(sys.argv[2]), b'a'*64)\n"
                      f"open({str(output)!r},'w').write(json.dumps({{k:os.environ[k] for k in "
                      "['PROVIDER','ENV','BLUE_ENV','GREEN_ENV','GREEN_ZONE','DRY_RUN','SOPS_FILE','GREEN_SOPS_FILE','BLUE_COHORT','GREEN_COHORT','DEVICE_MIGRATION_PLAN','DEVICE_MIGRATION_APPROVAL']}))\n")
    script.chmod(0o700)
    monkeypatch.setenv("DRY_RUN", "1")
    from test_blue_green_lifecycle import migration_inputs
    inputs = migration_inputs(tmp_path, tmp_path, tmp_path / "source.sops.yaml", blue="blue")
    entry = {"current": "upcloud:blue", "new_env": "green", "green_sops_file": inputs["GREEN_SOPS_FILE"],
             "migration_plan": inputs["DEVICE_MIGRATION_PLAN"]}
    with rotation.Journal(tmp_path, "rotation-a") as journal:
        monkeypatch.setenv("DEVICE_MIGRATION_APPROVAL", "e" * 64)
        admitted = rotation.migration_inputs(entry, tmp_path, "node-prod")
        review = rotation.execute_rotation(entry, tmp_path, journal.lock, admitted)
        assert review == "a" * 64
        assert json.loads(output.read_text())["DEVICE_MIGRATION_APPROVAL"] == ""
        rotation.execute_rotation(entry, tmp_path, journal.lock, admitted, review)
        assert json.loads(output.read_text()) == {"PROVIDER": "upcloud", "ENV": "blue", "BLUE_ENV": "blue",
                                                 "GREEN_ENV": "green", "GREEN_ZONE": "", "DRY_RUN": "0",
                                                 "SOPS_FILE": str(tmp_path / "source.sops.yaml"), "BLUE_COHORT": "device-full",
                                                 "GREEN_COHORT": "device-full-tailnet", **inputs}
        script.write_text("#!/bin/sh\nexit 9\n")
        with pytest.raises(rotation.RotationError, match="rotation-failed"):
            rotation.execute_rotation(entry, tmp_path, journal.lock, admitted)
        migration = Path(entry["migration_plan"])
        revised = json.loads(migration.read_text())
        revised["publication"]["directory"] = "/var/lib/other"
        migration.write_text(json.dumps(revised))
        with pytest.raises(rotation.RotationError, match="migration-plan-changed"):
            rotation.execute_rotation(entry, tmp_path, journal.lock, admitted)


def test_audit_occurs_only_after_durable_success(rotation, plan, tmp_path, monkeypatch):
    events = []
    def audit(root, action, _plan, entry=None):
        state = json.loads(journal_path(root).read_text())
        assert state["in_flight"] is None and state["next_idx"] > 0
        events.append(action)
    monkeypatch.setattr(rotation, "audit", audit)
    assert run(rotation, plan, tmp_path, monkeypatch)[0] == 0
    assert events == ["fleet-rotate-step", "fleet-rotate-step", "fleet-rotate-complete"]


def test_source_cannot_masquerade_as_survivor(rotation, liveness, monkeypatch):
    helper, live, path, _config, _report, nodes = liveness
    inventory = Path(os.environ["FLEET_INVENTORY"])
    inventory.write_text(inventory.read_text().replace("[vpn]\n", "[vpn]\n"
                         "node-a provider=upcloud env=blue ansible_host=100.64.0.2 "
                         "vpn_service_address=192.0.2.9 vpn_host_address=192.0.2.9 ansible_user=deploy ansible_port=2223\n"))
    nodes.insert(0, {"current": "upcloud:blue", "inventory_alias": "node-a"})
    monkeypatch.setattr(live, "pull_report", lambda *_: pytest.fail("aliased survivor probe"))
    with pytest.raises(rotation.RotationError, match="distinct-targets"):
        helper.healthy_survivors(path, nodes, excluded=("node-a",))


def cli_fixture(tmp_path, plan, liveness):
    _helper, _live, _path, _config, report, _nodes = liveness
    inventory = Path(os.environ["FLEET_INVENTORY"])
    inventory.write_text(inventory.read_text().replace("[vpn]\n", "[vpn]\n"
                         "node-a provider=upcloud env=blue ansible_host=192.0.2.1 "
                         "ansible_user=deploy ansible_port=2223\n"))
    value = yaml.safe_load(plan.read_text())
    value["health"]["nodes"] = [value["health"]["nodes"][0], value["health"]["nodes"][2]]
    value["rotations"] = value["rotations"][:1]
    from test_blue_green_lifecycle import migration_inputs
    inputs = migration_inputs(tmp_path, tmp_path, tmp_path / "source.sops.yaml", blue="blue", blue_alias="node-a")
    generated = tmp_path / "ansible/inventory/generated.ini"
    generated.write_text("[vpn]\n"
                         "node-a provider=upcloud env=blue ansible_host=192.0.2.1 ansible_user=deploy ansible_port=2223 "
                         f"vpn_instance_sha256={'a' * 64}\n"
                         "node-green provider=upcloud env=green ansible_host=192.0.2.2 ansible_user=deploy ansible_port=2223 "
                         f"vpn_instance_sha256={'b' * 64}\n"
                         "publisher provider=vultr env=publisher ansible_host=192.0.2.3 ansible_user=deploy ansible_port=22\n"
                         "[vpn-device-full]\nnode-a\n[vpn-device-full-tailnet]\nnode-green\n"
                         f"[vpn:vars]\nansible_ssh_private_key_file={tmp_path / 'key'}\nansible_python_interpreter=/usr/bin/python3\n")
    value["rotations"][0].update(green_sops_file=inputs["GREEN_SOPS_FILE"],
                                  migration_plan=inputs["DEVICE_MIGRATION_PLAN"])
    plan.write_text(yaml.safe_dump(value))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    ssh = bindir / "ssh"
    ssh.write_text(f"#!{sys.executable}\nimport json\nprint({json.dumps(report)!r})\n")
    ssh.chmod(0o700)
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "check-verified-source.py").write_text("")
    provider = scripts / "terraform-env.sh"
    provider.write_text("#!/bin/sh\n"
                        'test "$PROVIDER" = upcloud && test "$*" = "output -raw server_instance_sha256" || exit 1\n'
                        'case "$ENV" in\n'
                        f'  blue) echo {"a" * 64} ;;\n'
                        f'  green) echo {"b" * 64} ;;\n'
                        '  *) exit 1 ;;\nesac\n')
    provider.chmod(0o700)
    audit = scripts / "audit-log.sh"
    audit.write_text("#!/bin/sh\nexit 0\n")
    audit.chmod(0o700)
    child = scripts / "blue-green.sh"
    program = (f"import sys; from pathlib import Path; sys.path.insert(0,{str(ROOT / 'scripts')!r}); "
               f"import fleet_rotation as f; f.ROOT=Path({str(tmp_path)!r}); "
               f"sys.exit(f.main(['--plan',{str(plan)!r}]))")
    environment = {**os.environ, "PATH": str(bindir) + os.pathsep + os.environ["PATH"],
                   "ANSIBLE_SSH_PRIVATE_KEY_FILE": str(tmp_path / "key")}
    return child, program, environment


def test_cli_positive_execution_preserves_child_prompts_and_journal(plan, liveness, tmp_path):
    child, program, environment = cli_fixture(tmp_path, plan, liveness)
    outcome = tmp_path / "child-answer"
    child.write_text(f"#!{sys.executable}\nimport os,sys\n"
                     "if sys.argv[1] == '--fleet-review-fd': os.write(int(sys.argv[2]), b'a'*64); sys.exit(0)\n"
                     "assert os.environ['DEVICE_MIGRATION_APPROVAL'] == 'a'*64\n"
                     f"open({str(outcome)!r}, 'w').write(input())\n")
    child.chmod(0o700)
    result = subprocess.run([sys.executable, "-c", program], input="yes\n" + "a" * 64 + "\nchild-confirmation\n",
                            text=True, capture_output=True, env=environment, timeout=15, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert outcome.read_text() == "child-confirmation"
    state = json.loads(journal_path(tmp_path).read_text())
    assert state["next_idx"] == 1 and state["in_flight"] is None


def test_cli_signal_retains_inflight_and_reaps_child(plan, liveness, tmp_path):
    child, program, environment = cli_fixture(tmp_path, plan, liveness)
    child_pid = tmp_path / "child-pid"
    child.write_text(f"#!{sys.executable}\nimport os,time\n"
                     f"open({str(child_pid)!r}+'.tmp','w').write(str(os.getpid()))\n"
                     f"os.replace({str(child_pid)!r}+'.tmp',{str(child_pid)!r})\ntime.sleep(60)\n")
    child.chmod(0o700)
    process = subprocess.Popen([sys.executable, "-c", program], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=environment)
    try:
        process.stdin.write("yes\n")
        process.stdin.flush()
        deadline = time.monotonic() + 10
        while not child_pid.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert child_pid.exists(), process.poll()
        process.send_signal(signal.SIGTERM)
        stdout, stderr = process.communicate(timeout=10)
        assert process.returncode == 128 + signal.SIGTERM, stdout + stderr
        assert json.loads(journal_path(tmp_path).read_text())["in_flight"] == 0
        with pytest.raises(ProcessLookupError):
            os.kill(int(child_pid.read_text()), 0)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_canonical_optional_awg_variants_can_be_null(liveness):
    helper, _live, path, _config, report, nodes = liveness
    report["profiles"][0]["variants"] = None
    assert helper.healthy_survivors(path, nodes) == {"node-c"}

@pytest.mark.parametrize(("minimum", "step"), [(3, 1), (2, 2)])
@pytest.mark.parametrize("dry_run", [False, True])
def test_survivor_shortfall_refuses_before_health_or_state(rotation, plan, tmp_path, monkeypatch, minimum, step, dry_run):
    value = yaml.safe_load(plan.read_text())
    value["min_active"] = minimum
    plan.write_text(yaml.safe_dump(value))
    monkeypatch.setattr(rotation, "healthy_survivors", lambda *_: pytest.fail("capacity check must run first"))
    with pytest.raises(rotation.RotationError, match=f"insufficient-survivor-capacity step={step} maximum={3-step}"):
        rotation.run_plan(plan, root=tmp_path, dry_run=dry_run)
    assert not (tmp_path / ".fleet-state").exists()


def test_documented_plan_is_accepted_by_dry_run(rotation, plan, tmp_path, capsys):
    guide = (ROOT / "docs/reference/protocol-liveness.md").read_text()
    plan.write_text(guide.split("## Fleet status and coordinated rotation")[1].split("```yaml")[1].split("```")[0])
    assert rotation.run_plan(plan, root=tmp_path, dry_run=True) == 0
    assert "max_survivors=1" in capsys.readouterr().out


def test_plan_cannot_preapprove_a_future_migration(rotation, plan):
    value = yaml.safe_load(plan.read_text())
    value["rotations"][0]["migration_approval"] = "f" * 64
    plan.write_text(yaml.safe_dump(value))
    with pytest.raises(rotation.RotationError, match="invalid-plan"):
        rotation.load_plan(plan)


def test_review_pause_resumes_only_migration_and_rechecks_health(rotation, plan, tmp_path, monkeypatch):
    result, calls, _ = run(rotation, plan, tmp_path, monkeypatch, approve=lambda _: False)
    assert result == 1 and len(calls) == 1
    path = journal_path(tmp_path)
    state = json.loads(path.read_text())
    assert state["in_flight"] is None and state["migration_review"] == "a" * 64 and state["next_idx"] == 0
    fresh = iter([{"node-c"}, set()])
    monkeypatch.setattr(rotation, "healthy_survivors", lambda *args, **kwargs: next(fresh))
    with pytest.raises(rotation.RotationError, match="survivor-floor"):
        rotation.run_plan(plan, root=tmp_path, resume=True, approve=lambda _: True)
    assert json.loads(path.read_text()) == state
    migrations = []

    def migrate(entry, root, lock, admitted, approval):
        assert json.loads(path.read_text())["in_flight"] == 0
        migrations.append((entry["current"], approval))

    monkeypatch.setattr(rotation, "execute_rotation", migrate)
    monkeypatch.setattr(rotation, "healthy_survivors", lambda *args, **kwargs: {"node-c"})
    assert rotation.run_plan(plan, root=tmp_path, resume=True, approve=lambda _: True, confirm=lambda _: False) == 1
    assert migrations == [("upcloud:blue", "a" * 64)]
    assert json.loads(path.read_text())["next_idx"] == 1


@pytest.mark.parametrize("fault", ["missing-output", "generation-changed", "missing-inventory-id", "wrong-alias",
                                   "target-symlink", "plan-symlink", "inventory-symlink"])
def test_rotation_identity_refusal_precedes_flight_and_provisioning(plan, liveness, tmp_path, fault):
    child, program, environment = cli_fixture(tmp_path, plan, liveness)
    marker = tmp_path / "unexpected-child"
    child.write_text(f"#!/bin/sh\ntouch '{marker}'\n")
    child.chmod(0o700)
    inventory = tmp_path / "ansible/inventory/generated.ini"
    if fault == "missing-output":
        (tmp_path / "scripts/terraform-env.sh").write_text("#!/bin/sh\nexit 1\n")
    if fault == "generation-changed":
        inventory.write_text(inventory.read_text().replace("a" * 64, "c" * 64))
    if fault == "missing-inventory-id":
        inventory.write_text(inventory.read_text().replace("vpn_instance_sha256=" + "a" * 64, ""))
    if fault == "wrong-alias":
        migration = tmp_path / "migration.json"
        migration.write_text(migration.read_text().replace("node-a", "old-node"))
    if fault.endswith("-symlink"):
        target = {"target-symlink": tmp_path / "target.sops.yaml", "plan-symlink": tmp_path / "migration.json",
                  "inventory-symlink": inventory}[fault]
        target.rename(tmp_path / "other")
        target.symlink_to(tmp_path / "other")
    result = subprocess.run([sys.executable, "-c", program], input="yes\n", text=True, capture_output=True,
                            env=environment, timeout=15)
    assert result.returncode == 1 and "migration-" in result.stderr, result.stderr
    assert not marker.exists()
    saved = json.loads(journal_path(tmp_path).read_text())
    assert saved["in_flight"] is None and saved["next_idx"] == 0 and saved["migration_review"] is None


def test_unverified_source_stops_before_a_rotation_is_in_flight(plan, liveness, tmp_path):
    child, program, environment = cli_fixture(tmp_path, plan, liveness)
    marker = tmp_path / "unexpected-child"
    child.write_text(f"#!/bin/sh\ntouch '{marker}'\n")
    (tmp_path / "scripts/check-verified-source.py").write_text(
        "import os\nraise SystemExit(os.environ['VERIFIED_SOURCE_ENV'] == 'blue green')\n")
    result = subprocess.run([sys.executable, "-c", program], input="yes\n", text=True, capture_output=True,
                            env=environment, timeout=60)
    assert result.returncode == 1 and "source-not-verified" in result.stderr, result.stderr
    assert not marker.exists()
    assert json.loads(journal_path(tmp_path).read_text())["in_flight"] is None


def test_rotation_parent_alias_resolves_but_resumed_target_replacement_is_refused(plan, liveness, tmp_path):
    child, program, environment = cli_fixture(tmp_path, plan, liveness)
    alias = tmp_path / "operator"
    alias.symlink_to(tmp_path, target_is_directory=True)
    contents = yaml.safe_load(plan.read_text())
    contents["rotations"][0]["green_sops_file"] = str(alias / "target.sops.yaml")
    plan.write_text(yaml.safe_dump(contents))
    marker = tmp_path / "launches"
    child.write_text(f"#!{sys.executable}\nimport os,sys\n"
                     f"open({str(marker)!r},'a').write(sys.argv[1]+'\\n')\n"
                     "if sys.argv[1] == '--fleet-review-fd': os.write(int(sys.argv[2]), b'a'*64)\n")
    child.chmod(0o700)
    result = subprocess.run([sys.executable, "-c", program], input="yes\n\n", text=True, capture_output=True,
                            env=environment, timeout=15)
    assert result.returncode == 1 and "green provisioned" in result.stdout, result.stderr
    before = journal_path(tmp_path).read_bytes()
    provider = tmp_path / "scripts/terraform-env.sh"
    provider.write_text(provider.read_text().replace("b" * 64, "c" * 64))
    resumed = program.replace("['--plan'", "['--resume','--plan'")
    result = subprocess.run([sys.executable, "-c", resumed], input="a" * 64 + "\n", text=True, capture_output=True,
                            env=environment, timeout=15)
    assert result.returncode == 1 and "migration-instance-or-inventory-mismatch" in result.stderr
    assert journal_path(tmp_path).read_bytes() == before
    assert marker.read_text().splitlines() == ["--fleet-review-fd"]
