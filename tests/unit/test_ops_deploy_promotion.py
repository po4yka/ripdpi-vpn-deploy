"""An ops promotion template becomes the private deploy inputs bound to live state and source."""

from __future__ import annotations

import argparse
import hashlib
import json
import stat
from pathlib import Path

import ops_deploy_promotion
import pytest
import tofu_state
import yaml
from test_recovery_promotion import intent as intent  # noqa: PLC0414

STATES = {("upcloud", "p0-node"): b'{"version":4,"target":true}', ("vultr", "p2-node"): b'{"version":4,"sentinel":true}'}
DIGEST = "d" * 64


def template(intent: dict, alias: str = "node-a") -> dict:
    value = {key: item for key, item in intent.items() if key != "inputs"}
    value["target_identity"] = {**intent["target_identity"], "inventory_alias": alias}
    value["target_identity"].pop("deployable_digest")
    row = {"provider": "upcloud", "environment": "p0-node", "inventory_alias": alias, "server_id": "s-1"}
    sentinel = {"provider": "vultr", "environment": "p2-node", "inventory_alias": "node-c", "server_id": "s-3"}
    return {"provisioning": {"schema_version": 1, "target": row, "sentinel": sentinel, "cleanup_manifest": None},
            "intent": value}


def run(tmp_path: Path, document: dict, monkeypatch, states=STATES, secrets=None) -> dict:
    ops, out = tmp_path / "ops", tmp_path / "out"
    (ops / "config/deploy/node-a").mkdir(parents=True)
    (ops / "config/deploy/node-a/promotion.json").write_text(json.dumps(document))
    out.mkdir(mode=0o700)
    inventory = tmp_path / "inventory.ini"
    inventory.write_text("[vpn]\nnode-a ansible_host=192.0.2.10 ansible_port=22 ansible_user=deploy"
                         " ansible_ssh_private_key_file=/absent\nnode-c ansible_host=192.0.2.30 ansible_port=2222"
                         " ansible_user=deploy ansible_ssh_private_key_file=/absent\n")
    plain = tmp_path / "plain.yaml"
    plain.write_text(yaml.safe_dump(secrets or {}))
    monkeypatch.setattr(tofu_state, "pull", lambda provider, environment: states.get((provider, environment)))
    args = argparse.Namespace(root=str(ops), out=str(out), secrets=str(plain), sops_file="/ops/p0.sops.yaml",
                              age_key_file="/run/age.key", identity="/run/ci-key", known_hosts="/ops/known_hosts",
                              digest=DIGEST, revision="a" * 40, alias="node-a", inventory=str(inventory))
    return ops_deploy_promotion.prepare(args)


@pytest.mark.parametrize("intent", ["cloud"], indirect=True)
def test_template_is_bound_to_live_state_source_and_private_paths(intent, tmp_path, monkeypatch):
    intent["host"] = "upcloud:p0-node"
    written = run(tmp_path, template(intent), monkeypatch)

    configs = Path(written["DEPLOY_PROMOTION_CONFIG_FILE"])
    prepared = json.loads(configs.read_text())["node-a"]
    manifest = json.loads((tmp_path / "out/provisioning.json").read_text())
    assert manifest["target"]["state_sha256"] == hashlib.sha256(STATES[("upcloud", "p0-node")]).hexdigest()
    assert manifest["sentinel"]["state_sha256"] == hashlib.sha256(STATES[("vultr", "p2-node")]).hexdigest()
    assert (manifest["source_revision"], manifest["sentinel_identity"]) == ("a" * 40, "/run/ci-key")
    assert stat.S_IMODE(Path(manifest["state_directory"]).stat().st_mode) == 0o700
    assert prepared["target_identity"]["deployable_digest"] == DIGEST
    assert prepared["liveness"]["sentinels"][0]["target"]["deployable_digest"] == DIGEST
    assert prepared["inputs"]["provisioning_manifest"] == str(tmp_path / "out/provisioning.json")
    assert prepared["inputs"]["awg_key_file"] is None
    assert json.loads(Path(written["DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE"]).read_text()) == {
        "node-a": str(tmp_path / "out/baseline-failure.json")}
    assert stat.S_IMODE(configs.stat().st_mode) == 0o600
    # The sentinel block carries the sentinel host's user and port, the CI key and the pinned hosts file.
    ssh_config = Path(written["SENTINEL_SSH_CONFIG"]).read_text()
    assert prepared["liveness"]["sentinels"][0]["ssh_target"] == "sentinel@example"
    assert ssh_config.startswith("Host example\n  User sentinel\n  Port 2222\n  IdentityFile /run/ci-key\n")
    assert "  UserKnownHostsFile /ops/known_hosts\n  GlobalKnownHostsFile /dev/null\n" in ssh_config


