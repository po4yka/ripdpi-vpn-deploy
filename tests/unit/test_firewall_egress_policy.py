"""Render checks for firewall egress policy modes."""

from __future__ import annotations

import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess

import pytest
import yaml
from vpn_maps import complete_vpn

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = (
    REPO_ROOT / "ansible" / "roles" / "firewall" / "templates" / "nftables.conf.j2"
)
AWG_TEMPLATE = (
    REPO_ROOT / "ansible" / "roles" / "amneziawg" / "templates" / "awg0.conf.j2"
)
CTR = REPO_ROOT / "scripts" / "check-templates-render.py"

_spec = importlib.util.spec_from_file_location("check_templates_render", CTR)
ctr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ctr)


def _render(
    policy: str | None = None,
    *,
    vpn: dict | None = None,
    ssh_port: int = 22,
) -> str:
    vars_ = ctr.merge_render_vars()
    vars_["firewall_effective_ssh_ports"] = [ssh_port]
    if policy is not None:
        vars_["firewall_egress_policy"] = policy
    if vpn is not None:
        vars_["vpn"] = {**vars_["vpn"], **vpn}
    return ctr.render_template(TEMPLATE, vars_)


def test_firewall_uses_effective_custom_ssh_port() -> None:
    rendered = _render(ssh_port=2222)

    assert "tcp dport 2222 ip saddr" in rendered
    assert "tcp dport 22 ip saddr" not in rendered


@pytest.mark.parametrize("policy", ["permissive", "logged", "strict"])
def test_ipv4_tcp_ip_options_drop_runs_before_all_normal_input_acceptance(policy):
    rendered = _render(policy)
    guard = rendered.split("  chain ipv4_tcp_options_guard {", 1)[1].split("\n  }", 1)[0]
    assert "type filter hook input priority -310; policy accept;" in guard
    assert 'ip protocol tcp ip hdrlength > 5 counter drop comment "ipv4-tcp-ip-options"' in guard
    assert guard.count("drop") == 1
    assert "type filter hook input priority 0;" in rendered


def test_echo_flood_drop_precedes_established_accept_for_both_families() -> None:
    rendered = _render()
    established = rendered.index("ct state established,related accept")
    for protocol in ("icmp", "icmpv6"):
        drop = f"{protocol} type echo-request limit rate over 10/second burst 20 packets drop"
        assert rendered.index(drop) < established
        assert f"{protocol} type echo-request accept" in rendered


def test_neighbor_discovery_preserves_dad_and_global_sources_on_the_link() -> None:
    rendered = _render()
    neighbor_rule = next(
        line
        for line in rendered.splitlines()
        if "icmpv6 type { nd-neighbor-solicit" in line
    )
    assert "nd-neighbor-advert" in neighbor_rule
    assert "ip6 hoplimit 255 accept" in neighbor_rule
    assert "saddr" not in neighbor_rule
    assert "meta l4proto ipv6-icmp" in neighbor_rule
    assert (
        "icmpv6 type nd-router-advert ip6 saddr fe80::/10 ip6 hoplimit 255 accept"
        in rendered
    )


def test_firewall_discovers_ssh_port_before_rendering() -> None:
    tasks = (
        REPO_ROOT / "ansible" / "roles" / "firewall" / "tasks" / "main.yml"
    ).read_text()

    assert "cmd: sshd -T" in tasks
    assert "firewall_effective_ssh_ports" in tasks
    assert tasks.index("Read effective sshd configuration") < tasks.index(
        "Render nftables config"
    )


def test_firewall_discovers_ssh_port_in_check_mode() -> None:
    tasks = yaml.safe_load(
        (
            REPO_ROOT / "ansible" / "roles" / "firewall" / "tasks" / "main.yml"
        ).read_text()
    )

    sshd_task = next(
        task for task in tasks if task["name"] == "Read effective sshd configuration"
    )
    assert sshd_task["check_mode"] is False


def _output_chain(rendered: str) -> str:
    marker = "  chain output {"
    start = rendered.index(marker)
    end = rendered.index("\n  }", start) + 1
    return rendered[start:end]


