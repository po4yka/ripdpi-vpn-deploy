"""Tests for the provider-edge to runtime listener contract guard."""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check-listener-contract.py"
MANIFEST_TEMPLATE = REPO_ROOT / "ansible" / "templates" / "listener-manifest.json.j2"
RENDERER = REPO_ROOT / "scripts" / "check-templates-render.py"

spec = importlib.util.spec_from_file_location("listener_contract", SCRIPT)
contract = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = contract
spec.loader.exec_module(contract)

renderer_spec = importlib.util.spec_from_file_location("listener_renderer", RENDERER)
renderer = importlib.util.module_from_spec(renderer_spec)
sys.modules[renderer_spec.name] = renderer
renderer_spec.loader.exec_module(renderer)

_GROUP_VARS = yaml.safe_load(
    (REPO_ROOT / "ansible" / "group_vars" / "all.yml").read_text()
)
RUNTIME_PORT_DEFAULTS = {
    name: _GROUP_VARS[name]
    for name in (
        "xray_port",
        "xray_fallback_port",
        "nginx_xhttp_public_port",
        "nginx_xhttp_port",
        "nginx_xhttp_fallback_port",
        "hysteria_port",
        "hysteria_port_range",
        "amneziawg_listen_port",
        "subscription_port",
        "split_hop_ingress_listen_port",
    )
}


def _expected(name: str, protocol: str, port: int) -> dict:
    return {"name": name, "protocol": protocol, "port": port, "port_range": None}


def _actual(role: str, protocol: str, port: int, *, enabled: bool = True) -> dict:
    return {"role": role, "protocol": protocol, "port": port, "enabled": enabled}


def test_matching_contract_passes() -> None:
    assert (
        contract.check(
            {
                "expected": [
                    _expected("xray", "tcp", 443),
                    _expected("amneziawg", "udp", 51820),
                ],
                "actual": [
                    _actual("xray", "tcp", 443),
                    _actual("amneziawg", "udp", 51820),
                ],
            }
        )
        == []
    )


def test_missing_provider_edge_listener_fails_closed() -> None:
    findings = contract.check(
        {
            "expected": [_expected("xray", "tcp", 443)],
            "actual": [
                _actual("xray", "tcp", 443),
                _actual("xray-fallback", "tcp", 2053),
            ],
        }
    )
    assert "runtime manifest lacks provider contract listener" in findings[0]
    assert "xray-fallback" in findings[0]


def test_disabled_runtime_listener_does_not_require_edge_rule() -> None:
    assert (
        contract.check(
            {
                "expected": [_expected("xray", "tcp", 443)],
                "actual": [
                    _actual("xray", "tcp", 443),
                    _actual("honeypot", "tcp", 4443, enabled=False),
                ],
            }
        )
        == []
    )


def test_port_range_is_compared_as_a_contract_value() -> None:
    assert (
        contract.check(
            {
                "expected": [
                    {
                        "name": "hysteria",
                        "protocol": "udp",
                        "port": None,
                        "port_range": "20000-40000",
                    }
                ],
                "actual": [
                    {
                        "role": "hysteria",
                        "protocol": "udp",
                        "range": "20000-40000",
                        "enabled": True,
                    }
                ],
            }
        )
        == []
    )


def test_default_runtime_manifest_matches_default_provider_contract() -> None:
    variables = renderer.merge_render_vars()
    actual = json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))
    expected = [
        _expected("xray", "tcp", 443),
        _expected("public-site-http", "tcp", 80),
        _expected("nginx-xhttp", "tcp", 8443),
        _expected("hysteria", "udp", 443),
        _expected("amneziawg", "udp", 51820),
    ]
    assert contract.check({"expected": expected, "actual": actual}) == []


@pytest.mark.parametrize(
    ("contract_family", "runtime_family", "differs"),
    [
        (None, None, False),
        (None, "dual", False),
        ("dual", None, False),
        ("ipv4", "ipv4", False),
        ("ipv4", None, True),
        (None, "ipv6", True),
        ("ipv4", "ipv6", True),
    ],
)
def test_listener_family_must_agree_with_absent_meaning_dual(
    contract_family, runtime_family, differs
) -> None:
    expected = _expected("hysteria", "udp", 443) | {"family": contract_family}
    actual = _actual("hysteria", "udp", 443)
    if runtime_family is not None:
        actual["family"] = runtime_family
    findings = contract.check({"expected": [expected], "actual": [actual]})
    assert bool(findings) is differs
    if differs:
        assert findings == [
            "listener ('hysteria', 'udp', 443) family differs: contract "
            f"{contract_family or 'dual'}, runtime {runtime_family or 'dual'}"
        ]


