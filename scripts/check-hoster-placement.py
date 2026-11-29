#!/usr/bin/env python3
"""Check rule 1 of docs/decisions/0007-hoster-diverse-fallback-placement.md over HOSTS and COHORTS.

A fleet whose hosts carry a UDP entry (P2 Hysteria2 or AmneziaWG) needs at least one TCP-capable entry (P0 REALITY
or P1 XHTTP) on a hoster family that carries no UDP entry. The provider root in each HOSTS item names the hoster
family; the protocols come from the cohort profile toggles in ansible/group_vars. It reads no state, inventory,
credentials or secrets.
"""
from __future__ import annotations

import os
import sys

import client_payload


def families(hosts: list[str], cohorts: list[str]) -> tuple[set[str], set[str]]:
    """Return the hoster families that carry TCP-capable and UDP entries."""
    tcp, udp = set(), set()
    for host, cohort in zip(hosts, cohorts, strict=True):
        vpn = client_payload.context(cohort).get('vpn', {})
        family = host.split(':')[0]
        # Same defaults as the bundle materializer: P0 and P1 are on unless a profile turns them off.
        if vpn.get('enable_xray_reality', True) or vpn.get('enable_nginx_xhttp', True):
            tcp.add(family)
        if vpn.get('enable_hysteria', False) or vpn.get('enable_amneziawg', False):
            udp.add(family)
    return tcp, udp


def violation(hosts: list[str], cohorts: list[str]) -> str | None:
    tcp, udp = families(hosts, cohorts)
    if udp and not tcp - udp:
        return (f"hoster-placement: UDP entries on {', '.join(sorted(udp))} have no TCP-capable entry on another "
                "hoster family; add a P0 or P1 host on a different provider")
    return None


def main() -> int:
    hosts = list(filter(None, os.environ.get('HOSTS', '').split(',')))
    cohorts = list(filter(None, os.environ.get('COHORTS', '').split(',')))
    if not hosts or len(hosts) != len(cohorts):
        print('hoster-placement: set HOSTS=<provider>:<env>,... and one COHORTS profile name per host', file=sys.stderr)
        return 2
    try:
        client_payload.options('ripdpi', hosts=hosts, cohorts=cohorts)
        message = violation(hosts, cohorts)
    except ValueError as error:
        print(f'hoster-placement: {error}', file=sys.stderr)
        return 2
    if message:
        print(message, file=sys.stderr)
        return 1
    tcp, udp = families(hosts, cohorts)
    print(f"hoster-placement: ok (TCP on {', '.join(sorted(tcp)) or 'none'}; UDP on {', '.join(sorted(udp)) or 'none'})")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
