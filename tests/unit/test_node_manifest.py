"""Tests for the node capability manifest template."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from vpn_maps import complete_vpn

REPO_ROOT = Path(__file__).resolve().parents[2]
CTR = REPO_ROOT / "scripts" / "check-templates-render.py"
LISTENER_TEMPLATE = REPO_ROOT / "ansible" / "templates" / "listener-manifest.json.j2"
NODE_TEMPLATE = REPO_ROOT / "ansible" / "roles" / "node_manifest" / "templates" / "manifest.json.j2"
NODE_TASKS = REPO_ROOT / "ansible" / "roles" / "node_manifest" / "tasks" / "main.yml"


def test_node_manifest_prefers_per_host_fleet_labels() -> None:
    tasks = NODE_TASKS.read_text()

    assert 'node_manifest_environment: "{{ env | default(lookup(\'env\', \'ENV\'), true) }}"' in tasks
    assert 'node_manifest_provider: "{{ provider | default(lookup(\'env\', \'PROVIDER\'), true) }}"' in tasks
    assert 'node_manifest_host_class: "{{ observability_host_class | default(\'vpn\', true) }}"' in tasks

_ctr_spec = importlib.util.spec_from_file_location("check_templates_render", CTR)
ctr = importlib.util.module_from_spec(_ctr_spec)
sys.modules[_ctr_spec.name] = ctr
_ctr_spec.loader.exec_module(ctr)


def _render_manifest(vars_: dict | None = None) -> dict:
    merged = ctr.merge_render_vars()
    merged.update({
        "inventory_hostname": "vpn-test",
        "node_manifest_environment": "prod",
        "node_manifest_provider": "upcloud",
        "node_manifest_host_class": "vpn",
        "node_manifest_source_revision": "1" * 40,
        "node_manifest_deployable_digest": "2" * 64,
    })
    merged["ansible_facts"] = {**merged["ansible_facts"], "hostname": "vpn-test"}
    if vars_:
        merged.update(vars_)
    if not vars_ or "public_listener_manifest" not in vars_:
        merged["public_listener_manifest"] = json.loads(
            ctr.render_template(LISTENER_TEMPLATE, merged)
        )
    return json.loads(ctr.render_template(NODE_TEMPLATE, merged))


def test_default_manifest_contract():
    manifest = _render_manifest()
    assert manifest["schema_version"] == 2
    assert manifest["source_revision"] == "1" * 40
    assert manifest["deployable_digest"] == "2" * 64
    assert manifest["hostname"] == "vpn-test"
    assert manifest["environment"] == "prod"
    assert manifest["provider"] == "upcloud"
    assert manifest["host_class"] == "vpn"
    assert set(manifest) == {
        "schema_version",
        "source_revision",
        "deployable_digest",
        "hostname",
        "environment",
        "provider",
        "host_class",
        "enabled_transports",
        "public_listeners",
        "security_controls",
        "recovery",
    }
    assert "xray-reality" in manifest["enabled_transports"]
    assert "nginx-xhttp" in manifest["enabled_transports"]
    assert "hysteria2" in manifest["enabled_transports"]
    assert "amneziawg" in manifest["enabled_transports"]
    assert {"proto": "tcp", "port": 443, "role": "xray"} in manifest["public_listeners"]
    assert manifest["security_controls"]["ssh_strict"] is True
    assert manifest["security_controls"]["firewall_egress_policy"] == "permissive"
    assert manifest["recovery"]["backup"]["enabled"] is True
    assert "/etc/xray/config.json.prev" in manifest["recovery"]["rollback_artifacts"]


def test_subscription_only_manifest_skips_transport_roles():
    manifest = _render_manifest({
        "vpn_subscription_only": True,
        "vpn": complete_vpn(**{
            "enable_xray_reality": True,
            "enable_nginx_xhttp": True,
            "enable_hysteria": True,
            "enable_amneziawg": True,
            "enable_subscription_host": False,
        }),
    })
    assert manifest["enabled_transports"] == ["subscription-host"]
    assert manifest["public_listeners"] == [{"proto": "tcp", "port": 8444, "role": "subscription-host"}]


def test_observability_host_manifest_records_class_without_vpn_transports():
    manifest = _render_manifest(
        {
            "node_manifest_host_class": "control-plane",
            "vpn": complete_vpn(**{
                "enable_xray_reality": False,
                "enable_nginx_xhttp": False,
                "enable_hysteria": False,
                "enable_amneziawg": False,
                "enable_subscription_host": False,
            }),
            "public_listener_manifest": [
                {
                    "role": "observability-ingest",
                    "protocol": "tcp",
                    "port": 9443,
                    "enabled": True,
                }
            ],
        }
    )

    assert manifest["host_class"] == "control-plane"
    assert manifest["enabled_transports"] == []
    assert manifest["public_listeners"] == [
        {"proto": "tcp", "port": 9443, "role": "observability-ingest"}
    ]


def test_manifest_does_not_emit_obvious_secret_material():
    text = json.dumps(_render_manifest(), sort_keys=True).lower()
    forbidden = [
        "uuid",
        "shortid",
        "private_key",
        "privatekey",
        "password",
        "token",
        "subscription_url",
        "cert_pem",
        "client",
        "peer",
    ]
    assert not any(word in text for word in forbidden)
