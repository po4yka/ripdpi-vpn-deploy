"""Fallback transport activation preconditions are named from repository-local profiles, never assumed."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from payload_probe_content import payload

ROOT = Path(__file__).resolve().parents[2]


def policy(*, sha=None, query='bytes=65536'):
    probes = [{'url': f'https://control-{name}.example.net/__throttle_probe?{query}', 'expected_bytes': 65536,
               'sha256': sha or hashlib.sha256(payload(65536)).hexdigest()} for name in ('a', 'b')]
    return {'schema_version': 2, 'selector_tag': 'select', 'probes': probes, 'interval_seconds': 300,
            'timeout_seconds': 10, 'failure_threshold': 3, 'recovery_threshold': 3, 'cooldown_seconds': 600,
            'max_backoff_seconds': 1800}


@pytest.fixture
def tree(tmp_path):
    """A copy of the scripts and profile inputs, so a test profile can carry a failover policy."""
    shutil.copytree(ROOT / 'scripts', tmp_path / 'scripts', ignore=shutil.ignore_patterns('tests', '__pycache__'))
    shutil.copytree(ROOT / 'ansible/group_vars', tmp_path / 'ansible/group_vars')
    shutil.copy2(ROOT / 'ansible/role-tiers.yml', tmp_path / 'ansible/role-tiers.yml')
    (tmp_path / 'ansible/roles/snell/defaults').mkdir(parents=True)
    shutil.copy2(ROOT / 'ansible/roles/snell/defaults/main.yml', tmp_path / 'ansible/roles/snell/defaults/main.yml')
    return tmp_path


def profile(tree, name, value, **toggles):
    vpn = dict(yaml.safe_load((ROOT / 'ansible/group_vars/vpn-p0.yml').read_text())['vpn'], **toggles)
    (tree / f'ansible/group_vars/vpn-{name}.yml').write_text(yaml.safe_dump({'vpn': vpn, 'client_payload_failover': value}))


def run(tree, hosts, cohorts, *args):
    env = dict(os.environ, HOSTS=hosts, COHORTS=cohorts)
    return subprocess.run([sys.executable, str(tree / 'scripts/check-transport-activation.py'), *args],
                          env=env, capture_output=True, text=True, timeout=60)


def test_production_defaults_name_every_missing_precondition():
    result = subprocess.run([sys.executable, str(ROOT / 'scripts/check-transport-activation.py')],
                            env=dict(os.environ, HOSTS='upcloud:prod,vultr:prod', COHORTS='p0,p2-udp'),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 1
    assert result.stdout.count(': missing') == 3
    assert 'config: client_payload_failover is null in the selected profiles' in result.stdout
    assert 'client: a retired XHTTP carrier must close its socket at retirement' in result.stdout


def test_valid_policy_with_a_reserve_on_another_node_passes_config_only(tree):
    profile(tree, 'tcp', policy(), enable_hysteria=False)
    profile(tree, 'udp', policy(), enable_xray_reality=False, enable_nginx_xhttp=False, enable_hysteria=True)
    result = run(tree, 'upcloud:prod,vultr:prod', 'tcp,udp', '--config-only', 'payload-failover', 'tcp-reserve')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'payload-failover: ready' in result.stdout and 'tcp-reserve: ready' in result.stdout
    assert 'evidence: automatic recovery to a TCP reserve was accepted on a device' in result.stdout
    assert run(tree, 'upcloud:prod,vultr:prod', 'tcp,udp', 'payload-failover').returncode == 1


@pytest.mark.parametrize(('value', 'message'), (
    pytest.param(policy(sha='0' * 64), 'control 1 sha256 is not the owned payload probe body', id='foreign-body'),
    pytest.param(policy(query='bytes=1024'), 'control 1 is not /__throttle_probe?bytes=<expected_bytes>',
                 id='size-mismatch'),
    pytest.param({'schema_version': 1}, 'not a valid version 2 policy', id='invalid-policy'),
))
def test_policy_that_the_owned_control_cannot_answer_is_named(tree, value, message):
    profile(tree, 'both', value, enable_hysteria=True)
    result = run(tree, 'upcloud:prod', 'both', '--config-only', 'payload-failover')
    assert result.returncode == 1 and message in result.stdout


def test_reserve_on_the_hysteria_node_only_is_named(tree):
    profile(tree, 'both', policy(), enable_hysteria=True)
    result = run(tree, 'upcloud:prod', 'both', '--config-only', 'tcp-reserve')
    assert result.returncode == 1
    assert 'no REALITY or XHTTP reserve on a node other than the Hysteria2 node' in result.stdout


def test_policies_that_differ_between_profiles_are_named(tree):
    profile(tree, 'one', policy())
    profile(tree, 'two', None)
    result = run(tree, 'upcloud:prod,vultr:prod', 'one,two', '--config-only', 'payload-failover')
    assert result.returncode == 1 and 'differs between the selected profiles' in result.stdout
