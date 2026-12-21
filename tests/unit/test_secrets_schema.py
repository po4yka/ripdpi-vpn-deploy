"""Lock the contract for secrets/schema.json.

Two threats this catches:
  1. A role template gains a new required secret without the schema
     being extended — `make pre-deploy-check` would still pass, deploy
     would fail on the VPS.
  2. A schema field gets relaxed (regex weakened, required→optional)
     and no test fails. The strict-mode round-trip below would.
"""
from __future__ import annotations

import base64
import copy
import json
import importlib.util
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA = REPO_ROOT / "secrets" / "schema.json"
EXAMPLE = REPO_ROOT / "secrets" / "prod.secrets.example.yaml"
VALIDATOR = REPO_ROOT / "scripts" / "validate-secrets.py"
PLAIN_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "secrets-sample.yml"


@pytest.mark.parametrize(
    ("enabled", "scope", "expected"),
    [(["staging"], ["staging"], True), (["staging"], ["prod"], False),
     (["staging"], ["staging", "staging"], True),
     (["staging"], ["prod", "canary"], False),
     (["staging"], ["staging", "prod"], None),
     (["staging"], None, None), (["staging"], [""], None),
     (["staging"], ["../prod"], None), (["staging", "staging"], ["staging"], None),
     (True, ["staging"], None), ([True], ["staging"], None)],
)
def test_observability_selector_binds_explicit_scope(tmp_path, monkeypatch, enabled, scope, expected):
    spec = importlib.util.spec_from_file_location("scoped_secrets_validator", VALIDATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    config = tmp_path / "all.yml"
    config.write_text(yaml.safe_dump({"observability_contract": {
        "enabled_environments": enabled, "schema_version": 1, "credential_mode": "systemd",
    }}))
    monkeypatch.setattr(module, "OBSERVABILITY_CONFIG", config)
    monkeypatch.setenv("ENV", "staging")
    if expected is None:
        with pytest.raises(ValueError, match="invalid tracked"):
            module._observability_selector_enabled(scope)
    else:
        assert module._observability_selector_enabled(scope) is expected


def test_observability_selector_rejects_old_global_boolean(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("old_secrets_validator", VALIDATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    config = tmp_path / "all.yml"
    config.write_text("observability_contract:\n  enabled: true\n  schema_version: 1\n  credential_mode: systemd\n")
    monkeypatch.setattr(module, "OBSERVABILITY_CONFIG", config)
    with pytest.raises(ValueError, match="invalid tracked"):
        module._observability_selector_enabled(["staging"])


@pytest.mark.parametrize("scope", [None, ["prod"], ["staging", "prod"], ["staging"]])
def test_observability_secrets_scope_matches_topology(tmp_path, scope):
    spec = importlib.util.spec_from_file_location("topology_secrets_validator", VALIDATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    topology = tmp_path / "topology.json"
    topology.write_text(json.dumps({
        "schema_version": 2, "credential_mode": "systemd", "source_revision": "a" * 40,
        "observer": {"kind": "uptime-kuma", "host_alias": "observer-a", "failure_domain": "observer-a"},
        "nodes": [{"node_id": "upcloud-staging", "provider": "upcloud", "environment": "staging",
                   "capabilities": ["vpn", "collector"], "failure_domain": "node-a", "public_listeners": []}],
    }))
    doc = {
        "observability_secrets": {"senders": [{"node_id": "upcloud-staging"}]},
        "observability_kuma_secrets": {"push_monitors": [
            {"node_id": "upcloud-staging", "kind": kind} for kind in ("node", "pipeline", "delivery")
        ]},
    }
    errors = module._observability_topology_errors(doc, topology, scope)
    assert bool(errors) is (scope != ["staging"])


def test_strict_cli_rejects_missing_environment(filled, tmp_path):
    target = tmp_path / "secrets.yml"
    target.write_text(yaml.safe_dump(filled))
    result = subprocess.run(
        [sys.executable, str(VALIDATOR), str(target), "--strict"],
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 2
    assert "invalid tracked observability selector" in result.stderr


def _fake_private_key(fill: str) -> str:
    """Build a schema fixture without embedding a scanner-shaped key header."""
    label = "PRIVATE" + " KEY"
    return f"-----BEGIN {label}-----\n{fill * 64}\n-----END {label}-----\n"


@pytest.fixture(scope="module")
def schema():
    return json.loads(SCHEMA.read_text())


@pytest.fixture(scope="module")
def example_doc():
    return yaml.safe_load(EXAMPLE.read_text())


@pytest.fixture
def filled():
    """A fully-filled, strict-mode-conformant secrets document."""
    xray_fixture = yaml.safe_load(PLAIN_FIXTURE.read_text())["xray"]
    sha = "a" * 64
    pem = (
        "-----BEGIN CERTIFICATE-----\n"
        + ("X" * 64 + "\n") * 4
        + "-----END CERTIFICATE-----\n"
    )
    document = {
        "xray": {
            "version": "v26.10.31",
            "linux_amd64_sha256": sha,
            "linux_arm64_sha256": sha,
            "reality_private_key": xray_fixture["reality_private_key"],
            "reality_public_key": xray_fixture["reality_public_key"],
            "target": "mirror.example.com:443",
            "server_names": ["mirror.example.com"],
            "xhttp_path": "/5f3a9c0e1b7d4a26",
            "clients": [
                {
                    "name": "phone",
                    "uuid": "12345678-1234-1234-1234-1234567890ab",
                    "short_id": "deadbeef",
                }
            ],
            "cohorts": [],
        },
        "nginx_xhttp": {
            "server_name": "vpn.example.com",
            "cert_pem": pem,
            "key_pem": pem,
        },
        "hysteria": {
            "version": "v2.9.0",
            "linux_amd64_sha256": sha,
            "linux_arm64_sha256": sha,
            "cert_pem": pem,
            "key_pem": pem,
            "bandwidth_up": "100 mbps",
            "bandwidth_down": "200 mbps",
            "masquerade_url": "https://vpn.example.com",
            "salamander_enabled": False,
            "salamander_password": "",
            "clients": [{"name": "phone", "password": "verystrongpasswordhere"}],
        },
        "amneziawg_go_version": "v0.2.12",
        "amneziawg_go_commit": "2e3f7d122ca8ef61e403fddc48a9db8fccd95dbf",
        "amneziawg_tools_version": "v1.0.20241018",
        "amneziawg_tools_commit": "c0b400c6dfc046f5cae8f3051b14cb61686fcf55",
        "amneziawg_secrets": {"instances": [{"wire_profile": "awg-3.1-ranges-v1", "name": "awg0", "listen_port": 23817,
            "address_v4": "10.66.66.1/24", "address_v6": "fd42:42:42::1/64",
            "server_private_key": base64.b64encode(bytes([8]) * 32).decode(),
            "jc": 5,
            "jmin": 31,
            "jmax": 118,
            "s1": 37,
            "s2": 121,
            "h1": '1234567890',
            "h2": '2345678901',
            "h3": '3456789012',
            "h4": '234567890',
            "peers": [
                {
                    "name": "phone",
                    "public_key": 'CQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQk=',
                    "preshared_key": 'CgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgo=',
                    "allowed_ips": {"ipv4": "10.66.66.2/32", "ipv6": "fd42:42:42::2/128"},
                }
            ],
        }]},
        "backup": {"restic_password": "longrandomrestcpw" + "x" * 20},
        "watchdog_secrets": {"ntfy_topic": "ci-topic-aaaa1111"},
    }

    import hashlib
    from awg_client import public_key
    private = base64.b64encode(bytes([9]) * 32).decode()
    public = public_key(private)
    document['amneziawg_secrets']['instances'][0]['peers'][0]['public_key'] = public
    document['client_registry'] = {'phone': _registry_entry(
        awg_private_key=private,
        awg_public_key_fingerprint='sha256:' + hashlib.sha256(public.encode()).hexdigest()[:16])}
    return document


def _validator():
    """Return a configured Draft202012Validator. Requires `jsonschema`."""
    import jsonschema

    return jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text()))


def test_malformed_yaml_diagnostic_never_discloses_source(tmp_path):
    secret = "SYNTHETIC_PRIVATE_PARSE_SENTINEL"
    path = tmp_path / "malformed.yml"
    path.write_text(f"xray: {{token: {secret}\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(VALIDATOR), str(path), "--strict", "--environment", "prod"],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "YAML parse error at line" in result.stderr
    assert secret not in result.stdout + result.stderr
    assert "xray:" not in result.stdout + result.stderr
    assert "Traceback" not in result.stderr


def test_example_validates_lenient(example_doc):
    v = _validator()
    errors = list(v.iter_errors(example_doc))
    assert errors == [], "example schema must validate against itself in lenient mode"


@pytest.mark.parametrize("truncated", [False, True], ids=["hybrid", "truncated"])
def test_kuma_backup_age_fields_accept_only_whole_hybrid_values(example_doc, truncated):
    doc = deepcopy(example_doc)
    cut = 1 if truncated else 0
    backup = doc["observability_kuma_secrets"]["backup"]
    backup["age_recipient"] = ("age1pq1" + "q" * 1952)[: len("age1pq1") + 1952 - cut]
    backup["age_identity"] = ("AGE-SECRET-KEY-PQ-1" + "Q" * 58)[: len("AGE-SECRET-KEY-PQ-1") + 58 - cut]
    fields = sorted(error.path[-1] for error in _validator().iter_errors(doc))
    assert fields == (["age_identity", "age_recipient"] if truncated else [])


def test_observability_secret_authorities_are_versioned_and_distinct(example_doc, schema):
    for name in ("observability_secrets", "observability_kuma_secrets", "observability_deadman_secrets"):
        assert example_doc[name]["schema_version"] == 1
        assert schema["properties"][name]["properties"]["schema_version"] == {"const": 1}


@pytest.mark.parametrize("fault", ["primary-bot", "primary-ca", "primary-certificate", "duplicate-token", "duplicate-check", "duplicate-binding"])
def test_kuma_credential_isolation_rejects_reused_authority(tmp_path, fault):
    doc = yaml.safe_load(PLAIN_FIXTURE.read_text())
    kuma = doc["observability_kuma_secrets"]
    if fault == "primary-bot":
        kuma["telegram"]["bot_token"] = doc["observability_secrets"]["telegram"]["bot_token"]
    elif fault == "primary-ca":
        kuma["tls"]["ca_pem"] = doc["observability_secrets"]["receiver_ca_pem"]
    elif fault == "primary-certificate":
        kuma["tls"]["server_cert_pem"] = doc["observability_secrets"]["ingress_certificate_pem"]
    elif fault == "duplicate-token":
        kuma["push_monitors"][1]["token"] = kuma["push_monitors"][0]["token"]
    elif fault == "duplicate-check":
        kuma["push_monitors"][1]["check_id"] = kuma["push_monitors"][0]["check_id"]
    else:
        kuma["push_monitors"][1]["kind"] = "node"
    result = _validate_cli_with_selector(doc, tmp_path, enabled=True)
    assert result.returncode == 1
    assert "duplicate" in result.stderr
    assert kuma["telegram"]["bot_token"] not in result.stderr
    assert kuma["push_monitors"][0]["token"] not in result.stderr


@pytest.mark.parametrize("field", ["ca_pem", "server_cert_pem", "server_key_pem"])
def test_kuma_tls_requires_complete_authority(example_doc, field):
    doc = deepcopy(example_doc)
    del doc["observability_kuma_secrets"]["tls"][field]
    assert list(_validator().iter_errors(doc))


@pytest.mark.parametrize("field", ["ca_pem", "server_cert_pem", "server_key_pem"])
def test_deadman_pulse_tls_requires_complete_authority(example_doc, field):
    doc = deepcopy(example_doc)
    del doc["observability_deadman_secrets"]["pulse_tls"][field]

    assert list(_validator().iter_errors(doc))


@pytest.fixture
def silence_doc(filled):
    filled["observability_secrets"] = {
        "schema_version": 1,
        "receiver_ca_pem": _fake_private_key("A"),
        "ingress_certificate_pem": _fake_private_key("B"),
        "ingress_private_key_pem": _fake_private_key("C"),
        "senders": [
            {
                "node_id": "node-a",
                "certificate_pem": _fake_private_key("D"),
                "private_key_pem": _fake_private_key("E"),
            }
        ],
        "telegram": {
            "bot_token": "f" * 64,
            "chat_id": "-1001234567890",
            "relay_auth_token": "d" * 64,
        },
        "silence_gateway": {
            "operators": [{"owner": "operator-a", "token": "a" * 64}],
            "sender_token": "b" * 64,
            "backend_ca_pem": _fake_private_key("F"),
            "backend_server_cert_pem": _fake_private_key("G"),
            "backend_server_key_pem": _fake_private_key("H"),
            "backend_client_cert_pem": _fake_private_key("I"),
            "backend_client_key_pem": _fake_private_key("J"),
        },
    }
    return filled


def test_silence_gateway_complete_credentials_validate_and_block_is_optional(
    silence_doc, tmp_path
):
    result = _validate_cli(silence_doc, tmp_path)
    assert result.returncode == 0, result.stderr
    del silence_doc["observability_secrets"]["silence_gateway"]
    result = _validate_cli(silence_doc, tmp_path)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "mutation",
    [
        "empty",
        "overflow",
        "owner",
        "owner-newline",
        "operator-token",
        "sender-token",
        "relay-auth-token",
        "token-newline",
        "unknown",
        "operator-unknown",
        "pem",
    ],
)
def test_silence_gateway_schema_rejects_malformed_credentials(silence_doc, mutation):
    gateway = silence_doc["observability_secrets"]["silence_gateway"]
    if mutation == "empty":
        gateway["operators"] = []
    elif mutation == "overflow":
        gateway["operators"] *= 33
    elif mutation == "owner":
        gateway["operators"][0]["owner"] = "Invalid Owner"
    elif mutation == "owner-newline":
        gateway["operators"][0]["owner"] += "\n"
    elif mutation == "operator-token":
        gateway["operators"][0]["token"] = "A" * 64
    elif mutation == "sender-token":
        gateway["sender_token"] = "a" * 63
    elif mutation == "relay-auth-token":
        silence_doc["observability_secrets"]["telegram"]["relay_auth_token"] = "D" * 64
    elif mutation == "token-newline":
        gateway["sender_token"] += "\n"
    elif mutation == "unknown":
        gateway["extra"] = "unrecognized"
    elif mutation == "operator-unknown":
        gateway["operators"][0]["extra"] = "unrecognized"
    else:
        gateway["backend_ca_pem"] = "short"
    assert list(_validator().iter_errors(silence_doc))


@pytest.mark.parametrize(
    "field",
    [
        "operators",
        "sender_token",
        "backend_ca_pem",
        "backend_server_cert_pem",
        "backend_server_key_pem",
        "backend_client_cert_pem",
        "backend_client_key_pem",
    ],
)
def test_silence_gateway_schema_requires_complete_block(silence_doc, field):
    del silence_doc["observability_secrets"]["silence_gateway"][field]
    assert list(_validator().iter_errors(silence_doc))


@pytest.mark.parametrize(
    "mutation",
    [
        "owner",
        "operator-token",
        "sender-token",
        "relay-auth-token",
        "relay-auth-operator",
        "relay-auth-bot",
        "receiver-ca",
        "ingress-key",
        "sender-cert",
        "telegram-token",
        "backend-key",
        "rotation",
    ],
)
def test_silence_gateway_reused_authorities_are_rejected_without_values(
    silence_doc, tmp_path, mutation
):
    control = silence_doc["observability_secrets"]
    gateway = control["silence_gateway"]
    gateway["operators"].append({"owner": "operator-b", "token": "c" * 64})
    if mutation == "owner":
        gateway["operators"][1]["owner"] = "operator-a"
    elif mutation == "operator-token":
        gateway["operators"][1]["token"] = gateway["operators"][0]["token"]
    elif mutation == "sender-token":
        gateway["sender_token"] = gateway["operators"][0]["token"]
    elif mutation == "relay-auth-token":
        control["telegram"]["relay_auth_token"] = gateway["sender_token"]
    elif mutation == "relay-auth-operator":
        control["telegram"]["relay_auth_token"] = gateway["operators"][0]["token"]
    elif mutation == "relay-auth-bot":
        control["telegram"]["relay_auth_token"] = control["telegram"]["bot_token"]
    elif mutation == "receiver-ca":
        gateway["backend_ca_pem"] = control["receiver_ca_pem"]
    elif mutation == "ingress-key":
        gateway["backend_server_key_pem"] = control["ingress_private_key_pem"]
    elif mutation == "sender-cert":
        gateway["backend_client_cert_pem"] = control["senders"][0]["certificate_pem"]
    elif mutation == "telegram-token":
        gateway["sender_token"] = control["telegram"]["bot_token"]
    elif mutation == "backend-key":
        gateway["backend_client_key_pem"] = gateway["backend_server_key_pem"]
    else:
        control["rotation"] = {
            "authority": "telegram",
            "next_token": gateway["sender_token"],
            "started_at": "2026-09-04T00:00:00Z",
            "expires_at": "2026-09-04T01:00:00Z",
        }
    result = _validate_cli(silence_doc, tmp_path)
    assert result.returncode == 1
    assert "credential authority" in result.stderr or "duplicate owner" in result.stderr
    for value in [
        gateway["sender_token"],
        *(item["token"] for item in gateway["operators"]),
        *(value for key, value in gateway.items() if key.endswith("_pem")),
    ]:
        assert value not in result.stderr


@pytest.mark.parametrize(
    "mutation",
    [
        "sender-node",
        "sender-certificate",
        "sender-private-key",
        "bot-token",
        "pulse-token",
        "canary-token",
        "ui-password",
    ],
)
def test_observability_duplicate_authority_is_rejected(filled, tmp_path, mutation):
    pem_a = _fake_private_key("A")
    pem_b = _fake_private_key("B")
    cert_a = "-----BEGIN CERTIFICATE-----\n" + "C" * 64 + "\n-----END CERTIFICATE-----\n"
    cert_b = "-----BEGIN CERTIFICATE-----\n" + "D" * 64 + "\n-----END CERTIFICATE-----\n"
    filled["observability_secrets"] = {
        "schema_version": 1,
        "receiver_ca_pem": cert_a,
        "ingress_certificate_pem": cert_b,
        "ingress_private_key_pem": pem_a,
        "senders": [
            {"node_id": "node-a", "certificate_pem": cert_a + "A", "private_key_pem": pem_a + "A"},
            {"node_id": "node-b", "certificate_pem": cert_b + "B", "private_key_pem": pem_b + "B"},
        ],
        "telegram": {
            "bot_token": "primary-bot-token-aaaaaaaa",
            "chat_id": "-100000000001",
            "relay_auth_token": "e" * 64,
        },
        "ui_username": "operator",
        "ui_password": "observability-ui-password-dddddd",
    }
    filled["observability_deadman_secrets"] = {
        "schema_version": 1,
        "pulse_token": "deadman-pulse-token-bbbbbbbb",
        "canary_token": "deadman-canary-token-eeeeeee",
        "pulse_tls": {
            "ca_pem": _fake_private_key("C"),
            "server_cert_pem": _fake_private_key("T"),
            "server_key_pem": _fake_private_key("K"),
        },
        "telegram": {"bot_token": "secondary-bot-token-cccccc", "chat_id": "-100000000002"},
    }
    senders = filled["observability_secrets"]["senders"]
    if mutation == "sender-node":
        senders[1]["node_id"] = senders[0]["node_id"]
    elif mutation == "sender-certificate":
        senders[1]["certificate_pem"] = senders[0]["certificate_pem"]
    elif mutation == "sender-private-key":
        senders[1]["private_key_pem"] = senders[0]["private_key_pem"]
    elif mutation == "bot-token":
        filled["observability_deadman_secrets"]["telegram"]["bot_token"] = filled["observability_secrets"]["telegram"]["bot_token"]
    elif mutation == "pulse-token":
        filled["observability_deadman_secrets"]["pulse_token"] = filled["observability_secrets"]["telegram"]["bot_token"]
    elif mutation == "canary-token":
        filled["observability_deadman_secrets"]["canary_token"] = filled["observability_secrets"]["telegram"]["bot_token"]
    elif mutation == "ui-password":
        filled["observability_secrets"]["ui_password"] = filled["observability_secrets"]["telegram"]["bot_token"]

    result = _validate_cli(filled, tmp_path)

    assert result.returncode == 1
    assert "observability credential authority" in result.stderr


@pytest.mark.parametrize("mutation", ["partial", "parallel", "unbounded"])
def test_observability_rotation_is_single_authority_complete_and_bounded(
    filled, tmp_path, mutation
):
    cert = "-----BEGIN CERTIFICATE-----\n" + "C" * 64 + "\n-----END CERTIFICATE-----\n"
    private = _fake_private_key("P")
    filled["observability_secrets"] = {
        "schema_version": 1,
        "receiver_ca_pem": cert,
        "ingress_certificate_pem": cert + "I",
        "ingress_private_key_pem": private,
        "senders": [
            {"node_id": "node-a", "certificate_pem": cert + "A", "private_key_pem": private + "A"}
        ],
        "telegram": {
            "bot_token": "primary-bot-token-aaaaaaaa",
            "chat_id": "-100000000001",
            "relay_auth_token": "e" * 64,
        },
        "rotation": {
            "authority": "sender",
            "sender_node_id": "node-a",
            "next_certificate_pem": cert + "NEXT",
            "next_private_key_pem": private + "NEXT",
            "started_at": "2026-09-01T00:00:00Z",
            "expires_at": "2026-09-01T06:00:00Z",
        },
    }
    filled["observability_deadman_secrets"] = {
        "schema_version": 1,
        "pulse_token": "deadman-pulse-token-bbbbbbbb",
        "canary_token": "deadman-canary-token-eeeeeee",
        "pulse_tls": {
            "ca_pem": _fake_private_key("C"),
            "server_cert_pem": _fake_private_key("T"),
            "server_key_pem": _fake_private_key("K"),
        },
        "telegram": {"bot_token": "secondary-bot-token-cccccc", "chat_id": "-100000000002"},
    }
    if mutation == "partial":
        del filled["observability_secrets"]["rotation"]["next_private_key_pem"]
    elif mutation == "parallel":
        filled["observability_deadman_secrets"]["rotation"] = {
            "authority": "pulse",
            "next_token": "next-deadman-pulse-token-dddd",
            "started_at": "2026-09-01T00:00:00Z",
            "expires_at": "2026-09-01T06:00:00Z",
        }
    elif mutation == "unbounded":
        filled["observability_secrets"]["rotation"]["expires_at"] = "2026-09-03T00:00:01Z"

    result = _validate_cli(filled, tmp_path)

    assert result.returncode == 1
    assert "observability rotation" in result.stderr


def test_one_bounded_observability_rotation_validates(filled, tmp_path):
    filled["observability_kuma_secrets"] = yaml.safe_load(PLAIN_FIXTURE.read_text())["observability_kuma_secrets"]
    cert = "-----BEGIN CERTIFICATE-----\n" + "C" * 64 + "\n-----END CERTIFICATE-----\n"
    private = _fake_private_key("P")
    filled["observability_secrets"] = {
        "schema_version": 1,
        "receiver_ca_pem": cert,
        "ingress_certificate_pem": cert + "I",
        "ingress_private_key_pem": private,
        "senders": [
            {"node_id": "node-a", "certificate_pem": cert + "A", "private_key_pem": private + "A"}
        ],
        "telegram": {
            "bot_token": "primary-bot-token-aaaaaaaa",
            "chat_id": "-100000000001",
            "relay_auth_token": "e" * 64,
        },
        "rotation": {
            "authority": "sender",
            "sender_node_id": "node-a",
            "next_certificate_pem": cert + "NEXT",
            "next_private_key_pem": private + "NEXT",
            "started_at": "2026-09-01T00:00:00Z",
            "expires_at": "2026-09-01T06:00:00Z",
        },
    }
    filled["observability_deadman_secrets"] = {
        "schema_version": 1,
        "pulse_token": "deadman-pulse-token-bbbbbbbb",
        "canary_token": "deadman-canary-token-eeeeeee",
        "pulse_tls": {
            "ca_pem": _fake_private_key("C"),
            "server_cert_pem": _fake_private_key("T"),
            "server_key_pem": _fake_private_key("K"),
        },
        "telegram": {"bot_token": "secondary-bot-token-cccccc", "chat_id": "-100000000002"},
    }

    result = _validate_cli_with_selector(filled, tmp_path, enabled=True)

    assert result.returncode == 0, result.stderr


def test_strict_disabled_observability_exempts_secret_blocks(filled, tmp_path):
    filled.pop("observability_secrets", None)
    filled.pop("observability_deadman_secrets", None)

    result = _validate_cli_with_selector(filled, tmp_path, enabled=False)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("placeholder", [
    "_".join(("REPLACE", "with", "rotate_cohort_token_output")),
    "[offsite]\naccess_key_id = REPLACE\n",
])
def test_strict_rejects_every_example_placeholder_spelling(filled, tmp_path, placeholder):
    filled.pop("observability_secrets", None)
    filled.pop("observability_deadman_secrets", None)
    filled["backup"]["restic_password"] = placeholder + "x" * 20
    result = _validate_cli_with_selector(filled, tmp_path, enabled=False)
    assert result.returncode == 1
    assert "--strict found 1 unfilled" in result.stderr


@pytest.mark.parametrize(
    "present",
    [None, "observability_secrets", "observability_deadman_secrets"],
)
def test_strict_enabled_observability_requires_both_secret_blocks(
    filled, tmp_path, present
):
    control = {
        "schema_version": 1,
        "receiver_ca_pem": "receiver-ca-material-not-real-000000000000",
        "ingress_certificate_pem": "ingress-cert-material-not-real-0000000000",
        "ingress_private_key_pem": "ingress-key-material-not-real-00000000000",
        "senders": [
            {
                "node_id": "node-a",
                "certificate_pem": "sender-cert-material-not-real-00000000000",
                "private_key_pem": "sender-key-material-not-real-000000000000",
            }
        ],
        "telegram": {
            "bot_token": "primary-bot-token-aaaaaaaa",
            "chat_id": "-100000000001",
            "relay_auth_token": "e" * 64,
        },
    }
    deadman = {
        "schema_version": 1,
        "pulse_token": "deadman-pulse-token-bbbbbbbb",
        "canary_token": "deadman-canary-token-eeeeeee",
        "pulse_tls": {
            "ca_pem": _fake_private_key("C"),
            "server_cert_pem": _fake_private_key("T"),
            "server_key_pem": _fake_private_key("K"),
        },
        "telegram": {
            "bot_token": "secondary-bot-token-cccccc",
            "chat_id": "-100000000002",
        },
    }
    if present == "observability_secrets":
        filled[present] = control
    elif present == "observability_deadman_secrets":
        filled[present] = deadman

    result = _validate_cli_with_selector(filled, tmp_path, enabled=True)

    assert result.returncode == 1
    assert "observability secrets required when enabled" in result.stderr


@pytest.mark.parametrize("field", ["ui_username", "ui_password"])
def test_observability_ui_credentials_are_complete_when_enabled(
    filled, tmp_path, field
):
    cert = "-----BEGIN CERTIFICATE-----\n" + "C" * 64 + "\n-----END CERTIFICATE-----\n"
    private = _fake_private_key("P")
    filled["observability_secrets"] = {
        "schema_version": 1,
        "receiver_ca_pem": cert,
        "ingress_certificate_pem": cert + "I",
        "ingress_private_key_pem": private,
        "senders": [
            {
                "node_id": "node-a",
                "certificate_pem": cert + "A",
                "private_key_pem": private + "A",
            }
        ],
        "telegram": {
            "bot_token": "primary-bot-token-aaaaaaaa",
            "chat_id": "-100000000001",
            "relay_auth_token": "e" * 64,
        },
        field: "operator" if field == "ui_username" else "ui-password-aaaaaaaaaaaa",
    }

    result = _validate_cli(filled, tmp_path)

    assert result.returncode == 1
    assert "observability UI credentials" in result.stderr


def test_awg_evidence_example_covers_every_schema_secret(example_doc, schema):
    contract = schema["properties"]["real_vps_awg_nat_secrets"]

    assert set(example_doc["real_vps_awg_nat_secrets"]) == set(contract["required"])


def test_awg_evidence_secret_block_rejects_missing_value(example_doc):
    doc = deepcopy(example_doc)
    del doc["real_vps_awg_nat_secrets"]["sentinel_ssh_private_key"]

    assert list(_validator().iter_errors(doc))


def test_filled_validates_strict_via_cli(filled, tmp_path):
    p = tmp_path / "filled.yaml"
    p.write_text(yaml.safe_dump(filled))
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), str(p), "--strict", "--environment", "prod"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_hysteria_masquerade_requires_https(filled, tmp_path):
    doc = deepcopy(filled)
    doc["hysteria"]["masquerade_url"] = "http://vpn.example.com"

    proc = _validate_cli(doc, tmp_path)

    assert proc.returncode == 1
    assert "hysteria.masquerade_url" in proc.stderr


def test_hysteria_devices_require_distinct_passwords(filled, tmp_path):
    password = "synthetic-password-never-printed"
    filled["hysteria"]["clients"] = [
        {"name": "first-device", "password": password},
        {"name": "second-device", "password": password},
    ]
    result = _validate_cli(filled, tmp_path)
    assert result.returncode == 1
    assert "hysteria.clients: duplicate device password" in result.stderr
    assert password not in result.stdout + result.stderr


@pytest.mark.parametrize(("field", "value", "constraint"), [
    ("rate_limit", "5r/m\n", "pattern"),
    ("rate_burst", 4.0, "type"),
])
def test_secrets_cli_requires_exact_scalar_forms(filled, tmp_path, field, value, constraint):
    filled.setdefault("subscription", {})[field] = value
    proc = _validate_cli(filled, tmp_path)
    assert proc.returncode == 1
    assert f"subscription.{field}: failed {constraint} constraint" in proc.stderr


@pytest.mark.parametrize("password", [None, "", "fixture-obfuscation-password"])
def test_hysteria_schema_admits_salamander_only_with_password(filled, password):
    hysteria = filled["hysteria"]
    hysteria["salamander_enabled"] = True
    if password is None:
        hysteria.pop("salamander_password", None)
    else:
        hysteria["salamander_password"] = password
    assert _validator().is_valid(filled) is bool(password)


def test_plaintext_secrets_fixture_covers_required_hysteria_masquerade_url():
    fixture = yaml.safe_load(PLAIN_FIXTURE.read_text())

    assert fixture["hysteria"]["masquerade_url"] == "https://vpn.example.com:8443"
    assert list(_validator().iter_errors(fixture)) == []


def test_example_fails_strict_via_cli():
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), str(EXAMPLE), "--strict", "--environment", "prod"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 1
    assert "REPLACE_WITH" in proc.stderr


@pytest.mark.parametrize(
    "drop_path",
    [
        ("xray",),
        ("hysteria",),
        ("nginx_xhttp",),
        ("amneziawg_secrets",),
        ("backup",),
        ("watchdog_secrets",),
    ],
)
def test_dropping_required_top_level_fails(filled, drop_path):
    v = _validator()
    doc = filled
    target = doc
    for k in drop_path[:-1]:
        target = target[k]
    del target[drop_path[-1]]
    errs = list(v.iter_errors(doc))
    assert errs, f"dropping {'.'.join(map(str, drop_path))} must fail validation"


@pytest.mark.parametrize(
    "drop_path",
    [
        ("xray", "reality_private_key"),
        ("xray", "reality_public_key"),
        ("xray", "target"),
        ("xray", "clients"),
        ("hysteria", "linux_amd64_sha256"),
        ("amneziawg_secrets", "instances", 0, "h1"),
        ("amneziawg_secrets", "instances", 0, "peers"),
        ("backup", "restic_password"),
        ("watchdog_secrets", "ntfy_topic"),
    ],
)
def test_dropping_required_nested_fails(filled, drop_path):
    v = _validator()
    doc = filled
    target = doc
    for k in drop_path[:-1]:
        target = target[k]
    del target[drop_path[-1]]
    errs = list(v.iter_errors(doc))
    assert errs, f"dropping {'.'.join(map(str, drop_path))} must fail validation"


def test_bad_sha256_rejected(filled):
    v = _validator()
    filled["xray"]["linux_amd64_sha256"] = "nope"
    errs = list(v.iter_errors(filled))
    assert errs


def test_bad_uuid_rejected(filled):
    v = _validator()
    filled["xray"]["clients"][0]["uuid"] = "not-a-uuid"
    errs = list(v.iter_errors(filled))
    assert errs


def test_cascade_proxy_password_rejects_json_significant_characters(example_doc):
    example_doc["cascade_secrets"]["classifier_proxy_password"] = 'unsafe"password' + "x" * 40
    errors = list(_validator().iter_errors(example_doc))

    assert errors


def test_bad_version_rejected(filled):
    v = _validator()
    filled["xray"]["version"] = "latest"
    errs = list(v.iter_errors(filled))
    assert errs


def test_bandwidth_unit_required(filled):
    v = _validator()
    filled["hysteria"]["bandwidth_up"] = "100"
    errs = list(v.iter_errors(filled))
    assert errs


def test_allowed_ips_must_be_cidrish(filled):
    v = _validator()
    filled["amneziawg_secrets"]["instances"][0]["peers"][0]["allowed_ips"]["ipv4"] = "wat"
    errs = list(v.iter_errors(filled))
    assert errs


def _validate_cli(doc, tmp_path):
    path = tmp_path / "secrets.yaml"
    path.write_text(yaml.safe_dump(doc))
    return subprocess.run(
        [sys.executable, str(VALIDATOR), str(path), "--strict", "--environment", "prod"],
        capture_output=True,
        text=True,
    )


def _validate_cli_with_selector(doc, tmp_path, *, enabled):
    root = tmp_path / "selector-repo"
    (root / "scripts").mkdir(parents=True)
    (root / "secrets").mkdir()
    (root / "ansible" / "group_vars").mkdir(parents=True)
    shutil.copyfile(VALIDATOR, root / "scripts" / "validate-secrets.py")
    shutil.copyfile(REPO_ROOT / "scripts" / "transport_semantics.py", root / "scripts" / "transport_semantics.py")
    shutil.copyfile(REPO_ROOT / "scripts" / "awg_device_binding.py", root / "scripts" / "awg_device_binding.py")
    shutil.copyfile(REPO_ROOT / "scripts" / "secrets_document_schema.py", root / "scripts" / "secrets_document_schema.py")
    shutil.copyfile(SCHEMA, root / "secrets" / "schema.json")
    (root / "ansible" / "group_vars" / "all.yml").write_text(
        yaml.safe_dump(
            {
                "observability_contract": {
                    "enabled_environments": ["staging"] if enabled else [],
                    "schema_version": 1,
                    "credential_mode": "systemd",
                }
            }
        )
    )
    target = root / "secrets.yaml"
    target.write_text(yaml.safe_dump(doc))
    return subprocess.run(
        [sys.executable, str(root / "scripts" / "validate-secrets.py"), str(target),
         "--strict", "--environment", "staging"],
        capture_output=True,
        text=True,
    )


def test_unknown_fields_are_rejected_at_root_and_nested_levels(filled):
    root_unknown = deepcopy(filled)
    root_unknown["typo"] = "value"
    nested_unknown = deepcopy(filled)
    nested_unknown["xray"]["typo"] = "value"
    cohort_unknown = deepcopy(filled)
    cohort_unknown["xray"]["cohorts"] = [
        {"name": "primary", "port": 443, "flow_mode": "vision", "typo": "value"}
    ]
    validator = _validator()

    assert list(validator.iter_errors(root_unknown))
    assert list(validator.iter_errors(nested_unknown))
    assert list(validator.iter_errors(cohort_unknown))


def test_duplicate_client_identity_is_rejected(filled, tmp_path):
    doc = deepcopy(filled)
    doc["xray"]["clients"].append(deepcopy(doc["xray"]["clients"][0]))

    proc = _validate_cli(doc, tmp_path)

    assert proc.returncode == 1
    assert "duplicate name" in proc.stderr
    assert "duplicate uuid" in proc.stderr
    assert "duplicate short_id" in proc.stderr


def test_cohort_client_reference_must_exist(filled, tmp_path):
    doc = deepcopy(filled)
    doc["xray"]["cohorts"] = [
        {"name": "primary", "port": 443, "flow_mode": "vision", "clients": ["missing"]}
    ]

    proc = _validate_cli(doc, tmp_path)

    assert proc.returncode == 1
    assert "unknown xray client reference" in proc.stderr
    assert "missing" not in proc.stderr


def test_invalid_numeric_cidr_is_rejected_semantically(filled, tmp_path):
    doc = deepcopy(filled)
    doc["amneziawg_secrets"]["instances"][0]["peers"][0]["allowed_ips"]["ipv4"] = "999.66.66.2/32"

    proc = _validate_cli(doc, tmp_path)

    assert proc.returncode == 1
    assert "canonical family prefix" in proc.stderr


def test_awg_peer_public_keys_must_be_unique(filled, tmp_path):
    doc = deepcopy(filled)
    peer = deepcopy(doc["amneziawg_secrets"]["instances"][0]["peers"][0])
    peer["name"] = "laptop"
    peer["allowed_ips"] = {"ipv4": "10.66.66.3/32", "ipv6": "fd42:42:42::3/128"}
    doc["amneziawg_secrets"]["instances"][0]["peers"].append(peer)

    proc = _validate_cli(doc, tmp_path)

    assert proc.returncode == 1
    assert "duplicate public_key" in proc.stderr
    assert peer["public_key"] not in proc.stderr


def test_awg_instance_cidr_is_validated_semantically(filled, tmp_path):
    doc = deepcopy(filled)
    source = doc["amneziawg_secrets"]["instances"][0]
    doc["amneziawg_secrets"]["instances"] = [{"wire_profile": "awg-3.1-ranges-v1",
        "name": "awg1",
        "listen_port": 51820,
        "address_v4": "999.66.66.1/24",
        "address_v6": "fd42:42:42::1/64",
        "server_private_key": source["server_private_key"],
        "jc": source["jc"], "jmin": source["jmin"], "jmax": source["jmax"],
        "s1": source["s1"], "s2": source["s2"],
        "h1": source["h1"], "h2": source["h2"], "h3": source["h3"], "h4": source["h4"],
        "peers": source["peers"],
    }]

    proc = _validate_cli(doc, tmp_path)

    assert proc.returncode == 1
    assert "instances.0.address_v4" in proc.stderr


def _registry_entry(**overrides):
    entry = {
        "status": "delivered",
        "issued_at": "2026-08-23T12:00:00Z",
        "formats": ["ripdpi"],
        "hosts": ["upcloud:prod", "scaleway:prod"],
        "cohorts": [],
        "token_hash_prefix": "9f86d081",
        "token_expires": "2026-12-31",
        "awg_public_key_fingerprint": "REPLACE_" + "WITH_AWG_KEY_FINGERPRINT",
        "awg_private_key": base64.b64encode(bytes([8]) * 32).decode(),
        "awg_delivery_host": "",
        "awg_binding": {"provider": "upcloud", "environment": "prod", "instance": "awg0"},
        "last_payload_identity": {},
    }
    entry.update(overrides)
    return entry


def test_registry_entry_validates(filled):
    filled["client_registry"] = {"phone": _registry_entry()}
    errors = list(_validator().iter_errors(filled))
    assert not [e for e in errors if e.absolute_path[0] == "client_registry"]


def test_registry_missing_field_names_device(filled):
    entry = _registry_entry()
    del entry["token_hash_prefix"]
    filled["client_registry"] = {"phone": entry}
    errors = [
        e for e in _validator().iter_errors(filled)
        if e.absolute_path and e.absolute_path[0] == "client_registry"
    ]
    assert any("phone" in ".".join(str(p) for p in e.absolute_path) for e in errors)


def test_registry_rejects_unknown_status_and_format(filled):
    filled["client_registry"] = {
        "phone": _registry_entry(status="forgotten"),
    }
    assert list(_validator().iter_errors(filled))
    filled["client_registry"] = {"phone": _registry_entry(formats=["yaml"])}
    assert list(_validator().iter_errors(filled))


def test_registry_token_prefix_must_be_8_hex_or_empty(filled):
    for bad in ("9f86d0", "z" * 8, "9f86d0818"):
        filled["client_registry"] = {"phone": _registry_entry(token_hash_prefix=bad)}
        assert list(_validator().iter_errors(filled)), bad
    filled["client_registry"] = {"phone": _registry_entry(token_hash_prefix="")}
    assert not [
        e for e in _validator().iter_errors(filled)
        if e.absolute_path and e.absolute_path[0] == "client_registry"
    ]


def test_registry_fingerprint_placeholder_is_schema_valid(filled):
    filled["client_registry"] = {"phone": _registry_entry()}
    assert not [
        e for e in _validator().iter_errors(filled)
        if e.absolute_path and e.absolute_path[0] == "client_registry"
    ]


def _run_validator_on(doc: dict, tmp_path):
    path = tmp_path / "doc.yaml"
    path.write_text(yaml.safe_dump(doc))
    import os

    return subprocess.run(
        ["python3", str(VALIDATOR), str(path)],
        capture_output=True, text=True,
        env={**os.environ, "VPN_SECRETS_FILE": ""},
    )


def test_registry_semantic_mismatch_fails_naming_device(filled, tmp_path):
    filled["client_registry"] = {
        "phone": _registry_entry(awg_public_key_fingerprint="sha256:" + "0" * 16)
    }
    result = _run_validator_on(filled, tmp_path)
    assert result.returncode == 1
    assert "client_registry.phone.awg_binding" in result.stderr


def test_registry_semantic_match_passes(filled, tmp_path):
    import hashlib

    from awg_client import public_key
    pubkey = public_key(base64.b64encode(bytes([8]) * 32).decode())
    filled['amneziawg_secrets']['instances'][0]['peers'][0]['public_key'] = pubkey
    good = "sha256:" + hashlib.sha256(pubkey.encode()).hexdigest()[:16]
    filled["client_registry"] = {
        "phone": _registry_entry(awg_public_key_fingerprint=good)
    }
    result = _run_validator_on(filled, tmp_path)
    assert result.returncode == 0, result.stderr


def test_example_file_contains_client_registry_block(example_doc):
    assert isinstance(example_doc.get("client_registry"), dict)


def test_coverage_checker_requires_client_registry():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "check_secrets_coverage", REPO_ROOT / "scripts" / "check-secrets-coverage.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert "client_registry" in module.EXPECTED_SECRET_TOPLEVEL


@pytest.mark.parametrize('retained_instance', [None, 0, 1])
def test_unbound_awg_registry_requires_device_absent_from_every_instance(filled, tmp_path, retained_instance):
    instances = filled['amneziawg_secrets']['instances']
    extra = deepcopy(instances[0])
    extra.update(name='awg1', listen_port=51821, address_v4='10.67.67.1/24',
                 address_v6='fd42:43::1/64', server_private_key=base64.b64encode(bytes([77]) * 32).decode(), peers=[])
    instances.append(extra)
    peer = instances[0]['peers'].pop(0)
    if retained_instance is not None:
        peer['allowed_ips'] = {'ipv4': ('10.66.66.2/32', '10.67.67.2/32')[retained_instance], 'ipv6': ('fd42:42:42::2/128', 'fd42:43:43::2/128')[retained_instance]}
        instances[retained_instance]['peers'].append(peer)
    filled['client_registry'] = {'phone': _registry_entry(awg_binding=None, awg_private_key='', awg_public_key_fingerprint='')}
    result = _run_validator_on(filled, tmp_path)
    assert result.returncode == (0 if retained_instance is None else 1), result.stderr
    if retained_instance is not None:
        assert 'client_registry.phone.awg_binding' in result.stderr
        assert 'retained' in result.stderr


@pytest.mark.parametrize('name', ['0awg', 'awg.0', 'a' * 15])
def test_binding_accepts_same_instance_names_as_runtime(filled, tmp_path, name):
    import hashlib
    from awg_client import public_key
    private = base64.b64encode(bytes([8]) * 32).decode()
    pubkey = public_key(private)
    instance = filled['amneziawg_secrets']['instances'][0]
    instance['name'] = name
    instance['peers'][0]['public_key'] = pubkey
    filled['client_registry'] = {'phone': _registry_entry(
        awg_binding={'provider': 'upcloud', 'environment': 'prod', 'instance': name},
        awg_public_key_fingerprint='sha256:' + hashlib.sha256(pubkey.encode()).hexdigest()[:16])}
    result = _run_validator_on(filled, tmp_path)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('name', ['-awg', '.awg', 'a' * 16, 'awg0\n'])
def test_instance_binding_name_boundaries_are_shared(filled, name):
    filled['amneziawg_secrets']['instances'][0]['name'] = name
    filled['client_registry'] = {'phone': _registry_entry(
        awg_binding={'provider': 'upcloud', 'environment': 'prod', 'instance': name})}
    paths = [tuple(error.absolute_path) for error in _validator().iter_errors(filled)]
    assert ('client_registry', 'phone', 'awg_binding') in paths
    assert ('amneziawg_secrets', 'instances', 0, 'name') in paths


@pytest.mark.parametrize('registry', ['absent', 'empty', 'other'])
@pytest.mark.parametrize('kind', ['device', 'routed'])
def test_every_device_peer_requires_registry_authority(filled, tmp_path, registry, kind):
    filled.pop('client_registry', None)
    filled['amneziawg_secrets']['instances'][0]['peers'][0]['address_kind'] = kind
    if registry == 'empty':
        filled['client_registry'] = {}
    elif registry == 'other':
        filled['client_registry'] = {'other': _registry_entry(awg_binding=None, awg_private_key='', awg_public_key_fingerprint='')}
    result = _run_validator_on(filled, tmp_path)
    assert result.returncode == (1 if kind == 'device' else 0), result.stderr
    if kind == 'device':
        assert 'device peer requires registry binding' in result.stderr


def test_encrypted_native_fixture_has_complete_device_authority():
    from test_awg_device_binding import document
    spec = importlib.util.spec_from_file_location('fixture_registry_validator', VALIDATOR)
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    assert validator.registry_errors(document()) == []


@pytest.mark.parametrize('case', ['panel', 'telegram', 'delivery', 'bot', 'primary-bot'])
def test_panel_only_schema_excludes_notification_credentials_and_delivery(filled, case):
    import jsonschema
    document = deepcopy(filled)
    fixture = yaml.safe_load(PLAIN_FIXTURE.read_text())
    document.update({key: fixture[key] for key in ('observability_secrets', 'observability_kuma_secrets')})
    kuma = document['observability_kuma_secrets']
    kuma['notification_mode'] = 'panel-only'
    kuma.pop('telegram', None)
    document['observability_secrets'].pop('telegram', None)
    kuma['push_monitors'] = [item for item in kuma['push_monitors'] if item['kind'] != 'delivery']
    if case == 'telegram': kuma['notification_mode'] = 'telegram'
    elif case == 'delivery': kuma['push_monitors'].append({'check_id': 'delivery', 'node_id': 'node-a', 'kind': 'delivery', 'token': 'a'*32})
    elif case == 'bot': kuma['telegram'] = {'bot_token': 'b'*32, 'chat_id': '123456789'}
    elif case == 'primary-bot': document['observability_secrets']['telegram'] = {'bot_token': 'b'*32, 'chat_id': '123456789', 'relay_auth_token': 'a'*64}
    errors = list(jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text())).iter_errors(document))
    assert bool(errors) is (case != 'panel')