@pytest.mark.parametrize("intent", ["cloud"], indirect=True)
def test_awg_cohort_takes_the_active_probe_client_key_from_the_secrets(intent, tmp_path, monkeypatch):
    intent.update(host="vultr:p2-node", cohort="p2-udp")
    intent["liveness"]["policies"][0]["required_profiles"] = ["p2-amneziawg", "p2-hysteria2"]
    intent["liveness"]["sentinels"][0]["awg_target"] = {"provider": "vultr", "environment": "p2-node", "instance": "awg0"}
    intent["liveness"]["expected_runtime"]["awg_toolchain"] = "a" * 64
    document = template(intent)
    document["provisioning"]["target"].update(provider="vultr", environment="p2-node")
    states = {("vultr", "p2-node"): b"{}"}
    registry = {"client_registry": {intent["client"]: {"status": "active", "awg_private_key": "probe-key"}}}

    run(tmp_path, document, monkeypatch, states=states, secrets=registry)
    key = tmp_path / "out/awg-probe.key"
    assert key.read_text() == "probe-key\n" and stat.S_IMODE(key.stat().st_mode) == 0o600

    registry["client_registry"][intent["client"]]["status"] = "revoked"
    with pytest.raises(ops_deploy_promotion.InputError, match="not active"):
        run(tmp_path / "again", document, monkeypatch, states=states, secrets=registry)


@pytest.mark.parametrize("intent", ["cloud"], indirect=True)
@pytest.mark.parametrize("fault", ["run-bound-field", "other-alias", "missing-state", "invalid-intent"])
def test_unusable_template_or_state_refuses_before_writing_inputs(intent, tmp_path, monkeypatch, fault):
    intent["host"] = "upcloud:p0-node"
    document, states = template(intent), dict(STATES)
    if fault == "run-bound-field":
        document["provisioning"]["source_revision"] = "b" * 40
    elif fault == "other-alias":
        document["provisioning"]["target"]["inventory_alias"] = "node-b"
    elif fault == "missing-state":
        states.pop(("vultr", "p2-node"))
    else:
        document["intent"]["cohort"] = "p2-udp"
    with pytest.raises(ops_deploy_promotion.InputError):
        run(tmp_path, document, monkeypatch, states=states)
    assert not (tmp_path / "out/promotion-configs.json").exists()


def test_malformed_template_names_its_file_without_a_traceback(tmp_path, capsys, monkeypatch):
    ops = tmp_path / "ops"
    (ops / "config/deploy/node-a").mkdir(parents=True)
    (ops / "config/deploy/node-a/promotion.json").write_text(json.dumps({"provisioning": {
        "schema_version": 1, "cleanup_manifest": None,
        "target": {"provider": "upcloud", "environment": "p0-node", "inventory_alias": "node-a", "server_id": "s"},
        "sentinel": {"provider": "vultr", "environment": "p2-node", "inventory_alias": "node-c", "server_id": "s"}},
        "intent": {"cohort": "p0-minimal"}}))
    (tmp_path / "out").mkdir()
    argv = ["--root", str(ops), "--out", str(tmp_path / "out"), "--secrets", "/absent", "--sops-file", "/s",
            "--age-key-file", "/k", "--identity", "/i", "--known-hosts", "/h", "--digest", DIGEST,
            "--revision", "a" * 40, "--inventory", "/absent", "node-a"]
    monkeypatch.setattr(tofu_state, "pull", lambda provider, environment: b"{}")
    assert ops_deploy_promotion.main(argv) == 1
    assert capsys.readouterr().err.strip() == "ops_deploy_promotion: config/deploy/node-a/promotion.json: malformed template"
