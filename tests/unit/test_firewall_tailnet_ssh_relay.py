"""Admit and render the egress node's bounded Tailnet-to-public SSH relay."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from template_render import merge_render_vars, render_template

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / 'ansible/roles/firewall'
SCRIPT = ROOT / 'scripts/firewall_tailnet_ssh_relay.py'
POLICY = {'destinations': ['192.0.2.10/32', '203.0.113.20/32'], 'port': 22}


def admit(policy, enabled=True, uplink='eth0'):
    request = json.dumps({'policy': policy, 'enabled': enabled, 'uplink': uplink})
    return subprocess.run([sys.executable, str(SCRIPT)], input=request, capture_output=True, text=True,
                          timeout=10).returncode == 0


@pytest.mark.parametrize('policy,accepted', [
    ({}, True),
    (POLICY, True),
    ({'destinations': [f'198.51.100.{i}/32' for i in range(16)], 'port': 2222}, True),
    ([], False),
    ({'destinations': ['192.0.2.10/32']}, False),
    ({**POLICY, 'extra': 1}, False),
    ({**POLICY, 'destinations': []}, False),
    ({**POLICY, 'destinations': [f'198.51.100.{i}/32' for i in range(17)]}, False),
    ({**POLICY, 'destinations': ['192.0.2.10/32'] * 2}, False),
    *[({**POLICY, 'port': port}, False) for port in [0, 65536, '22', True, 22.0, [22]]],
    *[({**POLICY, 'destinations': [value]}, False) for value in [
        '192.0.2.10', '192.0.2.0/24', '192.0.2.10/31', '0.0.0.0/32', '10.0.0.5/32', '100.64.0.7/32',
        '127.0.0.1/32', '169.254.169.254/32', '172.16.0.1/32', '192.168.1.1/32', '198.18.0.1/32',
        '224.0.0.1/32', '255.255.255.255/32', '192.000.2.10/32', '2001:db8::1/128', '192.0.2.10/32 ', True]],
])
def test_validator_admits_only_bounded_public_ipv4_hosts_and_one_port(policy, accepted):
    assert admit(policy) is accepted


@pytest.mark.parametrize('enabled,uplink,accepted', [
    (True, 'eth0', True), (False, 'eth0', False), (True, '', False), (True, 'tailscale0', False),
    (True, 'lo', False), (True, 'eth0"; accept', False),
])
def test_relay_requires_tailnet_management_and_a_real_uplink(enabled, uplink, accepted):
    assert admit(POLICY, enabled, uplink) is accepted
    assert admit({}, enabled, uplink)


@pytest.mark.parametrize('destinations,port,accepted', [
    (POLICY['destinations'], 22, True), (['10.0.0.5/32'], 22, False), (['192.0.2.10/32'], 0, False)])
@pytest.mark.parametrize('check', [False, True])
def test_admission_task_refuses_before_mutation(tmp_path, destinations, port, accepted, check):
    marker = tmp_path / 'mutation'
    egress_vars = yaml.safe_load((ROOT / 'ansible/playbooks/egress-proxy.yml').read_text())[0]['vars']
    play = [{
        'hosts': 'localhost', 'connection': 'local', 'gather_facts': False, 'become': False,
        'vars': {
            'role_path': str(ROLE),
            'ansible_python_interpreter': sys.executable,
            'ansible_facts': {'default_ipv4': {'interface': 'eth0'}},
            'vpn': {'enable_tailnet_management': True},
            # The egress playbook's templated contract, so the integer port survives templating.
            'firewall_tailnet_ssh_relay': egress_vars['firewall_tailnet_ssh_relay'],
            'egress_ssh_relay_destinations': destinations,
            'egress_ssh_relay_port': port,
        },
        'tasks': [
            {'name': 'Admit relay', 'ansible.builtin.import_tasks': str(ROLE / 'tasks/ssh-relay-admission.yml')},
            {'name': 'Observe mutation', 'ansible.builtin.copy': {'dest': str(marker), 'content': 'x', 'mode': '0600'}},
        ],
    }]
    path = tmp_path / 'admission.yml'
    path.write_text(yaml.safe_dump(play))
    result = subprocess.run(['ansible-playbook', '-i', 'localhost,', str(path), *(['--check'] if check else [])],
                            capture_output=True, text=True, timeout=60,
                            env={**os.environ, 'ANSIBLE_CONFIG': str(ROOT / 'ansible/ansible.cfg')})
    assert (result.returncode == 0) is accepted, result.stdout + result.stderr
    assert marker.exists() is (accepted and not check)
    if not accepted:
        assert 'invalid-tailnet-ssh-relay' in result.stdout


@pytest.mark.parametrize('override,observed,accepted', [
    # The Molecule AWG fixture puts 8.8.8.8 on a dummy link, so the re-gathered default_ipv4 is lo.
    ('eth0', 'lo', True), ('', 'eth0', True), ('', 'lo', False)])
def test_admission_uses_the_pinned_ipv4_uplink_of_the_molecule_scenario(tmp_path, override, observed, accepted):
    scenario = yaml.safe_load((ROLE / 'molecule/default/converge.yml').read_text())[0]['vars']
    assert scenario['firewall_dhcpv4_uplink_interface'] == 'eth0'
    play = [{
        'hosts': 'localhost', 'connection': 'local', 'gather_facts': False, 'become': False,
        'vars': {**{key: scenario[key] for key in ('vpn', 'firewall_tailnet_ssh_relay')},
                 'firewall_dhcpv4_uplink_interface': override,
                 'role_path': str(ROLE), 'ansible_python_interpreter': sys.executable,
                 'ansible_facts': {'default_ipv4': {'interface': observed}}},
        'tasks': [{'name': 'Admit relay', 'ansible.builtin.import_tasks': str(ROLE / 'tasks/ssh-relay-admission.yml')}],
    }]
    path = tmp_path / 'scenario.yml'
    path.write_text(yaml.safe_dump(play))
    result = subprocess.run(['ansible-playbook', '-i', 'localhost,', str(path)], capture_output=True, text=True,
                            timeout=60, check=False, env={**os.environ, 'ANSIBLE_CONFIG': str(ROOT / 'ansible/ansible.cfg')})
    assert (result.returncode == 0) is accepted, result.stdout + result.stderr


def test_admission_precedes_firewall_mutation():
    names = [task['name'] for task in yaml.safe_load((ROLE / 'tasks/main.yml').read_text())]
    assert names.index('Admit Tailnet SSH relay scope before firewall mutation') < names.index(
        'Prepare retained firewall consumer authority')


@pytest.mark.parametrize('awg', [False, True])
def test_render_forwards_and_masquerades_only_the_relay_match(awg):
    variables = merge_render_vars()
    variables['vpn'] = {**variables['vpn'], 'enable_amneziawg': awg, 'enable_hysteria': False}
    template = ROLE / 'templates/nftables.conf.j2'
    inert = render_template(template, variables)
    assert 'tailnet-ssh-relay' not in inert
    assert ('table inet nat {' in inert) is awg

    variables['firewall_tailnet_ssh_relay'] = POLICY
    rendered = render_template(template, variables)
    lines = rendered.splitlines()
    match = 'iifname "tailscale0" oifname "eth0" ip saddr 100.64.0.0/10 ip daddr { 192.0.2.10/32, 203.0.113.20/32 } tcp dport 22'
    forward = f'    {match} ct state new counter accept comment "tailnet-ssh-relay"'
    nat = f'    {match} counter masquerade comment "tailnet-ssh-relay-nat"'
    assert lines.count(forward) == 1 and lines.count(nat) == 1
    forward_chain = rendered.split('chain forward {', 1)[1].split('\n  }', 1)[0].splitlines()
    assert forward_chain.index('    ct state established,related accept') < forward_chain.index(forward)
    assert 'table inet nat {' in rendered
    pinned = render_template(template, {**variables, 'firewall_dhcpv4_uplink_interface': 'ens3'}).splitlines()
    assert [line for line in pinned if 'tailnet-ssh-relay' in line] == [
        rule.replace('oifname "eth0"', 'oifname "ens3"') for rule in (forward, nat)]
    # The relay adds exactly these two rules; every other line keeps its AWG/Hysteria shape.
    assert [line for line in lines if line not in inert.splitlines()] == [
        '    # CI public SSH relay: Tailnet clients reach only the listed node SSH addresses.', forward,
        *([] if awg else ['table inet nat {', '  chain postrouting {', '    type nat hook postrouting priority 100;']),
        nat]