PUBLISHED_AWG_SET = {"jc": 4, "jmin": 40, "jmax": 70, "s1": 50, "s2": 100}


@pytest.mark.parametrize(("change", "location"), [
    ({"listen_port": 51820}, "amneziawg_secrets.instances.0.listen_port: production refuses the WireGuard default port"),
    (PUBLISHED_AWG_SET, "amneziawg_secrets.instances.0: production refuses the published junk or padding values"),
], ids=["wireguard-default-port", "published-value-set"])
def test_strict_production_refuses_published_awg_values_and_staging_keeps_them(filled, tmp_path, change, location):
    filled["amneziawg_secrets"]["instances"][0].update(change)
    production = _validate_cli(filled, tmp_path)
    assert production.returncode == 1
    assert location in production.stderr and "then redeliver every device configuration" in production.stderr
    staging = _validate_cli_with_selector(filled, tmp_path, enabled=False)
    assert staging.returncode == 0, staging.stderr


@pytest.mark.parametrize("key", ["jc", "jmin", "jmax", "s1", "s2", "listen_port"])
def test_every_document_requires_explicit_awg_shape_values(filled, tmp_path, key):
    del filled["amneziawg_secrets"]["instances"][0][key]
    result = _validate_cli(filled, tmp_path)
    assert result.returncode == 1
    assert "amneziawg_secrets.instances.0: failed required constraint" in result.stderr


