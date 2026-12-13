"""Offline device issuance and revocation in the ops repository's real SOPS documents."""
import json
import subprocess
from pathlib import Path

import encrypted_client_document as publisher
import ops_secrets_prepare as prepare
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
RECIPIENT = ("age1" + "qpzry9x8gf2tvdw0s3jn54khce6mua7l" * 2)[:62]
INVENTORY = """[vpn]
node-a ansible_host=192.0.2.10 ansible_user=deploy ansible_port=22 ansible_ssh_private_key_file=/k/a provider=upcloud env=prod
node-b ansible_host=192.0.2.11 ansible_user=deploy ansible_port=22 ansible_ssh_private_key_file=/k/b provider=vultr env=standby

[vpn-p0-minimal]
node-a
node-b
"""
TOKEN = "ab" * 32


@pytest.fixture
def ops(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    identity = tmp_path / "age.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    recipient = subprocess.check_output(["age-keygen", "-y", str(identity)], text=True).strip()
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(identity))
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "ops"
    (root / "config/inventories").mkdir(parents=True)
    (root / "requests").mkdir()
    (root / "config/inventories/current.ini").write_text(INVENTORY)
    sample = yaml.safe_load((ROOT / "tests/fixtures/secrets-sample.yml").read_text())
    sample["client_registry"]["phone"]["token_sha256"] = TOKEN
    sample.setdefault("subscription", {})
    for env in ("prod", "standby"):
        path = root / f"config/{env}.secrets.sops.yaml"
        path.write_bytes(subprocess.run(
            ["sops", "--encrypt", "--age", recipient, "--input-type", "json", "--output-type", "yaml", "/dev/stdin"],
            input=json.dumps(sample).encode(), check=True, capture_output=True).stdout)
        path.chmod(0o600)
    return root


def request(root, operation, parameters, name="req-one", targets=("node-a", "node-b")):
    (root / f"requests/{name}.yaml").write_text(yaml.safe_dump(
        {"schema_version": 1, "request_id": name, "operation": operation, "targets": list(targets), "parameters": parameters}))
    return name


def decrypt(root, env):
    return json.loads(publisher.run_sops(["--decrypt", "--output-type", "json", str(root / f"config/{env}.secrets.sops.yaml")]))


def run(root, name, capsys):
    code = prepare.main(["--root", str(root), "--request", name])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_issue_shares_one_identity_and_keeps_ciphertext(ops, capsys):
    before = {env: decrypt(ops, env) for env in ("prod", "standby")}
    name = request(ops, "issue-device", {"device": "new-phone", "recipient": RECIPIENT})
    code, out, err = run(ops, name, capsys)
    assert code == 0 and err == ""
    assert json.loads(out) == {"changed": ["config/prod.secrets.sops.yaml", "config/standby.secrets.sops.yaml"],
                               "aliases": ["node-a", "node-b"]}
    rows = []
    for env in ("prod", "standby"):
        text = (ops / f"config/{env}.secrets.sops.yaml").read_text()
        after = decrypt(ops, env)
        assert "ENC[" in text and all(row["uuid"] not in text for row in after["xray"]["clients"])
        rows.append([row for row in after["xray"]["clients"] if row["name"] == "new-phone"])
        assert after["client_registry"]["new-phone"]["status"] == "issued"
        assert after["client_registry"]["phone"] == before[env]["client_registry"]["phone"]
    assert len(rows[0]) == 1 and rows[0] == rows[1]
    for secret in (rows[0][0]["uuid"], rows[0][0]["short_id"]):
        assert secret not in out + err
    assert not list(ops.glob("config/*.lock"))


def test_duplicate_name_is_refused_and_ciphertext_is_unchanged(ops, capsys):
    paths = [ops / f"config/{env}.secrets.sops.yaml" for env in ("prod", "standby")]
    before = [path.read_bytes() for path in paths]
    name = request(ops, "issue-device", {"device": "phone", "recipient": RECIPIENT})
    code, out, err = run(ops, name, capsys)
    assert (code, out, err.strip()) == (1, "", "device-already-exists-in-fleet")
    assert [path.read_bytes() for path in paths] == before


def test_revoke_removes_the_device_and_records_the_token_hash(ops, capsys):
    name = request(ops, "revoke-device", {"device": "phone"})
    code, out, err = run(ops, name, capsys)
    assert code == 0 and err == ""
    assert json.loads(out)["aliases"] == ["node-a", "node-b"]
    for env in ("prod", "standby"):
        after = decrypt(ops, env)
        assert all(row["name"] != "phone" for row in after["xray"]["clients"])
        assert after["client_registry"]["phone"]["status"] == "revoked"
        assert after["subscription"]["revoked_tokens"] == [TOKEN]
        assert TOKEN not in out + err


def test_revoking_an_absent_device_is_refused(ops, capsys):
    name = request(ops, "revoke-device", {"device": "ghost"})
    assert run(ops, name, capsys)[::2] == (1, "device-not-found-in-fleet\n")


def test_rotation_is_refused_with_its_category(ops, capsys):
    paths = [ops / f"config/{env}.secrets.sops.yaml" for env in ("prod", "standby")]
    before = [path.read_bytes() for path in paths]
    name = request(ops, "rotate-credentials", {})
    assert run(ops, name, capsys) == (1, "", "rotation-needs-encrypted-delivery\n")
    assert [path.read_bytes() for path in paths] == before