def test_listener_family_rejects_unknown_value() -> None:
    expected = _expected("xray", "tcp", 443) | {"family": "ipv5"}
    with pytest.raises(ValueError, match="invalid family"):
        contract.check({"expected": [expected], "actual": [_actual("xray", "tcp", 443)]})


def test_runtime_manifest_carries_only_stated_families() -> None:
    variables = renderer.merge_render_vars()
    variables["public_listener_families"] = {"xray": "ipv4"}
    actual = json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))
    families = {item["role"]: item.get("family") for item in actual}
    assert families["xray"] == "ipv4"
    assert families["nginx-xhttp"] is None


def test_listener_ports_have_one_runtime_default_and_keep_the_provider_edge_boundary() -> (
    None
):
    """Pre-task rendering consumes group-vars ports; Terraform remains the edge SOT."""
    ports = (REPO_ROOT / "ansible" / "group_vars" / "all.yml").read_text()
    manifest = MANIFEST_TEMPLATE.read_text()

    for name in (
        "xray_port",
        "xray_fallback_port",
        "nginx_xhttp_public_port",
        "nginx_xhttp_fallback_port",
        "hysteria_port",
    ):
        assert ports.count(f"{name}:") == 1
        assert f"{name} | default(" not in manifest

    assert "Terraform edge contract is intentionally independent" in manifest


def test_declared_runtime_port_defaults_render_with_no_consumer_numeric_fallbacks() -> (
    None
):
    """Changing a canonical port must flow through the manifest and consumers."""
    variables = renderer.merge_render_vars()
    overrides = {
        "xray_port": 1443,
        "xray_fallback_port": 12053,
        "nginx_xhttp_public_port": 18443,
        "nginx_xhttp_port": 11085,
        "nginx_xhttp_fallback_port": 12083,
        "hysteria_port": 1443,
        "amneziawg_listen_port": 51821,
    }
    variables.update(overrides)
    variables["amneziawg"]["listen_port"] = overrides["amneziawg_listen_port"]
    variables["amneziawg_secrets"]["instances"][0]["listen_port"] = overrides["amneziawg_listen_port"]
    rendered = json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))
    ports = {
        item["role"]: item.get("port")
        for item in rendered
        if item.get("port") is not None
    }
    assert ports["xray"] == overrides["xray_port"]
    assert ports["xray-fallback"] == overrides["xray_fallback_port"]
    assert ports["nginx-xhttp"] == overrides["nginx_xhttp_public_port"]
    assert ports["hysteria"] == overrides["hysteria_port"]
    assert ports["amneziawg"] == overrides["amneziawg_listen_port"]

    sources = (
        REPO_ROOT / "ansible/templates/listener-manifest.json.j2",
        REPO_ROOT / "ansible/roles/firewall/templates/nftables.conf.j2",
        REPO_ROOT / "ansible/roles/hysteria/templates/config.yaml.j2",
        REPO_ROOT / "ansible/roles/nginx-xhttp/tasks/enable.yml",
        REPO_ROOT / "ansible/roles/nginx-xhttp/templates/site.conf.j2",
        REPO_ROOT / "ansible/roles/reality-self-steal/tasks/configure.yml",
        REPO_ROOT / "ansible/playbooks/verify.yml",
        REPO_ROOT / "ansible/playbooks/smoke-test.yml",
        REPO_ROOT / "ansible/playbooks/security-verify.yml",
        REPO_ROOT / "ansible/roles/xray/tasks/enable.yml",
        REPO_ROOT / "ansible/roles/xray/templates/config.json.j2",
        REPO_ROOT / "ansible/roles/subscription-host/defaults/main.yml",
        REPO_ROOT / "ansible/roles/subscription-host/templates/subscription.conf.j2",
        REPO_ROOT / "ansible/roles/split-hop-ingress/defaults/main.yml",
    )
    numeric_default = __import__("re").compile(
        r"default\\((?:443|2053|8443|10085|2083|51820|4443|53|8444|51821)\\)"
    )
    assert not [
        str(path)
        for path in sources
        if numeric_default.search(
            (path if path.exists() else path.with_name("main.yml")).read_text()
        )
    ]


