"""Encrypted client delivery and credential rotation in the ops repository's real SOPS documents."""
import hashlib
import json
import subprocess

import ops_client_delivery as delivery
import ops_device_artifacts as artifacts
import ops_secrets_prepare as prepare
import pytest
import test_ops_secrets_prepare
from test_ops_secrets_prepare import INVALID_RECIPIENT, decrypt, request, rewrite, run

ops = test_ops_secrets_prepare.ops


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
    _, recipient = device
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
    code, _, err = deliver(ops, ask, target, capsys)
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


def test_naive_profile_delivers_encrypted_per_host_uris(ops, device, tmp_path, capsys, monkeypatch):
    original = prepare.credentials.profile

    def naive_profile(cohort):
        profile = original(cohort)
        profile["vpn"].update(enable_xray_reality=False, enable_naive=True)
        profile["naive_bind_port"] = 8443
        return profile

    monkeypatch.setattr(prepare.credentials, "profile", naive_profile)
    for env in ("prod", "standby"):
        test_ops_secrets_prepare.rewrite_one(ops, env, lambda doc: doc.update(
            naive_secrets={"server_name": f"{env}.example.test", "clients": []}))
    (code, stdout, stderr), out = issue_and_deliver(ops, device, tmp_path, capsys)
    assert (code, stderr) == (0, "")
    assert delivery.check(out) == 2
    expected = set()
    for provider, env in (("upcloud", "prod"), ("vultr", "standby")):
        filename = f"new-phone.{provider}.{env}.naive.txt.age"
        expected.add(filename)
        account, = decrypt(ops, env)["naive_secrets"]["clients"]
        uri = decrypt_for(device[0], out / filename)
        assert uri == f"naive+https://new-phone:{account['password']}@{env}.example.test:8443"
        assert account["password"] not in stdout + stderr
    assert {item["file"] for item in json.loads(stdout)["delivered"]} == expected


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


def test_xhttp_only_profile_delivers_native_xray(ops, device, tmp_path, capsys):
    inventory = ops / "config/inventories/current.ini"
    inventory.write_text(inventory.read_text().replace("vpn-p0-minimal", "vpn-p1-web"))
    (code, stdout, stderr), out = issue_and_deliver(ops, device, tmp_path, capsys)
    assert (code, stderr) == (0, "")
    assert json.loads(stdout)["delivered"][0]["file"] == "new-phone.xray.json.age"
    opened = json.loads(decrypt_for(device[0], out / "new-phone.xray.json.age"))
    block, *proxies = opened["outbounds"]
    assert block == {"protocol": "blackhole", "tag": "block"}
    assert len(proxies) == 2
    assert all(row["protocol"] == "vless" and row["streamSettings"]["network"] == "xhttp" for row in proxies)
    for env, row in zip(("prod", "standby"), proxies, strict=True):
        client = next(c for c in decrypt(ops, env)["xray"]["clients"] if c["name"] == "new-phone")
        assert row["settings"]["vnext"][0]["users"][0]["id"] == client["uuid"]


def test_mixed_profiles_deliver_each_native_format(ops, device, tmp_path, capsys):
    inventory = ops / "config/inventories/current.ini"
    inventory.write_text(inventory.read_text().replace("node-a\nnode-b", "node-a\n[vpn-p1-web]\nnode-b"))
    (code, stdout, stderr), out = issue_and_deliver(ops, device, tmp_path, capsys)
    assert (code, stderr) == (0, "")
    expected = ["new-phone.json.age", "new-phone.xray.json.age"]
    assert sorted(path.name for path in out.iterdir()) == expected
    assert delivery.check(out) == 2
    assert sorted(json.loads(stdout)["delivered"], key=lambda row: row["file"]) == [
        {"device": "new-phone", "file": name, "sha256": hashlib.sha256((out / name).read_bytes()).hexdigest()}
        for name in expected]
    singbox, xray = (json.loads(decrypt_for(device[0], out / name)) for name in expected)
    assert {row["server"] for row in singbox["outbounds"] if row["type"] == "vless"} == {"192.0.2.10"}
    proxies = [row for row in xray["outbounds"] if row["protocol"] == "vless"]
    assert len(proxies) == 1 and proxies[0]["streamSettings"]["network"] == "xhttp"
    assert proxies[0]["settings"]["vnext"][0]["address"] == "192.0.2.11"


