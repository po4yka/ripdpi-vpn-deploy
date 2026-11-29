"""ADR 0007 rule 1 over HOSTS and COHORTS: a TCP-capable entry on a hoster family that carries no UDP entry."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def run(hosts: str, cohorts: str, *, make: bool = False) -> subprocess.CompletedProcess:
    env = {key: value for key, value in os.environ.items() if key not in ('MAKEFLAGS', 'MAKEFILES', 'MFLAGS')}
    if make:
        command = ['make', '--no-print-directory', 'hoster-placement-check', f'HOSTS={hosts}', f'COHORTS={cohorts}']
    else:
        command = [sys.executable, str(ROOT / 'scripts/check-hoster-placement.py')]
        env.update(HOSTS=hosts, COHORTS=cohorts)
    return subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize(('hosts', 'cohorts', 'code', 'text'), (
    pytest.param('upcloud:prod,vultr:prod', 'p0,p2-udp', 0, 'TCP on upcloud; UDP on vultr', id='tcp-on-other-family'),
    pytest.param('upcloud:prod', 'p0', 0, 'UDP on none', id='no-udp-entry'),
    pytest.param('vultr:prod', 'device-full', 1, 'UDP entries on vultr have no TCP-capable entry', id='one-family'),
    pytest.param('vultr:prod,vultr:spare', 'p0,p2-udp', 1, 'UDP entries on vultr', id='same-family-two-hosts'),
    # P1 XHTTP on the UDP host does not count: the TCP entry must sit on a family without UDP.
    pytest.param('hetzner:prod,upcloud:prod', 'p1p2,p1p2', 1, 'UDP entries on hetzner, upcloud', id='udp-everywhere'),
    pytest.param('vultr:prod', '', 2, 'one COHORTS profile name per host', id='missing-cohorts'),
    pytest.param('vultr:prod', 'no-such-profile', 2, 'missing-profile-cohort', id='unknown-profile'),
))
def test_placement_verdict(hosts, cohorts, code, text):
    result = run(hosts, cohorts)
    assert result.returncode == code, result.stderr
    assert text in (result.stdout if code == 0 else result.stderr)


def test_make_target_passes_hosts_and_cohorts():
    result = run('vultr:prod', 'device-full', make=True)
    assert result.returncode != 0 and 'UDP entries on vultr' in result.stderr