def test_installed_ansible_uses_canonical_optional_listener_ports(
    tmp_path: Path,
) -> None:
    """Role templates/defaults follow the same top-level ports as site pre-tasks."""
    executable = shutil.which("ansible-playbook")
    assert executable, "installed Ansible is required for listener port parity"
    rendered_subscription = tmp_path / "subscription.conf"
    rendered_ingress = tmp_path / "split-hop-ingress.conf"
    subscription_defaults = yaml.safe_load(
        (REPO_ROOT / "ansible/roles/subscription-host/defaults/main.yml").read_text()
    )
    ingress_defaults = yaml.safe_load(
        (REPO_ROOT / "ansible/roles/split-hop-ingress/defaults/main.yml").read_text()
    )
    playbook = tmp_path / "ports.yml"
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "gather_facts": False,
                    "become": False,
                    "vars": {
                        "ansible_python_interpreter": sys.executable,
                        "subscription_port": 18444,
                        "split_hop_ingress_listen_port": 551821,
                        **subscription_defaults,
                        "nginx_xhttp": {"server_name": "sub.example.test"},
                        "vpn": {},
                        **ingress_defaults,
                        "split_hop_ingress_secrets": {
                            "node_a_private_key": "fixture-private",
                            "node_b_public_key": "fixture-public",
                        },
                    },
                    "tasks": [
                        {
                            "ansible.builtin.template": {
                                "src": str(
                                    REPO_ROOT
                                    / "ansible/roles/subscription-host/templates/subscription.conf.j2"
                                ),
                                "dest": str(rendered_subscription),
                            }
                        },
                        {
                            "ansible.builtin.template": {
                                "src": str(
                                    REPO_ROOT
                                    / "ansible/roles/split-hop-ingress/templates/split-hop-ingress.conf.j2"
                                ),
                                "dest": str(rendered_ingress),
                            }
                        },
                    ],
                }
            ],
            sort_keys=False,
        )
    )
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\nretry_files_enabled = False\n")
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("ANSIBLE_")
    }
    env.update(
        ANSIBLE_CONFIG=str(config), ANSIBLE_LOCAL_TEMP=str(tmp_path / "ansible-local")
    )
    result = subprocess.run(
        [executable, "-i", "localhost,", "-c", "local", str(playbook)],
        capture_output=True,
        text=True,
        env=env,
        timeout=40,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "listen 18444 ssl http2;" in rendered_subscription.read_text()
    assert "ListenPort = 551821" in rendered_ingress.read_text()


def test_awg_evidence_server_listener_is_explicit_and_additive() -> None:
    variables = renderer.merge_render_vars()
    variables["real_vps_awg_nat_mode"] = "server"
    variables["real_vps_awg_nat_listen_port"] = 51920
    actual = json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))
    expected = [
        _expected("xray", "tcp", 443),
        _expected("public-site-http", "tcp", 80),
        _expected("nginx-xhttp", "tcp", 8443),
        _expected("hysteria", "udp", 443),
        _expected("amneziawg", "udp", 51820),
        _expected("awg-evidence", "udp", 51920),
    ]
    assert contract.check({"expected": expected, "actual": actual}) == []


def test_awg_evidence_echo_listeners_are_explicit_and_additive() -> None:
    variables = renderer.merge_render_vars()
    variables["real_vps_awg_nat_mode"] = "echo"
    variables["real_vps_awg_nat_tcp_echo_port"] = 10001
    variables["real_vps_awg_nat_udp_echo_port"] = 10002
    actual = json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))
    expected = [
        _expected("xray", "tcp", 443),
        _expected("public-site-http", "tcp", 80),
        _expected("nginx-xhttp", "tcp", 8443),
        _expected("hysteria", "udp", 443),
        _expected("amneziawg", "udp", 51820),
        _expected("awg-evidence-echo-tcp", "tcp", 10001),
        _expected("awg-evidence-echo-udp", "udp", 10002),
    ]
    assert contract.check({"expected": expected, "actual": actual}) == []


def _profile_manifest(name: str) -> list[dict]:
    variables = renderer.merge_render_vars()
    profile = yaml.safe_load((REPO_ROOT / "ansible" / "group_vars" / name).read_text())
    variables.update(profile)
    return json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))


def test_p0_minimal_listener_surface_is_reality_only() -> None:
    actual = _profile_manifest("vpn-p0-minimal.yml")
    expected = [_expected("xray", "tcp", 443)]
    assert contract.check({"expected": expected, "actual": actual}) == []


def test_p0_self_steal_keeps_the_same_public_listener_surface() -> None:
    actual = _profile_manifest("vpn-p0-self-steal.yml")
    expected = [_expected("xray", "tcp", 443)]
    assert contract.check({"expected": expected, "actual": actual}) == []


def test_p1_web_listener_surface_is_normal_http_and_https() -> None:
    actual = _profile_manifest("vpn-p1-web.yml")
    expected = [
        _expected("public-site-http", "tcp", 80),
        _expected("nginx-xhttp", "tcp", 443),
    ]
    assert contract.check({"expected": expected, "actual": actual}) == []