def test_permissive_is_default_and_preserves_accept_policy():
    assert _output_chain(_render()) == _output_chain(_render("permissive"))
    assert "Additive forwarding contract:" not in _render()
    chain = _output_chain(_render("permissive"))
    assert "policy accept;" in chain
    assert "egress-observe" not in chain
    assert "counter drop" not in chain


def test_logged_keeps_accept_policy_and_uses_counters_not_logs():
    chain = _output_chain(_render("logged"))
    assert "policy accept;" in chain
    assert "egress-observe-unexpected-tcp" in chain
    assert "egress-observe-unexpected-udp" in chain
    assert " log " not in chain


def test_strict_drops_by_default_and_allows_baseline_infra():
    chain = _output_chain(
        _render(
            "strict",
            vpn=complete_vpn(**{
                "enable_xray_reality": False,
                "enable_nginx_xhttp": False,
                "enable_snell": False,
                "enable_hysteria": False,
                "enable_naive": False,
                "enable_warp_outbound": False,
            }),
        )
    )
    assert "policy drop;" in chain
    assert 'oif "lo" accept' in chain
    assert "ct state established,related accept" in chain
    assert "udp dport 53 accept" in chain
    assert "tcp dport 53 accept" in chain
    assert "tcp dport 853 accept" in chain
    assert "udp dport 123 accept" in chain
    assert "tcp dport { 80, 443 } accept" in chain
    assert "\n    meta l4proto tcp accept\n" not in chain
    assert "\n    meta l4proto udp accept\n" not in chain


def test_strict_keeps_transport_egress_when_proxy_profiles_are_enabled():
    chain = _output_chain(_render("strict", vpn=complete_vpn(enable_xray_reality=True)))
    assert "policy drop;" in chain
    assert "\n    meta l4proto tcp accept\n" in chain
    assert "\n    meta l4proto udp accept\n" in chain


def test_strict_allows_warp_control_ports_when_warp_is_enabled():
    chain = _output_chain(_render("strict", vpn=complete_vpn(enable_warp_outbound=True)))
    assert "udp dport { 2408, 500, 4500 } accept" in chain


def test_public_listener_contract_drives_nftables_rules():
    vars_ = ctr.merge_render_vars()
    vars_["public_listener_contract"] = [
        {"name": "xray-fallback", "protocol": "tcp", "port": 2053, "port_range": None},
        {"name": "amneziawg", "protocol": "udp", "port": 51820, "port_range": None},
        {
            "name": "hysteria",
            "protocol": "udp",
            "port": None,
            "port_range": "20000-40000",
        },
    ]
    rendered = ctr.render_template(TEMPLATE, vars_)
    assert "tcp dport 2053 accept" in rendered
    assert "udp dport 51820 accept" in rendered
    assert "udp dport 20000-40000 accept" in rendered


def test_single_family_listener_is_accepted_only_on_its_family():
    vars_ = ctr.merge_render_vars()
    vars_["public_listener_contract"] = [
        {"name": "xray", "protocol": "tcp", "port": 443, "port_range": None, "family": "ipv4"},
        {"name": "hysteria", "protocol": "udp", "port": None, "port_range": "20000-40000", "family": "ipv6"},
        {"name": "nginx-xhttp", "protocol": "tcp", "port": 8443, "port_range": None, "family": None},
        {"name": "cdn-front", "protocol": "tcp", "port": 2083, "port_range": None, "family": "ipv4"},
    ]
    rendered = ctr.render_template(TEMPLATE, vars_)
    assert "\n    meta nfproto ipv4 tcp dport 443 accept\n" in rendered
    assert "\n    tcp dport 443 accept\n" not in rendered
    assert "\n    meta nfproto ipv6 udp dport 20000-40000 accept\n" in rendered
    assert "\n    tcp dport 8443 accept\n" in rendered
    assert "tcp dport 2083 ip saddr @cdn_front_origins accept" in rendered
    assert "tcp dport 2083 ip6 saddr" not in rendered


