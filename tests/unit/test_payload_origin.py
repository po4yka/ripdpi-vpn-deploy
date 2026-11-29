"""The payload origin role admits only literal inputs, and its playbook exposes only TCP 80/443 on a dedicated host.

The role's request handling is proved by its Molecule scenario; these checks cover what Molecule cannot:
input refusal and the playbook gates that run before any host change.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "ansible" / "roles" / "payload_origin"
DEFAULTS = yaml.safe_load((ROLE / "defaults" / "main.yml").read_text())
PLAY = yaml.safe_load((ROOT / "ansible/playbooks/payload-origin.yml").read_text())[0]


def _admitted(**overrides: object) -> bool:
    task = next(t for t in yaml.safe_load((ROLE / "tasks" / "main.yml").read_text())
                if t["name"] == "Admit origin inputs before any host change")
    variables = {**DEFAULTS, "payload_origin_server_name": "probe.example.com", **overrides}
    templar = Templar(loader=DataLoader(), variables=variables)
    variables.update({k: templar.template(trust_as_template(v)) for k, v in task["vars"].items()})
    templar.available_variables = variables
    return all(templar.template(trust_as_template("{{ " + condition + " }}"))
               for condition in task["ansible.builtin.assert"]["that"])


def test_dns_name_and_optional_email_are_admitted() -> None:
    assert _admitted()
    assert _admitted(payload_origin_server_name="a.b.example.com", payload_origin_acme_email="ops@example.com")


@pytest.mark.parametrize("name", ["", "198.51.100.7", "localhost", "Probe.example.com", "probe.example.com.",
                                  "probe.example.com\n", "-probe.example.com", "*.example.com"])
def test_server_name_must_be_a_literal_dns_name(name: str) -> None:
    assert not _admitted(payload_origin_server_name=name)


@pytest.mark.parametrize("overrides", [
    {"payload_origin_acme_email": "a@b@c"}, {"payload_origin_acme_email": "ops@example.com\n--staging"},
    {"payload_origin_probe_port": 443}, {"payload_origin_probe_port": 70000},
    {"payload_origin_rate": "10r/m"}, {"payload_origin_rate": "10r/s; allow all"}, {"payload_origin_burst": 0}])
def test_unsafe_values_are_refused(overrides: dict) -> None:
    assert not _admitted(**overrides)


def test_playbook_runs_exactly_the_four_roles_on_one_dedicated_host() -> None:
    roles = [t["ansible.builtin.include_role"]["name"] for t in PLAY["tasks"] if "ansible.builtin.include_role" in t]
    vpn = PLAY["vars"]["vpn"]

    assert PLAY["hosts"] == "payload-origin"
    assert roles == ["baseline", "firewall", "tailnet-management", "payload_origin"]
    assert [k for k, v in vpn.items() if v is not False] == ["enable_tailnet_management"]
    assert PLAY["vars"]["firewall_egress_policy"] == "strict"


def test_public_surface_is_exactly_tcp_443_and_80() -> None:
    contract = PLAY["vars"]["public_listener_contract"]

    assert {(entry["protocol"], entry["port"]) for entry in contract} == {("tcp", 443), ("tcp", 80)}
    assert all(entry["port_range"] is None and entry["family"] is None for entry in contract)


def test_tag_and_vpn_state_gates_run_before_any_role() -> None:
    gates = [str(t.get("ansible.builtin.assert", {}).get("that")) for t in PLAY["pre_tasks"]]
    inspected = next(t for t in PLAY["pre_tasks"] if "ansible.builtin.stat" in t)["loop"]

    assert any("payload_origin_tailnet_tags == ['tag:payload-origin']" in gate for gate in gates)
    assert {"/etc/systemd/system/xray.service", "/etc/systemd/system/hysteria-server.service"} <= set(inspected)
    assert all(t.get("tags") == ["always"] for t in PLAY["pre_tasks"])
