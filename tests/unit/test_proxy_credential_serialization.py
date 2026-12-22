"""Preserve credential bytes across role templates and actual Python consumers."""
from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import jsonschema
import pytest
import yaml

import client_payload
from template_render import render_template

from vpn_maps import complete_vpn

ROOT = Path(__file__).resolve().parents[2]
CREDENTIALS = [
    'synthetic-quoted-"-credential',
    "synthetic-backslash-\\n-credential",
    "synthetic-control-\n\t\r-credential",
    "synthetic-unicode-\u2603-credential",
]
IDS = ["quote", "backslash", "control", "unicode"]


@pytest.mark.parametrize("credential", CREDENTIALS, ids=IDS)
def test_snell_server_smoke_and_recipient_preserve_exact_credentials(tmp_path, monkeypatch, credential):
    snell = yaml.safe_load((ROOT / "ansible/roles/snell/defaults/main.yml").read_text())["snell"]
    authority = {
        "linux_amd64_sha256": "0" * 64, "linux_arm64_sha256": "0" * 64,
        "variants": [{"id": variant["id"], "psk": credential + str(index),
                      "users": [{"name": "audit-device", "userkey": credential + "-user" + str(index)}]}
                     for index, variant in enumerate(snell["variants"])],
    }
    schema = json.loads((ROOT / "secrets/schema.json").read_text())
    jsonschema.validate(authority, {"$defs": schema["$defs"], **schema["properties"]["snell_secrets"]})
    values = {"snell": snell, "snell_secrets": authority}
    server = json.loads(render_template(ROOT / "ansible/roles/snell/templates/config.json.j2", values))
    smoke = json.loads(render_template(ROOT / "ansible/roles/snell/templates/smoke-client.json.j2", values))

    context = {"snell": snell, "vpn": complete_vpn(**{
        "enable_xray_reality": False, "enable_nginx_xhttp": False,
        "enable_hysteria": False, "enable_amneziawg": False, "enable_snell": True,
    })}
    monkeypatch.setattr(client_payload, "context", lambda _: deepcopy(context))
    def metadata(argv, **_):
        assert argv[-3:] == ["output", "-raw", "service_ipv4"]
        return b"192.0.2.90"
    monkeypatch.setattr(client_payload, "command", metadata)
    source = str(tmp_path / "in-memory-authority")
    recipient, _ = client_payload.materialize(
        "audit-device", client_payload.options("singbox", hosts=["upcloud:fixture"], cohorts=["lab"]),
        documents={source: {"snell_secrets": authority}}, source_paths=[source],
    )
    outbounds = json.loads(json.dumps(recipient))["outbounds"]
    for index, variant in enumerate(snell["variants"]):
        expected = authority["variants"][index]
        assert server["inbounds"][index]["psk"] == expected["psk"]
        assert server["inbounds"][index]["users"][0]["userkey"] == expected["users"][0]["userkey"]
        assert smoke["outbounds"][index]["psk"] == expected["psk"]
        assert smoke["outbounds"][index]["userkey"] == expected["users"][0]["userkey"]
        emitted = [outbound for outbound in outbounds
                   if outbound.get("type") == "snell" and outbound["server_port"] == variant["listen_port"]]
        assert len(emitted) == 2
        assert {outbound["reuse"] for outbound in emitted} == {False, True}
        assert all(outbound["psk"] == expected["psk"]
                   and outbound["userkey"] == expected["users"][0]["userkey"] for outbound in emitted)


def test_snell_and_naive_refuse_canonical_private_destinations():
    from scripts.transport_destination_policy import IPV4_DENY, IPV6_DENY
    deny = list(IPV4_DENY) + list(IPV6_DENY)
    snell = yaml.safe_load((ROOT / "ansible/roles/snell/defaults/main.yml").read_text())["snell"]
    secrets = {"variants": [{"id": variant["id"], "psk": "psk", "users": [{"name": "d", "userkey": "k"}]}
                            for variant in snell["variants"]]}
    server = json.loads(render_template(ROOT / "ansible/roles/snell/templates/config.json.j2",
                                        {"snell": snell, "snell_secrets": secrets}))
    assert server["route"]["rules"] == [{"action": "resolve"}, {"ip_cidr": deny, "action": "reject"}]

    naive = yaml.safe_load((ROOT / "ansible/roles/naive/defaults/main.yml").read_text())["naive"]
    caddy = json.loads(render_template(ROOT / "ansible/roles/naive/templates/caddy.json.j2", {
        "naive": naive, "naive_secrets": {"probe_resistance_secret": "p",
                                          "clients": [{"username": "u", "password": "p"}]}}))
    proxies = [handler for server in caddy["apps"]["http"]["servers"].values()
               for route in server["routes"] for outer in route["handle"] if outer["handler"] == "subroute"
               for inner in outer["routes"] for handler in inner["handle"] if handler["handler"] == "forward_proxy"]
    assert [proxy["acl"] for proxy in proxies] == [[{"subjects": deny, "allow": False}]]