@pytest.mark.parametrize(("family", "predicate"), [("ipv4", "meta nfproto ipv4 "), (None, "")])
def test_hopping_redirect_follows_the_range_family(family, predicate):
    vars_ = ctr.merge_render_vars()
    vars_["vpn"] = {**vars_["vpn"], "enable_hysteria": True}
    vars_["hysteria_port_range"] = "20000-40000"
    vars_["public_listener_contract"] = [
        {"name": "hysteria", "protocol": "udp", "port": 443, "port_range": None, "family": None},
        {"name": "hysteria-hop", "protocol": "udp", "port": None, "port_range": "20000-40000", "family": family},
    ]
    rendered = ctr.render_template(TEMPLATE, vars_)
    assert f"fib daddr type local {predicate}udp dport 20000-40000 counter redirect to :" in rendered


def test_firewall_replaces_only_its_owned_tables():
    rendered = _render()

    assert "flush ruleset" not in rendered
    assert "add table inet filter" in rendered
    assert "flush table inet filter" in rendered
    assert "destroy table inet filter" not in rendered
    assert "destroy table inet nat" in rendered
    assert "destroy table inet split_hop_egress" not in rendered


@pytest.mark.parametrize("policy", ["permissive", "strict"])
def test_molecule_rule_refresh_preserves_dhcp_comments_and_timed_bans(tmp_path, policy):
    verify = yaml.safe_load((TEMPLATE.parents[1] / "molecule/default/verify.yml").read_text())
    task = next(task for task in verify[0]["tasks"]
                if task["name"] == "Timed IPv4 and IPv6 bans survive actual atomic ruleset replacement")
    program = ast.parse(task["ansible.builtin.command"]["stdin"])
    source_index = next(index for index, node in enumerate(program.body)
                        if isinstance(node, ast.Assign) and node.targets[0].id == "source")
    try_index = next(index for index, node in enumerate(program.body) if isinstance(node, ast.Try))
    builder = ast.Module(body=program.body[source_index + 1:try_index], type_ignores=[])
    variables = ctr.merge_render_vars()
    variables["firewall_egress_policy"] = policy
    variables["security_controls"] = {"fail2ban": True}
    variables["vpn"]["enable_policy_ratelimit"] = True
    rendered = ctr.render_template(TEMPLATE, variables)
    candidate = tmp_path / "candidate.nft"
    exec(compile(builder, "molecule-rule-refresh", "exec"),
         {"source": rendered, "candidate": candidate})
    refreshed = candidate.read_text()
    marker = 'counter drop comment "molecule-rule-refresh"'
    assert refreshed.count(marker) == 1
    assert refreshed.replace(marker, "counter drop") == rendered
    for line in rendered.splitlines():
        if 'comment "dhcpv6-client-' in line:
            assert line in refreshed.splitlines()
    input_chain = refreshed.split("  chain input {", 1)[1].split("  chain forward {", 1)[0]
    assert input_chain.endswith('    ' + marker + '\n  }\n\n')
    selected = ast.literal_eval(next(node.value for node in program.body
                                    if isinstance(node, ast.Assign) and node.targets[0].id == "selected"))
    assert selected == [('f2b_sshd4', '198.51.100.22'), ('f2b_sshd6', '2001:db8::22'),
                        ('policy_offenders', '198.51.100.23'), ('policy_offenders6', '2001:db8::23')]
    for name, address in selected:
        version = 6 if ':' in address else 4
        assert f'set {name} {{\n    type ipv{version}_addr\n    flags timeout\n  }}' in refreshed
    expiry_assertion = next(node for node in ast.walk(program) if isinstance(node, ast.Assert)
                            and isinstance(node.msg, ast.Constant)
                            and node.msg.value == "ban timeout was refreshed instead of preserved")
    expiry_check = compile(ast.Module(body=[expiry_assertion], type_ignores=[]), "ban-expiry", "exec")
    for remaining in (0, 90000, 90001):
        with pytest.raises(AssertionError):
            exec(expiry_check, {"remaining": remaining, "previous": {"ban": 90000}, "name": "ban"})
    exec(expiry_check, {"remaining": 89000, "previous": {"ban": 90000}, "name": "ban"})