@pytest.mark.parametrize("targets", [("node-a", "node-b"), ("node-b", "node-a")])
@pytest.mark.parametrize("hosts", [["vultr:standby"], ["vultr:standby", "upcloud:prod"]])
def test_registry_hosts_must_agree_in_either_order(ops, device, tmp_path, capsys, targets, hosts):
    import encrypted_client_document

    rewrite(ops, lambda doc: doc["client_registry"]["phone"].update(delivery_recipient=device[1], hosts=["upcloud:prod", "vultr:standby"]))

    def disagree(doc):
        doc["client_registry"]["phone"]["hosts"] = hosts
        return doc, {}

    encrypted_client_document.operate(ops / "config/standby.secrets.sops.yaml", disagree)
    ask = request(ops, "deliver-device", {"device": "phone"}, name="delivery", targets=targets)
    assert deliver(ops, ask, out_dir(tmp_path), capsys)[::2] == (1, "delivery-targets-must-cover-device-hosts\n")
    rotate = request(ops, "rotate-credentials", {}, name="rotation", targets=targets)
    assert run(ops, rotate, capsys) == (1, "", "rotate-targets-must-cover-device-hosts\n")


def test_rotation_and_delivery_refuse_invalid_second_recipient(ops, device, tmp_path, capsys):
    issue = request(ops, "issue-device", {"device": "alpha", "recipient": device[1]}, name="issue-alpha")
    assert run(ops, issue, capsys)[0] == 0
    rewrite(ops, lambda doc: doc["client_registry"]["phone"].update(
        delivery_recipient=INVALID_RECIPIENT, hosts=["upcloud:prod", "vultr:standby"]))
    paths = list((ops / "config").glob("*.secrets.sops.yaml"))
    before = [path.read_bytes() for path in paths]
    ask = request(ops, "deliver-device", {}, name="deliver-all")
    out = out_dir(tmp_path)
    assert deliver(ops, ask, out, capsys) == (1, "", "invalid-device-recipient\n")
    assert list(out.iterdir()) == []
    rotate = request(ops, "rotate-credentials", {}, name="rotate-all")
    assert run(ops, rotate, capsys) == (1, "", "invalid-device-recipient\n")
    assert [path.read_bytes() for path in paths] == before


@pytest.mark.parametrize("name", ["Phone_1", "T" * 64])
def test_rotation_delivers_existing_registry_names(ops, device, tmp_path, capsys, name):
    def rename(doc):
        entry = doc["client_registry"].pop("phone")
        entry.update(delivery_recipient=device[1], hosts=["upcloud:prod", "vultr:standby"])
        doc["client_registry"][name] = entry
        for _, block, field in prepare.credentials.collections(doc):
            for row in block[field]:
                if row["name"] == "phone":
                    row["name"] = name

    rewrite(ops, rename)
    rotate = request(ops, "rotate-credentials", {}, name="rotate-existing")
    assert run(ops, rotate, capsys)[::2] == (0, "")
    current = next(row["uuid"] for row in decrypt(ops, "prod")["xray"]["clients"] if row["name"] == name)
    ask = request(ops, "deliver-device", {}, name="deliver-existing")
    out = out_dir(tmp_path)
    code, stdout, stderr = deliver(ops, ask, out, capsys)
    assert (code, stderr) == (0, "")
    expected = f"{name}.json.age"
    assert json.loads(stdout)["delivered"][0]["file"] == expected
    assert delivery.check(out) == 1
    assert current in decrypt_for(device[0], out / expected)
    for invalid in ("T" * 65, "Phone.1", ""):
        bad = out / f"{invalid}.json.age"
        (out / expected).rename(bad)
        with pytest.raises(prepare.Refused, match="delivery-file-not-ciphertext"):
            delivery.check(out)
        bad.rename(out / expected)


def test_set_recipient_lets_an_earlier_device_be_delivered(ops, device, tmp_path, capsys):
    test_ops_secrets_prepare.single_host_phone(ops)
    identity, recipient = device
    name = request(ops, "set-recipient", {"device": "phone", "recipient": recipient}, targets=("node-a",))
    assert run(ops, name, capsys)[0] == 0
    ask = request(ops, "deliver-device", {"device": "phone"}, name="deliver-one", targets=("node-a",))
    out = out_dir(tmp_path)
    assert deliver(ops, ask, out, capsys)[::2] == (0, "")
    assert sorted(path.name for path in out.iterdir()) == ["phone.json.age"]
    assert json.loads(decrypt_for(identity, out / "phone.json.age"))["outbounds"]
