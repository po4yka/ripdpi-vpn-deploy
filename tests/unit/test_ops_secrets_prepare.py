"""Offline device issuance and revocation in the ops repository's real SOPS documents."""
import json
import os
import subprocess
import sys
from pathlib import Path

import encrypted_client_document as publisher
import ops_secrets_prepare as prepare
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
INVALID_RECIPIENT = ("age1" + "qpzry9x8gf2tvdw0s3jn54khce6mua7l" * 2)[:62]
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


def recipient(root):
    return subprocess.check_output(["age-keygen", "-y", str(root.parent / "age.key")], text=True).strip()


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
    name = request(ops, "issue-device", {"device": "new-phone", "recipient": recipient(ops)})
    code, out, err = run(ops, name, capsys)
    assert code == 0 and err == ""
    assert json.loads(out) == {"changed": ["config/prod.secrets.sops.yaml", "config/standby.secrets.sops.yaml",
                                           "config/device-generation", f"requests/{prepare.prepared_id('req-one')}.yaml"],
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
    name = request(ops, "issue-device", {"device": "phone", "recipient": recipient(ops)})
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


def rewrite(root, mutate):
    for env in ("prod", "standby"):
        publisher.operate(root / f"config/{env}.secrets.sops.yaml", lambda doc: (mutate(doc) or doc, {}))


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.email=t@example.com", "-c", "user.name=t",
                           "-c", "maintenance.auto=false", *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize("name", ["req-one", "issue-a-phone-with-a-36-char-request"])
def test_prepared_tree_passes_the_ops_pull_request_rule(ops, capsys, name):
    git(ops, "init", "-q", "-b", "main")
    git(ops, "add", "-A")
    git(ops, "commit", "-q", "-m", "base")
    request(ops, "issue-device", {"device": "new-phone", "recipient": recipient(ops)}, name=name)
    git(ops, "add", "requests")
    git(ops, "commit", "-q", "-m", "request")
    base = git(ops, "rev-parse", "HEAD")
    assert run(ops, name, capsys)[0] == 0
    git(ops, "add", "-A")
    git(ops, "commit", "-q", "-m", "prepared")
    head = git(ops, "rev-parse", "HEAD")
    done = subprocess.run([sys.executable, str(ROOT / "scripts/validate-ops-request.py"), "--root", str(ops), "--pr", base, head],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout
    full = subprocess.run([sys.executable, str(ROOT / "scripts/validate-ops-request.py"), "--root", str(ops)],
                          capture_output=True, text=True, check=False)
    assert full.returncode == 0, full.stdout
    prepared = yaml.safe_load((ops / f"requests/{prepare.prepared_id(name)}.yaml").read_text())
    assert prepared["operation"] == "none" and prepared["targets"] == []


def test_xray_cohorts_are_required_and_passed_through(ops, capsys):
    rewrite(ops, lambda doc: doc["xray"].update(cohorts=[{"name": "edge", "port": 8443, "flow_mode": "vision", "clients": []}]))
    name = request(ops, "issue-device", {"device": "new-phone", "recipient": recipient(ops)})
    assert run(ops, name, capsys)[::2] == (1, "explicit-device-xray-cohorts-required\n")
    request(ops, "issue-device", {"device": "new-phone", "recipient": recipient(ops), "xray_cohorts": ["edge"]}, name="req-two")
    assert run(ops, "req-two", capsys)[::2] == (0, "")
    for env in ("prod", "standby"):
        assert decrypt(ops, env)["xray"]["cohorts"][0]["clients"] == ["new-phone"]


def test_awg_instance_reaches_the_issue_call(ops, capsys, monkeypatch):
    seen = {}
    original = prepare.credentials.issue

    def spy(documents, nodes, *args, **kwargs):
        seen.update({key: node["awg_instance"] for key, node in nodes.items()})
        return original(documents, nodes, *args, **kwargs)

    monkeypatch.setattr(prepare.credentials, "issue", spy)
    name = request(ops, "issue-device", {"device": "new-phone", "recipient": recipient(ops), "awg_instance": "awg0"})
    assert run(ops, name, capsys)[0] == 0
    assert seen == {"upcloud:prod": "awg0", "vultr:standby": "awg0"}


def test_revoke_must_cover_every_registry_host(ops, capsys):
    rewrite(ops, lambda doc: doc["client_registry"]["phone"].update(hosts=["upcloud:prod", "vultr:standby", "hetzner:other"]))
    before = (ops / "config/prod.secrets.sops.yaml").read_bytes()
    name = request(ops, "revoke-device", {"device": "phone"})
    assert run(ops, name, capsys)[::2] == (1, "revoke-targets-must-cover-device-hosts\n")
    assert (ops / "config/prod.secrets.sops.yaml").read_bytes() == before


def test_unfinished_device_operation_blocks_preparation(ops, capsys):
    rewrite(ops, lambda doc: doc.update(device_operations={"op-1": {"phase": "published"}}))
    name = request(ops, "issue-device", {"device": "new-phone", "recipient": recipient(ops)})
    assert run(ops, name, capsys)[::2] == (1, "device-operation-in-progress\n")


def test_unexpected_failure_prints_no_message(ops, capsys, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("secret-looking-text")

    monkeypatch.setattr(prepare, "decrypt", boom)
    name = request(ops, "revoke-device", {"device": "phone"})
    assert run(ops, name, capsys) == (1, "", "ops_secrets_prepare: refused\n")


def test_disjoint_issue_and_partial_revocation_cannot_hide_another_authority(ops, capsys):
    parameters = {"device": "new-phone", "recipient": recipient(ops)}
    request(ops, "issue-device", parameters, "first-issue", ("node-a",))
    unchanged = ops / "config/standby.secrets.sops.yaml"
    unchanged.chmod(0o644)
    before = unchanged.read_bytes()
    assert run(ops, "first-issue", capsys)[::2] == (0, "")
    assert unchanged.read_bytes() == before and unchanged.stat().st_mode & 0o777 == 0o644
    request(ops, "issue-device", parameters, "second-issue", ("node-b",))
    assert run(ops, "second-issue", capsys) == (1, "", "device-already-exists-in-fleet\n")
    request(ops, "revoke-device", {"device": "phone"}, "revoke-one", ("node-a",))
    assert run(ops, "revoke-one", capsys) == (1, "", "revoke-targets-must-cover-device-hosts\n")
    unchanged.unlink()
    request(ops, "issue-device", {**parameters, "device": "another"}, "blind-issue", ("node-a",))
    assert run(ops, "blind-issue", capsys) == (1, "", "secrets-file-missing\n")


def test_invalid_recipient_blocked_before_preparation(ops, capsys):
    paths = list((ops / "config").glob("*.secrets.sops.yaml"))
    before = [path.read_bytes() for path in paths]
    name = request(ops, "issue-device", {"device": "new-phone", "recipient": INVALID_RECIPIENT})
    assert run(ops, name, capsys) == (1, "", "invalid-request\n")
    assert [path.read_bytes() for path in paths] == before
    assert not (ops / "config/device-generation").exists()


def test_busy_foreign_lock_survives_and_prevents_writes(ops, capsys):
    import fcntl

    path = ops / "config/standby.secrets.sops.yaml.new-client.lock"
    path.touch(mode=0o600)
    with path.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        name = request(ops, "revoke-device", {"device": "phone"})
        assert run(ops, name, capsys) == (1, "", "device-authority-busy\n")
        assert path.stat().st_ino == os.fstat(lock.fileno()).st_ino
    assert decrypt(ops, "prod")["client_registry"]["phone"]["status"] == "delivered"
    assert run(ops, name, capsys)[0] == 0
    assert path.is_file()


def test_concurrent_change_of_revoked_tokens_is_preserved(ops, capsys, monkeypatch):
    import shutil

    source = ops / "config/standby.secrets.sops.yaml"
    original = (ops / "config/prod.secrets.sops.yaml").read_bytes()
    concurrent = ops.parent / "concurrent.yaml"
    shutil.copy2(source, concurrent)

    def append_token(document):
        document["subscription"]["revoked_tokens"] = ["cd" * 32]
        return document, {}

    publisher.operate(concurrent, append_token)
    publish = prepare.publish

    def interleave(*args):
        concurrent.replace(source)
        publish(*args)

    monkeypatch.setattr(prepare, "publish", interleave)
    name = request(ops, "revoke-device", {"device": "phone"})
    assert run(ops, name, capsys) == (1, "", "device-authority-changed\n")
    assert decrypt(ops, "standby")["subscription"]["revoked_tokens"] == ["cd" * 32]
    assert (ops / "config/prod.secrets.sops.yaml").read_bytes() == original


@pytest.mark.parametrize("fault", ["standby.secrets.sops.yaml", "device-generation", "prepared"])
def test_batch_publication_failure_restores_all_authorities(ops, capsys, monkeypatch, fault):
    paths = list((ops / "config").glob("*.secrets.sops.yaml"))
    before = [path.read_bytes() for path in paths]
    name = request(ops, "revoke-device", {"device": "phone"})
    prepared = ops / f"requests/{prepare.prepared_id(name)}.yaml"
    target = prepared if fault == "prepared" else ops / "config" / fault
    replace = os.replace

    def fail_publication(source, destination, **kwargs):
        if destination == target:
            raise OSError("publication failed")
        return replace(source, destination, **kwargs)

    monkeypatch.setattr(os, "replace", fail_publication)
    assert run(ops, name, capsys) == (1, "", "refused\n")
    assert [path.read_bytes() for path in paths] == before
    assert not prepared.exists() and not (ops / "config/device-generation").exists()
    assert not (ops / "config/.device-transaction").exists()


def test_interrupted_transaction_requires_recovery(ops, capsys):
    work = ops / "config/.device-transaction"
    work.mkdir(mode=0o700)
    name = request(ops, "revoke-device", {"device": "phone"})
    assert run(ops, name, capsys) == (1, "", "device-transaction-recovery-required\n")
    assert work.is_dir()


@pytest.mark.parametrize("first", [True, False])
def test_concurrent_prepared_branches_conflict_on_generation(ops, capsys, first):
    import shutil

    if not first:
        request(ops, "issue-device", {"device": "earlier", "recipient": recipient(ops)}, "prior")
        assert run(ops, "prior", capsys)[0] == 0
    for suffix in ("a", "b"):
        request(ops, "issue-device", {"device": "new-phone", "recipient": recipient(ops)}, f"issue-{suffix}", (f"node-{suffix}",))
    git(ops, "init", "-q", "-b", "main")
    git(ops, "add", "-A")
    git(ops, "commit", "-q", "-m", "base")
    other = ops.parent / "other"
    shutil.copytree(ops, other)
    for checkout, suffix in ((ops, "a"), (other, "b")):
        assert run(checkout, f"issue-{suffix}", capsys)[::2] == (0, "")
        git(checkout, "add", "-A")
        git(checkout, "commit", "-q", "-m", f"prepared {suffix}")
    git(ops, "fetch", "-q", str(other), "main")
    merge = subprocess.run(["git", "-C", str(ops), "merge-tree", "--write-tree", "HEAD", "FETCH_HEAD"],
                           capture_output=True, text=True, check=False)
    assert merge.returncode == 1 and "config/device-generation" in merge.stdout


@pytest.mark.parametrize("tamper", ["remove", "invalid", "unrelated"])
def test_prepared_branch_requires_generation_and_exact_paths(ops, capsys, tamper):
    name = request(ops, "revoke-device", {"device": "phone"})
    git(ops, "init", "-q", "-b", "main")
    git(ops, "add", "-A")
    git(ops, "commit", "-q", "-m", "base")
    assert run(ops, name, capsys)[::2] == (0, "")
    marker = ops / "config/device-generation"
    if tamper == "remove":
        marker.unlink()
    elif tamper == "invalid":
        marker.write_text("prepared-" + "f" * 16 + "\n")
    else:
        (ops / "config/unrelated").write_text("unrelated")
    git(ops, "add", "-A")
    git(ops, "commit", "-q", "-m", "prepared")
    result = subprocess.run([sys.executable, str(ROOT / "scripts/validate-ops-request.py"), "--root", str(ops),
                             "--pr", "HEAD^", "HEAD"], capture_output=True, text=True, check=False)
    assert result.returncode == 1 and "invalid device preparation" in result.stdout



def test_rollback_does_not_overwrite_a_later_in_place_update(ops, capsys, monkeypatch):
    first = ops / "config/prod.secrets.sops.yaml"
    second = ops / "config/standby.secrets.sops.yaml"
    before = first.read_bytes()
    concurrent = second.read_bytes()
    replace = os.replace

    def interfere(source, destination, **kwargs):
        if destination == second:
            first.write_bytes(concurrent)
            raise OSError("interrupted")
        return replace(source, destination, **kwargs)

    monkeypatch.setattr(os, "replace", interfere)
    name = request(ops, "revoke-device", {"device": "phone"})
    assert run(ops, name, capsys) == (1, "", "device-transaction-recovery-required\n")
    assert first.read_bytes() == concurrent
    assert (ops / "config/.device-transaction/before" / first.name).read_bytes() == before
    assert run(ops, name, capsys) == (1, "", "device-transaction-recovery-required\n")


@pytest.mark.parametrize("fault", ["prod.secrets.sops.yaml", "device-generation", "prepared"])
def test_lost_rename_acknowledgement_keeps_recovery_fence(ops, capsys, monkeypatch, fault):
    name = request(ops, "revoke-device", {"device": "phone"})
    prepared = ops / f"requests/{prepare.prepared_id(name)}.yaml"
    target = prepared if fault == "prepared" else ops / "config" / fault
    before = {path.name: path.read_bytes() for path in (ops / "config").glob("*.secrets.sops.yaml")}
    replace = os.replace

    def lose_acknowledgement(source, destination, **kwargs):
        replace(source, destination, **kwargs)
        if destination == target:
            raise InterruptedError("rename completed but caller was interrupted")

    monkeypatch.setattr(os, "replace", lose_acknowledgement)
    assert run(ops, name, capsys) == (1, "", "device-transaction-recovery-required\n")
    work = ops / "config/.device-transaction"
    assert all((work / "before" / path).read_bytes() == prior for path, prior in before.items())
    assert run(ops, name, capsys) == (1, "", "device-transaction-recovery-required\n")


def test_invalid_reality_material_cannot_pass_offline_issue(ops, capsys):
    rewrite(ops, lambda doc: doc["xray"].update(reality_public_key="not-a-usable-server-key"))
    name = request(ops, "issue-device", {"device": "new-phone", "recipient": recipient(ops)})
    assert run(ops, name, capsys) == (1, "", "invalid-device-source-authority\n")
    for env in ("prod", "standby"):
        assert "new-phone" not in decrypt(ops, env)["client_registry"]
    assert not (ops / "config/device-generation").exists()


def single_host_phone(root):
    def remove_phone(doc):
        after = prepare.credentials.revoke({"vultr:standby": doc}, "phone")["vultr:standby"]
        after["client_registry"].pop("phone")
        return after, {}

    publisher.operate(root / "config/standby.secrets.sops.yaml", remove_phone)


def test_set_recipient_records_the_key_and_changes_no_credential(ops, capsys):
    single_host_phone(ops)
    before = {env: decrypt(ops, env) for env in ("prod", "standby")}
    name = request(ops, "set-recipient", {"device": "phone", "recipient": recipient(ops)}, targets=("node-a",))
    code, out, err = run(ops, name, capsys)
    assert code == 0 and err == ""
    assert json.loads(out) == {"changed": ["config/prod.secrets.sops.yaml", "config/device-generation",
                                           f"requests/{prepare.prepared_id('req-one')}.yaml"],
                               "aliases": ["node-a"]}
    after = decrypt(ops, "prod")
    entry = after["client_registry"]["phone"]
    assert entry == {**before["prod"]["client_registry"]["phone"], "delivery_recipient": recipient(ops)}
    assert {key: value for key, value in after.items() if key != "client_registry"} == \
        {key: value for key, value in before["prod"].items() if key != "client_registry"}
    assert decrypt(ops, "standby") == before["standby"]
    checked = subprocess.run([sys.executable, str(ROOT / "scripts/validate-ops-request.py"), "--root", str(ops)],
                             capture_output=True, text=True, check=False)
    assert checked.returncode == 0, checked.stdout


def test_set_recipient_lets_a_rotation_through(ops, capsys):
    single_host_phone(ops)
    rotation = request(ops, "rotate-credentials", {}, name="rotate-one", targets=("node-a",))
    assert run(ops, rotation, capsys)[::2] == (1, "rotation-device-without-recipient\n")
    name = request(ops, "set-recipient", {"device": "phone", "recipient": recipient(ops)}, targets=("node-a",))
    assert run(ops, name, capsys)[0] == 0
    assert run(ops, rotation, capsys)[::2] == (0, "")
    assert decrypt(ops, "prod")["client_registry"]["phone"]["delivery_recipient"] == recipient(ops)


@pytest.mark.parametrize(("mutate", "device", "targets", "category"), [
    (None, "ghost", ("node-a",), "device-not-found-in-fleet"),
    (None, "phone", ("node-a", "node-b"), "set-recipient-targets-must-match-device-hosts"),
    (lambda doc: doc["client_registry"]["phone"].update(status="revoked"), "phone", ("node-a",), "device-not-active"),
    (lambda doc: doc["client_registry"]["phone"].update(delivery_recipient=INVALID_RECIPIENT), "phone", ("node-a",),
     "device-recipient-already-set"),
])
def test_set_recipient_refusals_leave_ciphertext_unchanged(ops, capsys, mutate, device, targets, category):
    single_host_phone(ops)
    if mutate:
        rewrite_one(ops, "prod", mutate)
    paths = [ops / f"config/{env}.secrets.sops.yaml" for env in ("prod", "standby")]
    before = [path.read_bytes() for path in paths]
    name = request(ops, "set-recipient", {"device": device, "recipient": recipient(ops)}, targets=targets)
    assert run(ops, name, capsys)[::2] == (1, f"{category}\n")
    assert [path.read_bytes() for path in paths] == before
    assert not (ops / f"requests/{prepare.prepared_id(name)}.yaml").exists()


def rewrite_one(root, env, mutate):
    def transform(doc):
        mutate(doc)
        return doc, {}

    publisher.operate(root / f"config/{env}.secrets.sops.yaml", transform)


def test_set_recipient_writes_every_host_of_a_shared_device(ops, capsys):
    rewrite(ops, lambda doc: doc["client_registry"]["phone"].update(hosts=["upcloud:prod", "vultr:standby"]))
    name = request(ops, "set-recipient", {"device": "phone", "recipient": recipient(ops)})
    assert run(ops, name, capsys)[::2] == (0, "")
    assert [decrypt(ops, env)["client_registry"]["phone"]["delivery_recipient"] for env in ("prod", "standby")] == [recipient(ops)] * 2


@pytest.mark.parametrize(("mutate", "targets"), [
    (lambda root: rewrite(root, lambda doc: doc["client_registry"]["phone"].update(hosts=["upcloud:prod", "vultr:standby"])),
     ("node-a",)),
    (lambda root: rewrite_one(root, "standby", lambda doc: doc["client_registry"].pop("phone")), ("node-a", "node-b")),
])
def test_set_recipient_targets_must_equal_the_device_hosts(ops, capsys, mutate, targets):
    mutate(ops)
    paths = [ops / f"config/{env}.secrets.sops.yaml" for env in ("prod", "standby")]
    before = [path.read_bytes() for path in paths]
    name = request(ops, "set-recipient", {"device": "phone", "recipient": recipient(ops)}, targets=targets)
    assert run(ops, name, capsys)[::2] == (1, "set-recipient-targets-must-match-device-hosts\n")
    assert [path.read_bytes() for path in paths] == before


@pytest.mark.parametrize("hidden", ["credential-only", "registry", "reversed-hosts"])
def test_set_recipient_refuses_hidden_or_conflicting_authority(ops, capsys, hidden):
    targets = ("node-a",)
    if hidden == "credential-only":
        rewrite_one(ops, "standby", lambda doc: doc["client_registry"].pop("phone"))
    elif hidden == "reversed-hosts":
        targets = ("node-a", "node-b")
        rewrite_one(ops, "prod", lambda doc: doc["client_registry"]["phone"].update(hosts=["upcloud:prod", "vultr:standby"]))
        rewrite_one(ops, "standby", lambda doc: doc["client_registry"]["phone"].update(hosts=["vultr:standby", "upcloud:prod"]))
    paths = list((ops / "config").glob("*.secrets.sops.yaml"))
    before = [path.read_bytes() for path in paths]
    name = request(ops, "set-recipient", {"device": "phone", "recipient": recipient(ops)}, targets=targets)
    assert run(ops, name, capsys) == (1, "", "set-recipient-targets-must-match-device-hosts\n")
    assert [path.read_bytes() for path in paths] == before
    assert not (ops / "config/device-generation").exists()


@pytest.mark.parametrize("invalid", ["recipient", "payload"])
def test_set_recipient_requires_deliverable_configuration(ops, capsys, invalid):
    single_host_phone(ops)
    if invalid == "payload":
        rewrite_one(ops, "prod", lambda doc: doc["xray"].update(reality_public_key="not-a-usable-server-key"))
    before = (ops / "config/prod.secrets.sops.yaml").read_bytes()
    key = INVALID_RECIPIENT if invalid == "recipient" else recipient(ops)
    reason = "invalid-request" if invalid == "recipient" else "invalid-transport-input"
    name = request(ops, "set-recipient", {"device": "phone", "recipient": key}, targets=("node-a",))
    assert run(ops, name, capsys) == (1, "", reason + "\n")
    assert (ops / "config/prod.secrets.sops.yaml").read_bytes() == before
    assert not (ops / "config/device-generation").exists()