def _egress_guard(template, values, table, user):
    unit = render_template(ROOT / template, values)
    lines = [line for line in unit.splitlines() if line.startswith("ExecStartPre=+/usr/sbin/nft ")]
    assert len(lines) == 1
    assert unit.index(lines[0]) < unit.index("ExecStart=")
    commands = [item.strip() for item in lines[0].removeprefix('ExecStartPre=+/usr/sbin/nft "').removesuffix('"').split("; ")]
    prefix = f"add rule inet {table} output meta skuid {user} ct direction original fib daddr type local "
    assert commands[:3] == [f"add table inet {table}", f"delete table inet {table}", f"add table inet {table}"]
    assert commands[3:6] == [f"add chain inet {table} output {{ type filter hook output priority 0", "policy accept", "}"]
    assert commands[-2:] == [prefix + "ip daddr != 127.0.0.0/8 drop", prefix + "ip6 daddr != ::1 drop"]
    assert all(item.startswith(prefix) for item in commands[6:-2])
    return [item.removeprefix(prefix) for item in commands[6:-2]]


def test_snell_and_naive_originate_to_own_addresses_only_on_published_listeners():
    naive = yaml.safe_load((ROOT / "ansible/roles/naive/defaults/main.yml").read_text())["naive"]
    snell = yaml.safe_load((ROOT / "ansible/roles/snell/defaults/main.yml").read_text())["snell"]
    units = [("ansible/roles/naive/templates/caddy-naive.service.j2", {"naive": naive}, "ripdpi_naive_egress", "naive"),
             ("ansible/roles/snell/templates/snell.service.j2", {"snell": snell}, "ripdpi_snell_egress", "snell")]
    contract = [
        {"name": "xray", "protocol": "tcp", "port": 443, "port_range": None, "family": None},
        {"name": "public-site", "protocol": "tcp", "port": 80, "port_range": None, "family": "dual"},
        {"name": "hysteria-hop", "protocol": "udp", "port": None, "port_range": "20000-20100", "family": "ipv4"},
        {"name": "amneziawg", "protocol": "udp", "port": 51820, "port_range": None, "family": "ipv6"},
        {"name": "cdn-front", "protocol": "tcp", "port": 8443, "port_range": None, "family": "dual"},
    ]
    for template, values, table, user in units:
        assert _egress_guard(template, {**values, "public_listener_contract": []}, table, user) == []
        assert _egress_guard(template, {**values, "public_listener_contract": contract}, table, user) == [
            "tcp dport 443 accept",
            "tcp dport 80 accept",
            "meta nfproto ipv4 udp dport 20000-20100 accept",
            "meta nfproto ipv6 udp dport 51820 accept",
        ]


@pytest.mark.parametrize("credential", CREDENTIALS, ids=IDS)
def test_trojan_target_and_actual_probe_driver_preserve_exact_passwords(credential):
    schema = json.loads((ROOT / "secrets/schema.json").read_text())
    fields = schema["properties"]["probe_matrix_target_secrets"]["properties"]
    for field in ("xhttp_trojan_password", "tcp_trojan_password"):
        jsonschema.validate(credential, fields[field])
    target = {"ports": {"xhttp_vless": 11443, "xhttp_trojan": 12443, "tcp_trojan": 13443},
              "paths": {"xhttp_vless": "/vless", "xhttp_trojan": "/trojan"}}
    authority = {"vless_uuid": "00000000-0000-4000-8000-000000000001",
                 "xhttp_trojan_password": credential, "tcp_trojan_password": credential + "-tcp"}
    server = json.loads(render_template(ROOT / "ansible/roles/probe-matrix-target/templates/xray.json.j2",
                                       {"probe_matrix_target": target, "probe_matrix_target_secrets": authority}))
    spec = importlib.util.spec_from_file_location("credential_probe_driver", ROOT / "scripts/probe-matrix-driver.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    for index, (protocol, field) in enumerate((
            ("xhttp-trojan", "xhttp_trojan_password"), ("tcp-trojan", "tcp_trojan_password")), 1):
        settings = {"port": server["inbounds"][index]["port"], "server_name": "probe.example.com",
                    "path": "/trojan", "password": authority[field]}
        client = json.loads(json.dumps(driver.xray_outbound(protocol, "192.0.2.90", settings)))
        assert server["inbounds"][index]["settings"]["clients"][0]["password"] == authority[field]
        assert client["settings"]["servers"][0]["password"] == authority[field]
    from scripts.transport_destination_policy import IPV4_DENY, IPV6_DENY
    assert server["outbounds"][0]["settings"]["finalRules"] == [
        {"action": "block", "ip": list(IPV4_DENY) + list(IPV6_DENY)}, {"action": "allow"}]