def test_xhttp_path_needs_a_slash_and_sixteen_more_characters(filled, tmp_path):
    def errors():
        return [e for e in _validator().iter_errors(filled) if list(e.absolute_path) == ["xray", "xhttp_path"]]

    for short in ("/api", "/app-sync", "/5f3a9c0e1b7d4a2"):
        filled["xray"]["xhttp_path"] = short
        assert errors(), short
    assert _validate_cli(filled, tmp_path).returncode != 0
    filled["xray"]["xhttp_path"] = "/5f3a9c0e1b7d4a26"
    assert not errors()


def test_xhttp_path_minimum_spares_device_operation_records(filled, tmp_path):
    earlier = copy.deepcopy(filled)
    earlier["xray"]["xhttp_path"] = "/app-sync"
    filled["device_operations"] = {"op-1": {"after": {"upcloud:prod": earlier}}}
    reported = _validate_cli(filled, tmp_path).stderr
    assert "device_operations.op-1" in reported
    assert "xray.xhttp_path" not in reported
    filled["xray"]["xhttp_path"] = "/app-sync"
    assert "  xray.xhttp_path: failed minLength constraint" in _validate_cli(filled, tmp_path).stderr


@pytest.mark.parametrize("fault", ["crossed", "padded", "short", "noncanonical", "missing"])
def test_strict_reality_pair_and_private_export_refuse_invalid_keys(filled, tmp_path, fault):
    import base64
    import client_payload
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    xray = filled["xray"]
    if fault == "missing":
        del xray["reality_private_key"]
    elif fault == "crossed":
        public = X25519PrivateKey.generate().public_key().public_bytes_raw()
        xray["reality_public_key"] = base64.urlsafe_b64encode(public).decode().rstrip("=")
    elif fault == "short":
        xray["reality_private_key"] = xray["reality_private_key"][:-1]
    elif fault == "noncanonical":
        xray["reality_private_key"] = xray["reality_private_key"][:-1] + "9"
    else:
        xray["reality_public_key"] += "="
    result = _validate_cli(filled, tmp_path)
    expected = "xray: failed required constraint" if fault == "missing" else "xray.reality_"
    assert result.returncode == 1 and expected in result.stderr
    assert xray["reality_public_key"] not in result.stdout + result.stderr
    selected = client_payload.options("singbox", hosts=["upcloud:prod"], cohorts=["p0-minimal"])
    path = str(tmp_path / "input")
    with pytest.raises(ValueError, match="invalid-transport-input"):
        client_payload.materialize("phone", selected, documents={path: filled}, source_paths=[path],
                                   endpoints={"upcloud:prod": "192.0.2.1"}, private_only=True)