def test_awg_forwarding_is_default_drop_with_only_uplink_egress():
    vars_ = ctr.merge_render_vars()
    vars_["vpn"] = {**vars_["vpn"], "enable_amneziawg": True}
    vars_["firewall_awg_uplink_interface"] = "eth0"
    rendered = ctr.render_template(TEMPLATE, vars_)
    forward = rendered[
        rendered.index("  chain forward {") : rendered.index("  chain output {")
    ]
    assert "policy drop;" in forward
    assert "ct state established,related accept" in forward
    assert 'ct state new iifname "awg0" oifname "eth0" accept' in forward
    assert "policy accept;" not in forward
    assert 'iifname "awg0" accept' not in forward
    assert 'oifname "awg0" accept' not in forward
    established = forward.index("ct state established,related accept")
    for family, protocol in (("ipv4", "ip"), ("ipv6", "ip6")):
        for direction, field in (("iifname", "saddr"), ("oifname", "daddr")):
            guard = f'{direction} "awg0" meta nfproto {family} {protocol} {field} != '
            assert forward.index(guard) < established


def test_awg_forwarding_refuses_canonical_private_destinations():
    from scripts.transport_destination_policy import IPV4_DENY, IPV6_DENY

    defaults = yaml.safe_load(
        (REPO_ROOT / "ansible/roles/firewall/defaults/main.yml").read_text()
    )
    assert defaults["firewall_awg_destination_deny_v4"] == list(IPV4_DENY)
    assert defaults["firewall_awg_destination_deny_v6"] == list(IPV6_DENY)
    vars_ = ctr.merge_render_vars()
    vars_["vpn"] = {**vars_["vpn"], "enable_amneziawg": True}
    vars_["firewall_awg_uplink_interface"] = "eth0"
    rendered = ctr.render_template(TEMPLATE, vars_)
    forward = rendered[
        rendered.index("  chain forward {") : rendered.index("  chain output {")
    ]
    v4 = f'iifname "awg0" ip daddr {{ {", ".join(IPV4_DENY)} }} counter drop'
    v6 = f'iifname "awg0" ip6 daddr {{ {", ".join(IPV6_DENY)} }} counter drop'
    accept = forward.index('ct state new iifname "awg0" oifname "eth0" accept')
    established = forward.index("ct state established,related accept")
    for rule in (v4, v6):
        assert forward.index(rule) < min(accept, established)


def test_additive_forward_contract_stays_inside_canonical_drop_chain():
    vars_ = ctr.merge_render_vars()
    vars_["firewall_forward_interface_contract"] = [
        {
            "name": "extra-tunnel",
            "input_interface": "tunnel0",
            "output_interface": "eth1",
        }
    ]
    rendered = ctr.render_template(TEMPLATE, vars_)
    forward = rendered[
        rendered.index("  chain forward {") : rendered.index("  chain output {")
    ]

    assert "policy drop;" in forward
    assert 'ct state new iifname "tunnel0" oifname "eth1" accept' in forward
    assert 'iifname "tunnel0" accept' not in forward


def test_firewall_exclusively_owns_awg_masquerade_rule():
    vars_ = ctr.merge_render_vars()
    vars_["vpn"] = {**vars_["vpn"], "enable_amneziawg": True}
    rendered = ctr.render_template(TEMPLATE, vars_)

    assert (
        'iifname "awg0" oifname "eth0" counter masquerade comment "awg-nat-awg0"'
        in rendered
    )
    assert 'counter comment "awg-nat-awg0" masquerade' not in rendered
    awg_config = AWG_TEMPLATE.read_text()
    assert "PostUp" not in awg_config
    assert "PostDown" not in awg_config


