"""Encrypted client delivery and credential rotation in the ops repository's real SOPS documents."""
import json
import subprocess

import ops_client_delivery as delivery
import ops_device_artifacts as artifacts
import ops_secrets_prepare as prepare
import pytest
from test_ops_secrets_prepare import decrypt, ops, request, rewrite, run  # noqa: F401


@pytest.fixture
def device(tmp_path):
    identity = tmp_path / "device.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    return identity, subprocess.check_output(["age-keygen", "-y", str(identity)], text=True).strip()


def deliver(root, name, out, capsys):
    code = delivery.main(["deliver", "--root", str(root), "--request", name, "--out", str(out)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def decrypt_for(identity, path):
    return subprocess.check_output(["age", "--decrypt", "-i", str(identity), str(path)], text=True)


def out_dir(tmp_path):
    out = tmp_path / "delivery"
    out.mkdir(mode=0o700)
    return out


def issue_and_deliver(ops, device, tmp_path, capsys, name="new-phone"):
    identity, recipient = device
    issue = request(ops, "issue-device", {"device": name, "recipient": recipient}, name="issue-one")
    assert run(ops, issue, capsys)[0] == 0
    ask = request(ops, "deliver-device", {"device": name}, name="deliver-one")
    out = out_dir(tmp_path)
    return deliver(ops, ask, out, capsys), out


def test_issued_device_receives_only_ciphertext_that_its_key_opens(ops, device, tmp_path, capsys):
    (code, stdout, stderr), out = issue_and_deliver(ops, device, tmp_path, capsys)
    assert (code, stderr) == (0, "")
    assert [path.name for path in out.iterdir()] == ["new-phone.json.age"]
    uuid = next(row["uuid"] for row in decrypt(ops, "prod")["xray"]["clients"] if row["name"] == "new-phone")
    opened = decrypt_for(device[0], out / "new-phone.json.age")
    assert uuid in opened and json.loads(opened)["outbounds"]
    assert uuid not in (out / "new-phone.json.age").read_text() + stdout + stderr
    assert json.loads(stdout)["delivered"][0]["device"] == "new-phone"
    assert delivery.main(["check", str(out)]) == 0


def test_check_refuses_every_file_that_is_not_age_ciphertext(ops, device, tmp_path, capsys):
    _, out = issue_and_deliver(ops, device, tmp_path, capsys)
    capsys.readouterr()
    good = (out / "new-phone.json.age").read_text()
    (out / "new-phone.json.age").write_text('{"outbounds": []}\n')
    assert delivery.main(["check", str(out)]) == 1
    assert capsys.readouterr().err == "delivery-file-not-ciphertext\n"
    (out / "new-phone.json.age").write_text(good.replace("-----END", "x-----END"))
    assert delivery.main(["check", str(out)]) == 1
    (out / "new-phone.json.age").write_text(good)
    (out / "new-phone.json").write_text(good)
    assert delivery.main(["check", str(out)]) == 1
    (out / "new-phone.json").unlink()
    (out / "new-phone.json.age").unlink()
    assert delivery.main(["check", str(out)]) == 1
    assert capsys.readouterr().err.splitlines()[-1] == "no-delivery-files"


def test_device_without_a_recipient_is_not_delivered(ops, tmp_path, capsys):
    ask = request(ops, "deliver-device", {"device": "phone"}, name="deliver-one")
    out = out_dir(tmp_path)
    assert deliver(ops, ask, out, capsys)[::2] == (1, "device-without-recipient\n")
    assert list(out.iterdir()) == []


def test_unknown_device_is_not_delivered(ops, tmp_path, capsys):
    ask = request(ops, "deliver-device", {"device": "ghost"}, name="deliver-one")
    assert deliver(ops, ask, out_dir(tmp_path), capsys)[::2] == (1, "device-not-active-in-targets\n")


def test_revocation_drops_the_recipient(ops, device, capsys):
    issue = request(ops, "issue-device", {"device": "new-phone", "recipient": device[1]}, name="issue-one")
    assert run(ops, issue, capsys)[0] == 0
    assert decrypt(ops, "prod")["client_registry"]["new-phone"]["delivery_recipient"] == device[1]
    revoke = request(ops, "revoke-device", {"device": "new-phone"}, name="revoke-one")
    assert run(ops, revoke, capsys)[0] == 0
    assert "delivery_recipient" not in decrypt(ops, "prod")["client_registry"]["new-phone"]


def test_rotation_must_cover_every_device_host(ops, device, capsys):
    rewrite(ops, lambda doc: doc["client_registry"]["phone"].update(delivery_recipient=device[1]))
    name = request(ops, "rotate-credentials", {}, name="rotate-one")
    assert run(ops, name, capsys)[::2] == (1, "rotate-targets-must-cover-device-hosts\n")


def test_rotation_is_refused_while_a_device_has_no_recipient(ops, capsys):
    paths = [ops / f"config/{env}.secrets.sops.yaml" for env in ("prod", "standby")]
    before = [path.read_bytes() for path in paths]
    name = request(ops, "rotate-credentials", {}, name="rotate-one")
    assert run(ops, name, capsys) == (1, "", "rotation-device-without-recipient\n")
    assert [path.read_bytes() for path in paths] == before


def test_rotation_replaces_credentials_and_delivers_them_to_the_stored_recipient(ops, device, tmp_path, capsys):
    rewrite(ops, lambda doc: doc["client_registry"]["phone"].update(delivery_recipient=device[1], hosts=["upcloud:prod", "vultr:standby"]))
    before = {env: decrypt(ops, env) for env in ("prod", "standby")}
    old = next(row for row in before["prod"]["xray"]["clients"] if row["name"] == "phone")
    name = request(ops, "rotate-credentials", {}, name="rotate-one")
    code, out, err = run(ops, name, capsys)
    assert (code, err) == (0, "")
    assert json.loads(out)["aliases"] == ["node-a", "node-b"]
    new = None
    for env in ("prod", "standby"):
        after = decrypt(ops, env)
        rows = [row for row in after["xray"]["clients"] if row["name"] == "phone"]
        assert len(rows) == 1 and rows[0]["uuid"] != old["uuid"] and rows[0]["short_id"] != old["short_id"]
        new = new or rows[0]
        assert rows[0] == new
        entry = after["client_registry"]["phone"]
        assert entry["status"] == "issued" and entry["delivery_recipient"] == device[1]
        assert after["subscription"]["revoked_tokens"] == ["ab" * 32]
        assert {key: value for key, value in after["xray"].items() if key != "clients"} == {
            key: value for key, value in before[env]["xray"].items() if key != "clients"}
        assert old["uuid"] not in out + err
    ask = request(ops, "deliver-device", {}, name="deliver-one")
    target = out_dir(tmp_path)
    code, stdout, err = deliver(ops, ask, target, capsys)
    assert (code, err) == (0, "")
    opened = decrypt_for(device[0], target / "phone.json.age")
    assert new["uuid"] in opened and old["uuid"] not in opened


def test_encryption_failure_is_refused_without_output(ops, tmp_path, capsys):
    with pytest.raises(prepare.Refused, match="invalid-device-recipient"):
        artifacts.encrypt("age1notarecipient", b"plain")


@pytest.mark.parametrize("cohort", ["p1-web", "p2-udp", "fullstack"])
def test_issuance_and_rotation_deliver_each_enabled_transport(ops, device, tmp_path, capsys, cohort):
    inventory = ops / "config/inventories/current.ini"
    inventory.write_text(inventory.read_text().replace("p0-minimal", cohort))
    rewrite(ops, lambda doc: doc["client_registry"]["phone"].update(
        delivery_recipient=device[1], hosts=["upcloud:prod", "vultr:standby"]))
    issue = request(ops, "issue-device", {"device": "tablet", "recipient": device[1]}, name="issue-tablet")
    assert run(ops, issue, capsys)[::2] == (0, "")
    old = decrypt(ops, "prod")
    rotate = request(ops, "rotate-credentials", {}, name="rotate-all")
    assert run(ops, rotate, capsys)[::2] == (0, "")
    current = decrypt(ops, "prod")
    ask = request(ops, "deliver-device", {"device": "tablet"}, name="deliver-tablet")
    out = out_dir(tmp_path)
    code, stdout, err = deliver(ops, ask, out, capsys)
    assert (code, err) == (0, "")
    assert delivery.check(out) == len(json.loads(stdout)["delivered"])
    expected = set()
    if cohort != "p2-udp":
        expected.add("tablet.xray.json.age")
        xray = json.loads(decrypt_for(device[0], out / "tablet.xray.json.age"))
        assert xray["outbounds"][1]["streamSettings"]["network"] == "xhttp"
        user = xray["outbounds"][1]["settings"]["vnext"][0]["users"][0]
        assert user["id"] == current["xray"]["clients"][-1]["uuid"] != old["xray"]["clients"][-1]["uuid"]
    if cohort != "p1-web":
        expected.add("tablet.json.age")
        payload = json.loads(decrypt_for(device[0], out / "tablet.json.age"))
        assert any(row["type"] == "hysteria2" for row in payload["outbounds"])
        for provider, env in (("upcloud", "prod"), ("vultr", "standby")):
            filename = f"tablet.{provider}.{env}.awg.conf.age"
            expected.add(filename)
            config = decrypt_for(device[0], out / filename)
            private = decrypt(ops, env)["client_registry"]["tablet"]["awg_private_key"]
            assert "PrivateKey = " + private in config and private not in stdout
            assert old["client_registry"]["tablet"]["awg_private_key"] not in config
    assert {item.name for item in out.iterdir()} == expected


@pytest.mark.parametrize("fault", ["recipient", "xray", "encryption"])
def test_undeliverable_rotation_preserves_every_encrypted_authority(ops, device, capsys, monkeypatch, fault):
    inventory = ops / "config/inventories/current.ini"
    inventory.write_text(inventory.read_text().replace("p0-minimal", "p1-web"))
    def mutate(doc):
        recipient = device[1]
        if fault == "recipient":
            recipient = recipient[:-1] + ("q" if recipient[-1] != "q" else "p")
        doc["client_registry"]["phone"].update(delivery_recipient=recipient, hosts=["upcloud:prod", "vultr:standby"])
        if fault == "xray":
            doc["xray"]["version"] = "v1.0.0"
    rewrite(ops, mutate)
    if fault == "encryption":
        def refuse(*args):
            raise prepare.Refused("encryption-failed")
        monkeypatch.setattr(artifacts, "encrypt", refuse)
    before = {p: p.read_bytes() for p in (ops / "config").glob("*.sops.yaml")}
    rotate = request(ops, "rotate-credentials", {}, name="rotate-all")
    expected = {"recipient": "invalid-device-recipient", "xray": "unsupported-native-xhttp-version",
                "encryption": "encryption-failed"}[fault]
    assert run(ops, rotate, capsys) == (1, "", expected + "\n")
    assert len(before) == 2 and all(path.read_bytes() == data for path, data in before.items())
    assert not list((ops / "requests").glob("prepared-*"))


def test_set_recipient_lets_an_earlier_device_be_delivered(ops, device, tmp_path, capsys):
    identity, recipient = device
    name = request(ops, "set-recipient", {"device": "phone", "recipient": recipient}, targets=("node-a",))
    assert run(ops, name, capsys)[0] == 0
    ask = request(ops, "deliver-device", {"device": "phone"}, name="deliver-one", targets=("node-a",))
    out = out_dir(tmp_path)
    assert deliver(ops, ask, out, capsys)[::2] == (0, "")
    assert sorted(path.name for path in out.iterdir()) == ["phone.json.age"]
    assert json.loads(decrypt_for(identity, out / "phone.json.age"))["outbounds"]