@pytest.mark.parametrize("profile", ["vpn-p2-udp.yml", "vpn-p2-udp-staging.yml"])
def test_p2_udp_listener_surface_serves_its_masquerade_site_over_tcp(profile) -> None:
    actual = _profile_manifest(profile)
    expected = [_expected("hysteria", "udp", 443), _expected("amneziawg", "udp", 51820),
                _expected("hysteria-masquerade", "tcp", 80), _expected("hysteria-masquerade", "tcp", 443)]
    assert contract.check({"expected": expected, "actual": actual}) == []


def test_listener_contract_pre_tasks_run_during_tagged_deploys() -> None:
    play = yaml.safe_load(
        (REPO_ROOT / "ansible" / "playbooks" / "site.yml").read_text()
    )[0]
    required = {
        "Build effective public listener manifest",
        "Decode provider listener contract from rendered inventory",
        "Guard — provider edge and runtime listener contracts agree",
        "Guard — block public listener collisions before convergence",
    }
    shared = next(task for task in play["pre_tasks"]
                  if task.get("ansible.builtin.import_tasks") == "tasks/public-listener-preflight.yml")
    assert "always" in shared["tags"]
    guards = yaml.safe_load((REPO_ROOT / "ansible/playbooks/tasks/public-listener-preflight.yml").read_text())
    tasks = {task["name"]: task for task in [*play["pre_tasks"], *guards] if task["name"] in required}
    assert set(tasks) == required
    assert all("always" in task.get("tags", []) for task in tasks.values())


def test_missing_secrets_file_is_refused_before_any_pre_task_reads_secrets() -> None:
    # Without VPN_SECRETS_FILE, vars_files loads the example secrets, so every
    # later pre-task (transport, DNS-Morph, exposure gate) would read them.
    play = yaml.safe_load((REPO_ROOT / "ansible/playbooks/site.yml").read_text())[0]
    first = play["pre_tasks"][0]
    assert first["name"] == "Ensure VPN_SECRETS_FILE was provided"
    assert "always" in first["tags"]