def test_strict_preserves_xhttp_only_and_snell_only_proxy_egress():
    for transport in ("enable_nginx_xhttp", "enable_snell"):
        vpn = complete_vpn(**{
            "enable_xray_reality": False,
            "enable_nginx_xhttp": False,
            "enable_snell": False,
            "enable_hysteria": False,
            "enable_naive": False,
            transport: True,
        })
        chain = _output_chain(_render("strict", vpn=vpn))
        assert "\n    meta l4proto tcp accept\n" in chain
        assert "\n    meta l4proto udp accept\n" in chain


def test_strict_egress_admits_untracked_ipv6_control_without_opening_other_protocols():
    chain = _output_chain(_render("strict"))
    assert "policy drop;" in chain
    assert "meta l4proto ipv6-icmp icmpv6 type { nd-router-solicit, nd-neighbor-solicit, nd-neighbor-advert } ip6 hoplimit 255 accept" in chain
    assert "meta l4proto ipv6-icmp icmpv6 type { destination-unreachable, packet-too-big, time-exceeded, parameter-problem } accept" in chain
    assert "ipv6-icmp accept" not in chain
    assert "echo-request" not in chain
    assert "nd-router-advert" not in chain
    terminal_drop = "\n    counter drop\n"
    assert chain.splitlines().count("    counter drop") == 1
    assert chain.rstrip().endswith(terminal_drop.rstrip("\n"))
    assert chain.index("nd-neighbor-solicit") < chain.index(terminal_drop)


def test_provider_nat_range_is_applied_to_every_awg_instance_without_input_changes():
    variables = ctr.merge_render_vars()
    ordinary = ctr.render_template(TEMPLATE, variables)
    variables["terraform_nat_source_port_range"] = "32768-60999"
    constrained = ctr.render_template(TEMPLATE, variables)
    assert ordinary.split("table inet nat")[0] == constrained.split("table inet nat")[0]
    assert 'counter masquerade to :32768-60999 comment "awg-nat-' in constrained
    assert constrained.count("masquerade to :32768-60999") == len(
        variables["amneziawg_secrets"]["instances"]
    )


def test_awg_separate_ipv6_uplink_pins_each_family_to_its_interface():
    vars_ = ctr.merge_render_vars()
    vars_["vpn"] = {**vars_["vpn"], "enable_amneziawg": True}
    vars_["firewall_awg_uplink_interface"] = "eth0"
    same = ctr.render_template(TEMPLATE, vars_)
    assert ctr.render_template(TEMPLATE, {**vars_, "firewall_awg_uplink6_interface": "eth0"}) == same
    rendered = ctr.render_template(TEMPLATE, {**vars_, "firewall_awg_uplink6_interface": "eth1"})
    forward = rendered[rendered.index("  chain forward {") : rendered.index("  chain output {")]
    accept = forward.index("ct state established,related accept")
    for rule in ('iifname "awg0" meta nfproto ipv4 oifname != "eth0" counter drop',
                 'iifname "awg0" meta nfproto ipv6 oifname != "eth1" counter drop',
                 'oifname "awg0" meta nfproto ipv4 iifname != "eth0" counter drop',
                 'oifname "awg0" meta nfproto ipv6 iifname != "eth1" counter drop'):
        assert forward.index(rule) < accept
    for rule in ('ct state new iifname "awg0" meta nfproto ipv4 oifname "eth0" accept',
                 'ct state new iifname "awg0" meta nfproto ipv6 oifname "eth1" accept'):
        assert forward.index(rule) > accept
    assert 'ct state new iifname "awg0" oifname' not in forward
    nat = rendered[rendered.index("table inet nat {"):]
    assert 'iifname "awg0" meta nfproto ipv4 oifname "eth0"' in nat
    assert 'iifname "awg0" meta nfproto ipv6 oifname "eth1"' in nat
    assert 'comment "awg-nat-awg0"' in nat and 'comment "awg-nat-v6-awg0"' in nat
    assert 'iifname "awg0" oifname' not in nat


