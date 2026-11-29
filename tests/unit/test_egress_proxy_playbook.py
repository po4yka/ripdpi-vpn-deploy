"""Contract of the egress node playbook; it cannot run offline, so assert its structure and run its expressions."""

import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PLAY = yaml.safe_load((ROOT / "ansible/playbooks/egress-proxy.yml").read_text())[0]


def test_egress_playbook_runs_exactly_the_four_roles_on_the_egress_group() -> None:
    roles = [t["ansible.builtin.include_role"]["name"] for t in PLAY["tasks"] if "ansible.builtin.include_role" in t]

    assert PLAY["hosts"] == "egress"
    assert roles == ["baseline", "firewall", "tailnet-management", "egress-proxy"]


def test_egress_playbook_opens_only_the_proxy_port_and_no_vpn_toggle() -> None:
    vpn = PLAY["vars"]["vpn"]

    assert PLAY["vars"]["firewall_tailnet_extra_tcp_ports"] == [3128]
    assert PLAY["vars"]["firewall_egress_policy"] == "strict"
    # Tailnet management is the one toggle the Tailnet role and strict firewall require.
    assert [k for k, v in vpn.items() if v is not False] == ["enable_tailnet_management"]
    assert vpn["enable_tailnet_management"] is True


def test_egress_ssh_relay_is_admitted_before_baseline_enables_forwarding() -> None:
    gate = next(t for t in PLAY["pre_tasks"] if t["name"] == "Validate egress scope before host mutation")
    admission = [t.get("ansible.builtin.include_role") for t in PLAY["pre_tasks"]]

    # Pre_tasks finish before the baseline role, the first host mutation, starts.
    assert {"name": "firewall", "tasks_from": "ssh-relay-admission"} in admission
    assert PLAY["vars"]["baseline_forwarding_tailnet_ssh_relay_active"] is True
    for condition in ("egress_ssh_relay_destinations | length > 0", "egress_ssh_relay_port is integer"):
        assert condition in gate["ansible.builtin.assert"]["that"]


def test_egress_tag_is_read_and_required_exactly_before_any_role() -> None:
    names = [t["name"] for t in PLAY["pre_tasks"]]
    read = next(t for t in PLAY["pre_tasks"] if "argv" in t.get("ansible.builtin.command", {}) and "tailscale" in t["ansible.builtin.command"]["argv"])
    gate = next(t for t in PLAY["pre_tasks"] if "ansible.builtin.assert" in t and "egress_tailnet_tags" in str(t))

    assert read["ansible.builtin.command"]["argv"][:3] == ["tailscale", "status", "--json"]
    assert names.index(read["name"]) < names.index(gate["name"])
    assert "egress_tailnet_tags == ['tag:egress']" in gate["ansible.builtin.assert"]["that"]
    # Tasks touch only the advertised routes; nothing can change the enrolled tag or identity.
    commands = [t["ansible.builtin.command"]["argv"] for t in PLAY["tasks"] if "ansible.builtin.command" in t]
    assert commands == [
        ["tailscale", "get", "advertise-routes"],
        ["tailscale", "set", "--advertise-routes={{ egress_ssh_relay_destinations | sort | join(',') }}"],
    ]


@pytest.mark.parametrize(("current", "runs"), [
    ("", True), ("192.0.2.10/32,203.0.113.20/32\n", False), ("203.0.113.20/32,192.0.2.10/32", False),
    ("192.0.2.10/32", True), ("192.0.2.10/32,203.0.113.20/32,198.51.100.1/32", True)])
def test_route_set_runs_only_when_the_advertised_set_differs(tmp_path, current, runs) -> None:
    task = next(t for t in PLAY["tasks"] if t["name"] == "Advertise exactly the SSH relay destinations as Tailnet routes")
    marker = tmp_path / "set"
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False, "become": False,
             "vars": {"ansible_python_interpreter": sys.executable,
                      "egress_advertised_routes": {"stdout": current},
                      "egress_ssh_relay_destinations": ["192.0.2.10/32", "203.0.113.20/32"]},
             "tasks": [{"ansible.builtin.copy": {"dest": str(marker), "content": "x", "mode": "0600"},
                        "when": task["when"]}]}]
    path = tmp_path / "when.yml"
    path.write_text(yaml.safe_dump(play))
    result = subprocess.run(["ansible-playbook", "-i", "localhost,", str(path)], capture_output=True, text=True,
                            timeout=60, check=False, env={**os.environ, "ANSIBLE_CONFIG": str(ROOT / "ansible/ansible.cfg")})
    assert result.returncode == 0, result.stdout + result.stderr
    assert marker.exists() is runs


def test_routes_are_advertised_after_the_firewall_and_before_the_tailnet_check() -> None:
    names = [t.get("ansible.builtin.include_role", {}).get("name") or t["name"] for t in PLAY["tasks"]]

    assert names.index("firewall") < names.index("Advertise exactly the SSH relay destinations as Tailnet routes")
    assert names.index("Advertise exactly the SSH relay destinations as Tailnet routes") < names.index("tailnet-management")
    assert PLAY["vars"]["tailnet_management_advertised_routes"] == "{{ egress_ssh_relay_destinations }}"