@pytest.mark.parametrize(
    "case, expected_failure",
    [
        ("missing-secrets", "VPN_SECRETS_FILE is not set"),
        ("empty-allowlist", "allowed_ssh_cidrs is empty"),
        ("world-allowlist", "holds a /0 entry"),
        ("research", "RESEARCH-tier role(s)"),
        ("exception", "EXCEPTION-tier role(s)"),
        ("string-research-toggle", "non-boolean vpn toggle(s) ['enable_split_hop_egress']"),
        ("integer-toggle", "non-boolean vpn toggle(s) ['enable_snell']"),
        ("standard", None),
        ("approved-research", None),
    ],
)
def test_tagged_convergence_executes_source_preflight_guards(
    tmp_path, case, expected_failure
):
    """Execute unchanged source guards, never the host-mutating site roles."""
    executable = shutil.which("ansible-playbook")
    assert executable, "ansible-playbook is required to exercise tag filtering"
    source = yaml.safe_load((REPO_ROOT / "ansible/playbooks/site.yml").read_text())[0]
    names = {
        "Ensure VPN_SECRETS_FILE was provided",
        "Ensure the SSH management-path allowlist is populated",
        "Load role tier manifest",
        "Guard — vpn.enable_* toggles are booleans",
        "Guard — block RESEARCH-tier roles in a family deploy",
        "Guard — block unapproved EXCEPTION-tier roles",
    }
    guards = [task for task in source["pre_tasks"] if task["name"] in names]
    assert {task["name"] for task in guards} == names
    playbooks = tmp_path / "ansible/playbooks"
    playbooks.mkdir(parents=True)
    shutil.copyfile(
        REPO_ROOT / "ansible/role-tiers.yml", playbooks.parent / "role-tiers.yml"
    )
    variables = {"vpn": {}, "allowed_ssh_cidrs": ["203.0.113.1/32"]}
    if case == "empty-allowlist":
        variables["allowed_ssh_cidrs"] = []
    if case == "world-allowlist":
        variables["allowed_ssh_cidrs"] = ["203.0.113.1/32", "::/0"]
    if case in {"research", "approved-research"}:
        variables["vpn"]["enable_split_hop_egress"] = True
    if case == "approved-research":
        variables["allow_research_roles"] = ["split-hop-egress"]
    if case == "exception":
        variables["vpn"]["enable_cascade_ingress"] = True
    if case == "string-research-toggle":
        variables["vpn"]["enable_split_hop_egress"] = "true"
    if case == "integer-toggle":
        variables["vpn"]["enable_snell"] = 1
    play = {
        "name": "Exercise tagged source guards without deploying roles",
        "hosts": "localhost",
        "gather_facts": False,
        "become": False,
        "vars": variables,
        "pre_tasks": guards,
        "tasks": [
            {
                "name": "Convergence sentinel",
                "tags": ["p0"],
                "ansible.builtin.debug": {"msg": "CONVERGENCE_REACHED"},
            }
        ],
    }
    playbook = playbooks / "guards.yml"
    playbook.write_text(yaml.safe_dump([play], sort_keys=False))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\nfact_caching=memory\n")
    env = {
        **os.environ,
        "ANSIBLE_CONFIG": str(config),
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_FORCE_COLOR": "0",
        "ANSIBLE_STDOUT_CALLBACK": "default",
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "ansible-local"),
        "VPN_SECRETS_FILE": "" if case == "missing-secrets" else "synthetic-test-input",
    }
    result = subprocess.run(
        [executable, "-i", "localhost,", "-c", "local", str(playbook), "--tags", "p0"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=40,
    )
    output = result.stdout + result.stderr
    if expected_failure:
        assert result.returncode != 0, output
        assert expected_failure in output
        assert "CONVERGENCE_REACHED" not in output
    else:
        assert result.returncode == 0, output
        assert "CONVERGENCE_REACHED" in output


def _run_listener_task(tmp_path, match, variables, protocol, port):
    """Run the unchanged verification task; only the external ss output is a fixture."""
    executable = shutil.which("ansible-playbook")
    assert executable, "real Ansible is required for listener verification regressions"
    source = yaml.safe_load((REPO_ROOT / "ansible/playbooks/verify.yml").read_text())[0]
    tasks = [
        task
        for task in source["tasks"]
        if match in task.get("ansible.builtin.shell", {}).get("cmd", "")
    ]
    assert len(tasks) == 1, f"expected one production listener task for {match}"
    binary = tmp_path / "ss"
    trace = tmp_path / "ss-called"
    binary.write_text(
        f"#!{sys.executable}\nimport pathlib, sys\n"
        f"pathlib.Path({str(trace)!r}).write_text(' '.join(sys.argv[1:]))\n"
        f"if sys.argv[1:] == [{'-lnu' if protocol == 'udp' else '-lnt'!r}] and {port!r} is not None:\n"
        f"    print('LISTEN 0 128 0.0.0.0:{port} *:*')\n"
    )
    binary.chmod(0o755)
    return _run_verify_task_slice(tmp_path, tasks, variables), trace.exists()


def _run_verify_task_slice(tmp_path, tasks, variables):
    """Execute source tasks/conditions with external inspection supplied by the caller."""
    executable = shutil.which("ansible-playbook")
    assert executable, "real Ansible is required for verification regressions"
    playbook = tmp_path / "listeners.yml"
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "name": "Exercise production listener verification without host calls",
                    "hosts": "localhost",
                    "gather_facts": False,
                    "become": False,
                    "vars": {
                        **RUNTIME_PORT_DEFAULTS,
                        **variables,
                        "ansible_python_interpreter": sys.executable,
                    },
                    "environment": {"PATH": str(tmp_path) + ":" + os.environ["PATH"]},
                    "tasks": tasks,
                }
            ],
            sort_keys=False,
        )
    )
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\nfact_caching=memory\n")
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("ANSIBLE_")
    }
    env.update(
        ANSIBLE_CONFIG=str(config), ANSIBLE_LOCAL_TEMP=str(tmp_path / "ansible-local")
    )
    result = subprocess.run(
        [executable, "-i", "localhost,", "-c", "local", str(playbook)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=40,
    )
    return result


@pytest.mark.parametrize("observed_port, success", [(7443, True), (443, False)])
def test_verify_hysteria_uses_configured_udp_port(tmp_path, observed_port, success):
    result, inspected = _run_listener_task(
        tmp_path,
        "ss -lnu",
        {"vpn": {"enable_hysteria": True}, "hysteria_port": 7443},
        "udp",
        observed_port,
    )
    assert inspected, result.stdout + result.stderr
    assert (result.returncode == 0) == success, result.stdout + result.stderr


@pytest.mark.parametrize(
    "fallback, configured_port, observed_port, success",
    [
        ("xray", 2443, 2443, True),
        ("xray", 2443, 443, False),
        ("nginx_xhttp", 2444, 2444, True),
        ("nginx_xhttp", 2444, 8443, False),
    ],
)
def test_verify_requires_enabled_fallback_listener(
    tmp_path, fallback, configured_port, observed_port, success
):
    variables = {
        "vpn": {"enable_xray_reality": True, "enable_nginx_xhttp": True},
        "xray": {},
        "nginx_xhttp": {"fallback_enabled": True},
        fallback + "_fallback_port": configured_port,
    }
    result, inspected = _run_listener_task(
        tmp_path, fallback + "_fallback_port", variables, "tcp", observed_port
    )
    assert inspected, result.stdout + result.stderr
    assert (result.returncode == 0) == success, result.stdout + result.stderr


@pytest.mark.parametrize(
    "match", ["ss -lnu", "xray_fallback_port", "nginx_xhttp_fallback_port"]
)
def test_verify_listener_tasks_skip_subscription_only_hosts(tmp_path, match):
    variables = {
        "vpn_subscription_only": True,
        "vpn": {
            "enable_hysteria": True,
            "enable_xray_reality": True,
            "enable_nginx_xhttp": True,
        },
        "xray": {},
        "xray_fallback_port": 2443,
        "nginx_xhttp": {"fallback_enabled": True},
    }
    result, inspected = _run_listener_task(tmp_path, match, variables, "tcp", None)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not inspected, result.stdout + result.stderr


@pytest.mark.parametrize(
    "match, variables",
    [
        ("ss -lnu", {"vpn": {"enable_hysteria": False}}),
        (
            "xray_fallback_port",
            {"vpn": {"enable_xray_reality": False}, "xray_fallback_port": 2443},
        ),
        (
            "xray_fallback_port",
            {
                "vpn": {"enable_xray_reality": False},
                "xray": {"cohorts": [{"name": "explicit", "port": 443}]},
                "xray_fallback_port": 2443,
            },
        ),
        (
            "xray_fallback_port",
            {"vpn": {"enable_xray_reality": False}, "xray_fallback_port": 0},
        ),
        (
            "xray_fallback_port",
            {
                "vpn": {"enable_xray_reality": False},
                "xray_fallback_port": 2443,
                "xray_port": 2443,
            },
        ),
        ("xray_fallback_port", {"vpn": {"enable_xray_reality": False}}),
        (
            "nginx_xhttp_fallback_port",
            {
                "vpn": {"enable_nginx_xhttp": False},
                "nginx_xhttp": {"fallback_enabled": True},
            },
        ),
        (
            "nginx_xhttp_fallback_port",
            {
                "vpn": {"enable_nginx_xhttp": False},
                "nginx_xhttp": {"fallback_enabled": False},
            },
        ),
        (
            "nginx_xhttp_fallback_port",
            {"vpn": {"enable_nginx_xhttp": False}, "nginx_xhttp": {}},
        ),
    ],
)
def test_verify_does_not_require_undeployed_listener(tmp_path, match, variables):
    result, inspected = _run_listener_task(tmp_path, match, variables, "tcp", None)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not inspected, result.stdout + result.stderr


@pytest.mark.parametrize(
    "match, variables, protocol, port",
    [
        ("ss -lnu", {"vpn": {"enable_hysteria": True}}, "udp", 443),
        (
            "nginx_xhttp_fallback_port",
            {
                "vpn": {"enable_nginx_xhttp": True},
                "nginx_xhttp": {"fallback_enabled": True},
            },
            "tcp",
            2083,
        ),
    ],
)
def test_verify_listener_defaults_match_rendered_configuration(
    tmp_path, match, variables, protocol, port
):
    result, inspected = _run_listener_task(tmp_path, match, variables, protocol, port)
    assert inspected, result.stdout + result.stderr
    assert result.returncode == 0, result.stdout + result.stderr


HOSTCLASS_TASKS = (
    "Xray effective REALITY listeners active",
    "nginx-xhttp public TCP listener active",
    "nginx -t",
    "P1 public IPv4 hostname resolves through host NSS",
    "P1 public IPv6 service address is available",
    "P1 public IPv6 hostname resolves through host NSS",
    "Hysteria service active",
    "Snell configuration is valid",
    "Snell service active",
    "Snell TCP listeners active",
    "AmneziaWG interface up",
)


def _run_hostclass_task_slice(
    tmp_path, names, *, subscription_only, enabled=True, bad_sysctl=False
):
    source = yaml.safe_load((REPO_ROOT / "ansible/playbooks/verify.yml").read_text())[0]
    tasks = [task for task in source["tasks"] if task["name"] in names]
    assert {task["name"] for task in tasks} == set(names)
    trace = tmp_path / "inspection-calls.jsonl"
    program = rf"""#!{sys.executable}
import json
import pathlib
import sys
name = pathlib.Path(sys.argv[0]).name
with pathlib.Path({str(trace)!r}).open('a') as stream:
    stream.write(json.dumps({{'name': name, 'argv': sys.argv[1:]}}) + '\n')
if name == 'ss':
    for port in (443, 8443, 4443):
        print(f'LISTEN 0 128 0.0.0.0:{{port}} *:*')
elif name == 'systemctl':
    print('active')
elif name == 'getent':
    print('192.0.2.7 STREAM fixture.invalid')
elif name == 'sshd':
    print('passwordauthentication no\npermitrootlogin no\nkbdinteractiveauthentication no\npubkeyauthentication yes\nx11forwarding no\nallowtcpforwarding no')
elif name == 'sysctl':
    values = {{'fs.protected_hardlinks': '1', 'fs.protected_symlinks': '1',
               'kernel.randomize_va_space': '2', 'kernel.kptr_restrict': '2',
               'kernel.yama.ptrace_scope': '2', 'net.ipv4.conf.all.accept_redirects': '0'}}
    print('wrong' if {bad_sysctl!r} else values[sys.argv[-1]])
elif name not in ('nginx', 'python3', 'sing-box-snell', 'awg', 'nft'):
    raise AssertionError(name)
"""
    for name in (
        "ss",
        "systemctl",
        "getent",
        "nginx",
        "python3",
        "sing-box-snell",
        "awg",
        "nft",
        "sshd",
        "sysctl",
    ):
        binary = tmp_path / name
        binary.write_text(program)
        binary.chmod(0o755)
    # Relocate only the absolute external binary and bootstrap marker. All
    # original task conditions, assertion expressions and command arguments stay.
    for task in tasks:
        command = task.get("ansible.builtin.command", {})
        if command.get("cmd", "").startswith("/usr/local/bin/sing-box-snell "):
            command["cmd"] = command["cmd"].replace(
                "/usr/local/bin/sing-box-snell", str(tmp_path / "sing-box-snell"), 1
            )
        if task["name"] == "Cloud-init bootstrap marker exists":
            marker = tmp_path / "bootstrap.done"
            marker.touch()
            task["ansible.builtin.stat"]["path"] = str(marker)
    variables = {
        "vpn_subscription_only": subscription_only,
        "vpn": {
            key: enabled
            for key in (
                "enable_xray_reality",
                "enable_nginx_xhttp",
                "enable_hysteria",
                "enable_snell",
                "enable_amneziawg",
            )
        },
        "nginx_xhttp": {"server_name": "fixture.invalid"},
        "vpn_service_address": "192.0.2.7",
        "server_ipv6": "2001:db8::7",
        "snell": {"variants": [{"id": "v4-stream", "listen_port": 4443}]},
        # This task slice starts after shared instance normalization.
        "_awg_instances": [{"name": "awg0"}],
        "security_controls": {"ssh_strict": False},
    }
    # Exercise the canonical wait_for against a real owned listener. The shell
    # inspection stubs above remain scoped to the other host-class tasks.
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        variables['xray_port'] = listener.getsockname()[1]
        variables['xray'] = {'cohorts': []}
        result = _run_verify_task_slice(tmp_path, tasks, variables)
    calls = (
        [json.loads(line) for line in trace.read_text().splitlines()]
        if trace.exists()
        else []
    )
    return result, calls


@pytest.mark.parametrize("name", HOSTCLASS_TASKS)
def test_verify_hostclass_skips_each_transport_inspection(tmp_path, name):
    result, calls = _run_hostclass_task_slice(tmp_path, [name], subscription_only=True)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert not calls, output
    assert "skipping: [localhost]" in output, output


def test_verify_hostclass_enabled_transports_still_inspect_state(tmp_path):
    result, calls = _run_hostclass_task_slice(
        tmp_path, HOSTCLASS_TASKS, subscription_only=False
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "skipping: [localhost]" not in output, output
    assert [call["name"] for call in calls] == [
        "ss",
        "nginx",
        "getent",
        "python3",
        "systemctl",
        "sing-box-snell",
        "systemctl",
        "ss",
        "awg",
    ]


def test_verify_hostclass_disabled_transports_do_not_inspect_state(tmp_path):
    result, calls = _run_hostclass_task_slice(
        tmp_path, HOSTCLASS_TASKS, subscription_only=False, enabled=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert not calls, result.stdout + result.stderr


@pytest.mark.parametrize("bad_sysctl", (False, True))
def test_verify_hostclass_preserves_shared_hardening_checks(tmp_path, bad_sysctl):
    names = (
        "Cloud-init bootstrap marker exists",
        "nftables config syntax valid",
        "SSH password auth disabled",
        "SSH effective hardening is applied",
        "Sysctl hardening values are applied",
    )
    result, calls = _run_hostclass_task_slice(
        tmp_path, names, subscription_only=True, bad_sysctl=bad_sysctl
    )
    output = result.stdout + result.stderr
    assert (result.returncode == 0) is (not bad_sysctl), output
    assert "skipping: [localhost]" not in output, output
    assert [call["name"] for call in calls] == ["nft", "sshd"] + ["sysctl"] * 6


@pytest.mark.parametrize("caller", ["site", "rotate-credentials"])
@pytest.mark.parametrize("admission", ["match", "drift", "missing", "disabled", "disabled-match", "subscription"])
@pytest.mark.parametrize("check_mode", [False, True])
def test_shared_listener_admission_precedes_tagged_mutation(tmp_path, caller, admission, check_mode):
    """Execute the real shared guard in both callers before a mutation sentinel."""
    source = yaml.safe_load((REPO_ROOT / f"ansible/playbooks/{caller}.yml").read_text())[0]
    guard = next(task for task in [*source.get("pre_tasks", []), *source.get("tasks", [])]
                 if task.get("ansible.builtin.import_tasks") == "tasks/public-listener-preflight.yml")
    variables = renderer.merge_render_vars()
    variables["ansible_python_interpreter"] = sys.executable
    if admission in {"disabled", "disabled-match"}:
        variables["vpn"]["enable_amneziawg"] = False
    if admission == "subscription":
        variables["vpn_subscription_only"] = True
    actual = json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))
    expected = [{"name": item["role"], "protocol": item["protocol"],
                 "port": item.get("port"), "port_range": item.get("range")}
                for item in actual if item["enabled"]]
    if admission in {"disabled", "disabled-match"}:
        assert expected and all(item["name"] != "amneziawg" for item in expected)
    if admission == "drift":
        next(item for item in expected if item["name"] == "amneziawg")["port"] += 1
    if admission in {"match", "drift", "disabled-match"}:
        variables["terraform_public_listeners_b64"] = base64.b64encode(json.dumps(expected).encode()).decode()
    playbooks = tmp_path / "ansible/playbooks"
    playbooks.mkdir(parents=True)
    templates = playbooks.parent / "templates"
    templates.mkdir()
    shutil.copyfile(MANIFEST_TEMPLATE, templates / MANIFEST_TEMPLATE.name)
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copyfile(SCRIPT, scripts / SCRIPT.name)
    guard = {**guard, "ansible.builtin.import_tasks": str(REPO_ROOT / "ansible/playbooks/tasks/public-listener-preflight.yml")}
    marker = tmp_path / "mutated"
    play = {"hosts": "localhost", "connection": "local", "gather_facts": False,
            "become": False, "vars": variables, "pre_tasks": [guard],
            "tasks": [{"name": "Mutation sentinel", "tags": ["p2"],
                       "ansible.builtin.copy": {"dest": str(marker), "content": "mutated"}}]}
    playbook = playbooks / "admission.yml"
    playbook.write_text(yaml.safe_dump([play], sort_keys=False))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\nfact_caching=memory\n")
    argv = ["ansible-playbook", "-i", "localhost,", str(playbook), "--tags", "p2"]
    if check_mode:
        argv.append("--check")
    result = subprocess.run(argv,
                            capture_output=True, text=True, timeout=30,
                            env={**os.environ, "ANSIBLE_CONFIG": str(config)})
    admitted = admission in {"match", "disabled-match"} or (caller == "rotate-credentials" and admission == "subscription")
    assert (result.returncode == 0) is admitted, result.stdout + result.stderr
    assert marker.exists() is (admitted and not check_mode)


def test_alternate_reality_listener_requires_explicit_opt_in_and_provider_parity() -> None:
    variables = renderer.merge_render_vars()
    assert variables["xray_fallback_port"] == 0
    default_manifest = json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))
    assert not any(row["role"] == "xray-fallback" and row["enabled"] for row in default_manifest)
    variables["xray_fallback_port"] = 2053
    actual = json.loads(renderer.render_template(MANIFEST_TEMPLATE, variables))
    expected = variables["public_listener_contract"]
    assert contract.check({"expected": expected, "actual": actual})
    expected = expected + [_expected("xray-fallback", "tcp", 2053)]
    assert contract.check({"expected": expected, "actual": actual}) == []
    template = REPO_ROOT / "ansible/roles/xray/templates/config.json.j2"
    rendered = json.loads(renderer.render_template(template, variables))
    assert any(inbound.get("port") == 2053 for inbound in rendered["inbounds"])
    variables["xray_fallback_port"] = 0
    rendered = json.loads(renderer.render_template(template, variables))
    assert not any(inbound.get("port") == 2053 for inbound in rendered["inbounds"])