def test_split_hop_family_scope_keeps_both_families_on_the_tunnel():
    vars_ = ctr.merge_render_vars()
    vars_["vpn"] = {**vars_["vpn"], "enable_amneziawg": True, "enable_split_hop_ingress": True,
                    "split_hop_family_egress": True}
    vars_["firewall_awg_uplink_interface"] = "eth0"
    same = ctr.render_template(TEMPLATE, vars_)
    assert ctr.render_template(TEMPLATE, {**vars_, "firewall_awg_uplink6_interface": "eth1"}) == same
    assert '"eth1"' not in same


def test_awg_separate_ipv6_uplink_keeps_the_provider_nat_port_range_per_family():
    vars_ = ctr.merge_render_vars()
    vars_["vpn"] = {**vars_["vpn"], "enable_amneziawg": True}
    vars_.update(firewall_awg_uplink_interface="eth0", firewall_awg_uplink6_interface="eth1",
                 terraform_nat_source_port_range="32768-60999")
    nat = ctr.render_template(TEMPLATE, vars_).split("table inet nat {", 1)[1]
    for family, uplink, suffix in (("ipv4", "eth0", ""), ("ipv6", "eth1", "v6-")):
        assert (f'iifname "awg0" meta nfproto {family} oifname "{uplink}" meta l4proto {{ tcp, udp }} counter '
                f'masquerade to :32768-60999 comment "awg-nat-{suffix}awg0"') in nat
        assert (f'iifname "awg0" meta nfproto {family} oifname "{uplink}" meta l4proto != {{ tcp, udp }} counter '
                f'masquerade comment "awg-nat-other-{suffix}awg0"') in nat


@pytest.mark.parametrize("claim", [
    {"name": "amneziawg", "protocol": "udp", "port": 51820, "port_range": None},
    {"name": "amneziawg", "protocol": "udp", "port": 51820, "port_range": None, "family": "ipv4"},
])
def test_retained_awg_listener_keeps_a_contract_written_before_families(tmp_path, claim):
    tasks = yaml.safe_load((REPO_ROOT / "ansible/roles/firewall/tasks/consumer-prepare.yml").read_text())
    task = next(t for t in tasks if t.get("name") == "Retain accepted AWG policy during initial tagged convergence")
    task = {**task, "no_log": False}
    play = [{"hosts": "localhost", "gather_facts": False, "become": False, "vars": {
        "firewall_site_transaction": True,
        "vpn": complete_vpn(),
        "public_listener_contract": [{"name": "xray", "protocol": "tcp", "port": 443, "port_range": None}, claim],
        "_firewall_accepted_awg": {"stdout": json.dumps([{"listen_port": 51820}])},
    }, "tasks": [task, {"ansible.builtin.copy": {
        "content": "{{ _firewall_render_listeners | to_json }}", "dest": str(tmp_path / "listeners.json")}}]}]
    (tmp_path / "play.yml").write_text(yaml.safe_dump(play))
    result = subprocess.run(["ansible-playbook", "-i", "localhost,", "-c", "local", str(tmp_path / "play.yml")],
        text=True, capture_output=True, timeout=60,
        env={**os.environ, "ANSIBLE_CONFIG": str(REPO_ROOT / "ansible/ansible.cfg"), "ANSIBLE_NOCOLOR": "1"})
    assert result.returncode == 0, result.stdout + result.stderr
    listeners = json.loads((tmp_path / "listeners.json").read_text())
    assert listeners[-1] == {"name": "amneziawg", "protocol": "udp", "port": 51820, "port_range": None,
                             "family": claim.get("family")}


def test_firewall_tailnet_extra_tcp_ports_are_tailnet_scoped() -> None:
    vars_ = ctr.merge_render_vars()
    vars_["firewall_effective_ssh_ports"] = [22]
    default = ctr.render_template(TEMPLATE, vars_)
    vars_["firewall_tailnet_extra_tcp_ports"] = [3128]
    rendered = ctr.render_template(TEMPLATE, vars_)
    rule = 'iifname "tailscale0" ip saddr 100.64.0.0/10 tcp dport 3128 accept comment "tailnet-tcp-3128"'
    assert rule in rendered
    assert "tailnet-tcp-" not in default
    assert rendered.count("tcp dport 3128") == 1
