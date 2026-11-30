"""Tests for scripts/check-deploy-profile.py — the role-tier deploy guard.

Verifies the live repo is clean and that every violation class the guard
exists to catch (research role in a family profile, inherited-from-all.yml
enable, missing allowlist opt-in, forbidden override in a family profile,
manifest drift, unknown toggle) produces a finding.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import re

from jinja2 import Environment, StrictUndefined
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check-deploy-profile.py"

_spec = importlib.util.spec_from_file_location("check_deploy_profile", SCRIPT)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


# ---------------------------------------------------------------------------
# Live repo
# ---------------------------------------------------------------------------

def test_live_repo_is_clean():
    assert guard.check(REPO_ROOT) == []


def test_ordinary_playbook_toggle_defaults_match_declared_surface():
    defaults = yaml.safe_load((REPO_ROOT / "ansible/group_vars/all.yml").read_text())["vpn"]
    pattern = re.compile(r"vpn\.(enable_\w+)\s*\|\s*default\(\s*(true|false)\s*\)")
    environment = Environment(undefined=StrictUndefined, autoescape=True)

    def scalars(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from scalars(item)
        elif isinstance(value, list):
            for item in value:
                yield from scalars(item)

    failures = []
    # The backup-configure assertion is a fail-closed prerequisite, not a
    # transport selector. Its missing-input rejection must not be relaxed.
    for name in ("site", "verify", "smoke-test", "os-maintenance", "rotate-credentials", "diff-secrets"):
        source = yaml.safe_load((REPO_ROOT / f"ansible/playbooks/{name}.yml").read_text())
        matches = [match for text in scalars(source) for match in pattern.finditer(text)]
        assert matches, name
        for match in matches:
            key = match[1]
            if key not in defaults:
                failures.append(f"{name}: undeclared {key}")
                continue
            evaluate = environment.compile_expression(match[0])
            # A cohort's vpn mapping replaces all.yml; an omitted key reaches
            # the source default, while explicitly true/false must be preserved.
            if evaluate(vpn={}) is not defaults[key]:
                failures.append(f"{name}: {match[0]} disagrees with {defaults[key]}")
            for explicit in (False, True):
                assert evaluate(vpn={key: explicit}) is explicit, (name, key, explicit)
    assert failures == []


def test_live_manifest_covers_every_role():
    tiers = yaml.safe_load((REPO_ROOT / "ansible" / "role-tiers.yml").read_text())["tiers"]
    on_disk = {p.name for p in (REPO_ROOT / "ansible" / "roles").iterdir() if p.is_dir()}
    assert set(tiers) == on_disk


def test_live_family_profile_list_includes_explicit_profiles():
    manifest = yaml.safe_load((REPO_ROOT / "ansible" / "role-tiers.yml").read_text())
    family_profiles = set(manifest["family_profiles"])
    assert {
        "group_vars/vpn-p0-minimal.yml",
        "group_vars/vpn-p0-self-steal.yml",
        "group_vars/vpn-family-standard.yml",
        "group_vars/vpn-device-full.yml",
        "group_vars/vpn-device-full-tailnet.yml",
        "group_vars/vpn-p1-web.yml",
        "group_vars/vpn-p2-udp.yml",
        "group_vars/vpn-p2-udp-staging.yml",
        "group_vars/vpn-device-full-warp-staging.yml",
        "group_vars/vpn-p0.yml",
        "group_vars/vpn-p1p2.yml",
        "group_vars/vpn-fullstack.yml",
    }.issubset(family_profiles)
    assert "group_vars/vpn-lab.yml" not in family_profiles


def test_live_explicit_profile_surfaces_are_locked():
    group_vars = REPO_ROOT / "ansible" / "group_vars"
    minimal = yaml.safe_load((group_vars / "vpn-p0-minimal.yml").read_text())["vpn"]
    self_steal = yaml.safe_load((group_vars / "vpn-p0-self-steal.yml").read_text())["vpn"]
    standard = yaml.safe_load((group_vars / "vpn-family-standard.yml").read_text())["vpn"]
    device_full = yaml.safe_load((group_vars / "vpn-device-full.yml").read_text())["vpn"]
    p1_web_data = yaml.safe_load((group_vars / "vpn-p1-web.yml").read_text())
    p1_web = p1_web_data["vpn"]
    p2_udp = yaml.safe_load((group_vars / "vpn-p2-udp.yml").read_text())["vpn"]
    lab = yaml.safe_load((group_vars / "vpn-lab.yml").read_text())

    assert minimal["enable_xray_reality"] is True
    assert minimal["enable_nginx_xhttp"] is False
    assert minimal["enable_hysteria"] is False
    assert minimal["enable_amneziawg"] is False

    assert self_steal["enable_xray_reality"] is True
    assert self_steal["enable_reality_self_steal"] is True
    assert self_steal["enable_nginx_xhttp"] is False
    assert self_steal["enable_hysteria"] is False
    assert self_steal["enable_amneziawg"] is False

    assert standard["enable_xray_reality"] is True
    assert standard["enable_nginx_xhttp"] is True
    assert standard["enable_hysteria"] is True
    assert standard["enable_amneziawg"] is False

    assert device_full["enable_xray_reality"] is True
    assert device_full["enable_nginx_xhttp"] is True
    assert device_full["enable_hysteria"] is True
    assert device_full["enable_amneziawg"] is True

    assert p1_web["enable_xray_reality"] is False
    assert p1_web["enable_nginx_xhttp"] is True
    assert p1_web["enable_hysteria"] is False
    assert p1_web["enable_amneziawg"] is False
    assert p1_web["enable_subscription_host"] is False
    assert p1_web_data["nginx_xhttp_public_port"] == 443

    assert p2_udp["enable_xray_reality"] is False
    assert p2_udp["enable_nginx_xhttp"] is False
    assert p2_udp["enable_hysteria"] is True
    assert p2_udp["enable_amneziawg"] is True
    for service_profile in (minimal, p1_web, p2_udp):
        # A wedged nginx, Hysteria or AmneziaWG needs the local watchdog.
        assert service_profile["enable_watchdog"] is (service_profile is not minimal)
        assert service_profile["enable_monitoring"] is True
        assert service_profile["enable_backup"] is True
        assert service_profile["enable_tailnet_management"] is True

    # Disposable staging dry-runs the p2-udp transports with staging secrets only.
    p2_udp_staging = yaml.safe_load((group_vars / "vpn-p2-udp-staging.yml").read_text())
    p2_udp_data = yaml.safe_load((group_vars / "vpn-p2-udp.yml").read_text())
    assert p2_udp_staging["vpn"] == {**p2_udp, "enable_monitoring": False, "enable_watchdog": False,
                                     "enable_backup": False}
    for key in ("hysteria_masquerade_tcp", "hysteria_resource_profile_default"):
        assert p2_udp_staging[key] == p2_udp_data[key]

    # Disposable staging checks the WARP namespace refresh on the device-full transports.
    staging = yaml.safe_load((group_vars / "vpn-device-full-staging.yml").read_text())
    warp_staging = yaml.safe_load((group_vars / "vpn-device-full-warp-staging.yml").read_text())
    assert warp_staging["vpn"] == {**staging["vpn"], "enable_warp_outbound": True,
                                   "warp_outbound_routes": [{"domain": ["full:www.cloudflare.com"]}]}
    assert warp_staging["public_site_canonical_url"] == staging["public_site_canonical_url"]
    warp_defaults = yaml.safe_load((REPO_ROOT / "ansible/roles/warp-outbound/defaults/main.yml").read_text())
    assert warp_staging["warp_outbound"] == {**warp_defaults["warp_outbound"], "package_version": "2026.8.2115.0"}

    assert lab["allow_research_roles"] == []
    assert lab["vpn"]["enable_split_hop_egress"] is False
    assert lab["vpn"]["enable_hysteria_realm"] is False
    assert lab["vpn"]["enable_dns_morph_bridge"] is False


# ---------------------------------------------------------------------------
# Synthetic repo harness
# ---------------------------------------------------------------------------

MANIFEST = {
    "tiers": {
        "baseline": "core",
        "xray": "core",
        "honeypot": "tactical",
        "split-hop-egress": "research",
        "hysteria-realm": "research",
        "cascade-ingress": "exception",
        "cascade-egress": "exception",
    },
    "toggle_role_map": {
        "enable_xray_reality": "xray",
        "enable_honeypot": "honeypot",
        "enable_split_hop_egress": "split-hop-egress",
        "enable_hysteria_realm": "hysteria-realm",
        "enable_cascade_ingress": "cascade-ingress",
        "enable_cascade_egress": "cascade-egress",
    },
    "family_profiles": [
        "group_vars/all.yml",
        "group_vars/vpn-p0-minimal.yml",
        "group_vars/vpn-family-standard.yml",
        "group_vars/vpn-device-full.yml",
        "group_vars/vpn-fullstack.yml",
    ],
}

ALL_OFF = {
    "enable_xray_reality": True,
    "enable_honeypot": False,
    "enable_split_hop_egress": False,
    "enable_hysteria_realm": False,
    "enable_cascade_ingress": False,
    "enable_cascade_egress": False,
}


def _make_repo(tmp_path: Path, *, manifest=None, all_yml=None, extra=None) -> Path:
    """Build a minimal ansible/ tree. `extra` maps rel-path -> yaml dict."""
    ans = tmp_path / "ansible"
    (ans / "roles").mkdir(parents=True)
    for role in (manifest or MANIFEST)["tiers"]:
        (ans / "roles" / role).mkdir()
    (ans / "role-tiers.yml").write_text(yaml.safe_dump(manifest or MANIFEST))
    gv = ans / "group_vars"
    gv.mkdir()
    for rel in (manifest or MANIFEST)["family_profiles"]:
        p = ans / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump({"vpn": all_yml or ALL_OFF}))
    for rel, data in (extra or {}).items():
        p = ans / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data))
    return tmp_path


def test_clean_synthetic_repo_passes(tmp_path):
    assert guard.check(_make_repo(tmp_path)) == []


def test_security_controls_do_not_participate_in_role_tier_guard(tmp_path):
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-fullstack.yml": {
            "vpn": ALL_OFF,
            "security_controls": {
                "ssh_strict": True,
                "ssh_prune_moduli": True,
                "fail2ban": False,
            },
        },
    })
    assert guard.check(root) == []


def test_research_role_enabled_in_family_profile_fails(tmp_path):
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-fullstack.yml": {"vpn": {**ALL_OFF, "enable_split_hop_egress": True}},
    })
    findings = guard.check(root)
    assert any("split-hop-egress" in f and "family profile" in f for f in findings)


def test_research_enabled_via_all_yml_inheritance_fails(tmp_path):
    # all.yml turns it on; vpn-fullstack.yml does not restate it -> inherits true.
    root = _make_repo(tmp_path, all_yml={**ALL_OFF, "enable_hysteria_realm": True})
    findings = guard.check(root)
    # Flagged in BOTH all.yml and the inheriting profile.
    assert sum("hysteria-realm" in f for f in findings) >= 2


def test_research_in_lab_profile_without_allowlist_fails(tmp_path):
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-lab.yml": {"vpn": {**ALL_OFF, "enable_split_hop_egress": True}},
    })
    findings = guard.check(root)
    assert any("split-hop-egress" in f and "allow_research_roles" in f for f in findings)


def test_research_in_lab_profile_with_allowlist_passes(tmp_path):
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-lab.yml": {
            "vpn": {**ALL_OFF, "enable_split_hop_egress": True},
            "allow_research_roles": ["split-hop-egress"],
        },
    })
    assert guard.check(root) == []


def test_exception_enabled_without_per_host_allowlist_fails(tmp_path):
    root = _make_repo(tmp_path, extra={
        "host_vars/candidate-a.yml": {"vpn": {"enable_cascade_ingress": True}},
    })

    findings = guard.check(root)

    assert any("cascade-ingress" in finding and "allow_exception_roles" in finding for finding in findings)


def test_exception_enabled_with_exact_per_host_allowlist_passes(tmp_path):
    root = _make_repo(tmp_path, extra={
        "host_vars/candidate-a.yml": {
            "vpn": {"enable_cascade_ingress": True},
            "allow_exception_roles": ["cascade-ingress"],
        },
    })

    assert guard.check(root) == []


def test_exception_group_allowlist_cannot_replace_per_host_authorization(tmp_path):
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-lab.yml": {
            "vpn": {**ALL_OFF, "enable_cascade_ingress": True},
            "allow_exception_roles": ["cascade-ingress"],
        },
    })

    findings = guard.check(root)

    assert any("only in host_vars" in finding for finding in findings)


def test_bare_exception_group_allowlist_is_forbidden(tmp_path):
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-lab.yml": {
            "vpn": ALL_OFF,
            "allow_exception_roles": ["cascade-ingress"],
        },
    })

    findings = guard.check(root)

    assert any("group-scoped jurisdiction authorization is forbidden" in finding for finding in findings)


def test_exception_role_and_allowlist_are_forbidden_in_family_profile(tmp_path):
    for role in ("cascade-ingress", "cascade-egress"):
        toggle = "enable_" + role.replace("-", "_")
        for enabled, authorized in ((True, False), (False, True), (True, True)):
            profile = {"vpn": {**ALL_OFF, toggle: enabled}}
            if authorized:
                profile["allow_exception_roles"] = [role]
            root = _make_repo(tmp_path / f"{role}-{enabled}-{authorized}", extra={
                "group_vars/vpn-fullstack.yml": profile,
            })
            findings = guard.check(root)
            if enabled:
                assert any(f"EXCEPTION role '{role}'" in finding and "family profile" in finding for finding in findings)
            if authorized:
                assert any("must not set allow_exception_roles" in finding for finding in findings)


def test_allowlist_does_not_cover_a_second_research_role(tmp_path):
    # Allowlisting one research role must not implicitly allow another.
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-lab.yml": {
            "vpn": {**ALL_OFF, "enable_split_hop_egress": True, "enable_hysteria_realm": True},
            "allow_research_roles": ["split-hop-egress"],
        },
    })
    findings = guard.check(root)
    assert any("hysteria-realm" in f for f in findings)
    assert not any("split-hop-egress" in f for f in findings)


def test_override_forbidden_in_family_profile(tmp_path):
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-fullstack.yml": {
            "vpn": ALL_OFF,
            "allow_research_roles": ["split-hop-egress"],
        },
    })
    findings = guard.check(root)
    assert any("must not set allow_research_roles" in f for f in findings)


def test_host_vars_research_enable_is_scanned(tmp_path):
    root = _make_repo(tmp_path, extra={
        "host_vars/node-b.yml": {"vpn": {"enable_split_hop_egress": True}},
    })
    findings = guard.check(root)
    assert any("split-hop-egress" in f and "host_vars" in f for f in findings)


def test_manifest_missing_tier_for_ondisk_role_fails(tmp_path):
    # Build the full repo (creates the honeypot role dir), then rewrite the
    # manifest to drop honeypot's tier — leaving an orphaned role dir.
    root = _make_repo(tmp_path)
    bad = {k: (dict(v) if isinstance(v, dict) else list(v)) for k, v in MANIFEST.items()}
    bad["tiers"] = {k: v for k, v in MANIFEST["tiers"].items() if k != "honeypot"}
    (root / "ansible" / "role-tiers.yml").write_text(yaml.safe_dump(bad))
    findings = guard.check(root)
    assert any("honeypot" in f and "no tier" in f for f in findings)


def test_unknown_toggle_fails(tmp_path):
    root = _make_repo(tmp_path, extra={
        "group_vars/vpn-fullstack.yml": {"vpn": {**ALL_OFF, "enable_quantum_tunnel": True}},
    })
    findings = guard.check(root)
    assert any("enable_quantum_tunnel" in f for f in findings)


@pytest.mark.parametrize("rel, value, expected", [
    ("group_vars/all.yml", "true",
     "group_vars/all.yml: enable toggle 'enable_split_hop_egress' is 'true', not a YAML boolean (true/false)"),
    ("group_vars/vpn-lab.yml", "false",
     "group_vars/vpn-lab.yml: enable toggle 'enable_split_hop_egress' is 'false', not a YAML boolean (true/false)"),
    ("host_vars/node-b.yml", 1,
     "host_vars/node-b.yml: enable toggle 'enable_split_hop_egress' is 1, not a YAML boolean (true/false)"),
])
def test_non_boolean_toggle_fails(tmp_path, rel, value, expected):
    # Role selectors read truthiness, so these shapes would converge the role.
    root = _make_repo(tmp_path, extra={
        rel: {"vpn": {**ALL_OFF, "enable_split_hop_egress": value}},
    })
    assert expected in guard.check(root)


def test_invalid_tier_value_fails(tmp_path):
    bad = {k: (dict(v) if isinstance(v, dict) else list(v)) for k, v in MANIFEST.items()}
    bad["tiers"] = {**MANIFEST["tiers"], "xray": "kore"}
    root = _make_repo(tmp_path, manifest=bad)
    findings = guard.check(root)
    assert any("invalid tier" in f for f in findings)
