#!/usr/bin/env python3
"""Name the missing activation preconditions of the fallback transports for HOSTS and COHORTS.

Capabilities: payload-failover, tcp-reserve and bounded-xhttp-pool (docs/reference/deployment-status.md, "Transport
activation"). Only repository-local configuration is checked: the cohort profiles in ansible/group_vars and the
owned payload probe body. It reads no state, inventory, credentials or secrets, and changes nothing. Preconditions
that need device or live evidence are always reported, because this check cannot see that evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
from urllib.parse import parse_qs, urlsplit

import client_payload
from payload_failover_policy import validate_policy
from payload_probe_content import payload

CAPABILITIES = ('payload-failover', 'tcp-reserve', 'bounded-xhttp-pool')
FAILOVER_EVIDENCE = ('evidence: the paired RIPDPI client with payload-failover support is installed on the device',
                     'evidence: both control origins answer the exact body from the filtered path')
POOL_CLIENT = ('client: a retired XHTTP carrier must close its socket at retirement, so that live connections stay '
               'within max_connections; Xray v26.10.31 and the RIPDPI runtime keep retired sockets until the idle '
               'timeout, so positive retirement limits stay refused')
POOL_EVIDENCE = 'evidence: a tuned recipient profile was accepted on a device'


def failover(hosts: list[str], cohorts: list[str]) -> list[str]:
    policies = [client_payload.context(cohort).get('client_payload_failover') for cohort in cohorts]
    if any(policy != policies[0] for policy in policies):
        return ['config: client_payload_failover differs between the selected profiles']
    if policies[0] is None:
        return ['config: client_payload_failover is null in the selected profiles', *FAILOVER_EVIDENCE]
    try:
        policy = validate_policy(policies[0])
    except ValueError:
        return ['config: client_payload_failover is not a valid version 2 policy', *FAILOVER_EVIDENCE]
    missing = []
    for index, probe in enumerate(policy['probes'], 1):
        parts = urlsplit(probe['url'])
        query = parse_qs(parts.query)
        if parts.path != '/__throttle_probe' or query != {'bytes': [str(probe['expected_bytes'])]}:
            missing.append(f'config: control {index} is not /__throttle_probe?bytes=<expected_bytes> on an owned origin')
        if probe['sha256'] != hashlib.sha256(payload(probe['expected_bytes'])).hexdigest():
            missing.append(f'config: control {index} sha256 is not the owned payload probe body of expected_bytes')
    return missing + list(FAILOVER_EVIDENCE)


def tcp_reserve(hosts: list[str], cohorts: list[str]) -> list[str]:
    missing = [item for item in failover(hosts, cohorts) if not item.startswith('evidence:')]
    udp, tcp = set(), set()
    for host, cohort in zip(hosts, cohorts, strict=True):
        vpn = client_payload.context(cohort).get('vpn', {})
        if vpn.get('enable_hysteria', False):
            udp.add(host)
        if vpn.get('enable_xray_reality', True) or vpn.get('enable_nginx_xhttp', True):
            tcp.add(host)
    if not udp:
        missing.append('config: no selected profile enables Hysteria2, so there is no active UDP member to fail over from')
    # An address-wide block takes out every endpoint of one node; the reserve must sit on another node.
    elif not any(reserve != member for reserve in tcp for member in udp):
        missing.append('config: no REALITY or XHTTP reserve on a node other than the Hysteria2 node')
    return missing + ['evidence: automatic recovery to a TCP reserve was accepted on a device']


def bounded_pool(*_) -> list[str]:
    return [POOL_CLIENT, POOL_EVIDENCE]


CHECKS = {'payload-failover': failover, 'tcp-reserve': tcp_reserve, 'bounded-xhttp-pool': bounded_pool}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capability', nargs='*', choices=CAPABILITIES, help='capabilities to check (default: all)')
    parser.add_argument('--config-only', action='store_true',
                        help='pass when the repository configuration is ready; still list the evidence and client items')
    args = parser.parse_args(argv)
    hosts = list(filter(None, os.environ.get('HOSTS', '').split(',')))
    cohorts = list(filter(None, os.environ.get('COHORTS', '').split(',')))
    if not hosts or len(hosts) != len(cohorts):
        print('transport-activation: set HOSTS=<provider>:<env>,... and one COHORTS profile name per host', file=sys.stderr)
        return 2
    try:
        client_payload.options('ripdpi', hosts=hosts, cohorts=cohorts)
        results = {name: CHECKS[name](hosts, cohorts) for name in args.capability or CAPABILITIES}
    except ValueError as error:
        print(f'transport-activation: {error}', file=sys.stderr)
        return 2
    blocking = 'config:' if args.config_only else ''
    for name, missing in results.items():
        print(f'{name}: ' + ('missing' if any(item.startswith(blocking) for item in missing) else 'ready'))
        for item in missing:
            print(f'  - {item}')
    return 1 if any(item.startswith(blocking) for missing in results.values() for item in missing) else 0


if __name__ == '__main__':
    raise SystemExit(main())
