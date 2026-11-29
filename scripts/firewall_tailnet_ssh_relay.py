"""One bounded Tailnet-to-public SSH relay contract for the egress node firewall."""

import ipaddress
import json
import re
import sys

from transport_destination_policy import IPV4_DENY

DENIED = tuple(ipaddress.IPv4Network(value) for value in IPV4_DENY)
ERROR = 'invalid-tailnet-ssh-relay'


def validate(policy):
    """Accept {} or {'destinations': [1..16 unique public IPv4 /32], 'port': 1..65535}."""
    try:
        if not isinstance(policy, dict):
            raise ValueError
        if not policy:
            return
        destinations, port = policy['destinations'], policy['port']
        if (set(policy) != {'destinations', 'port'} or not isinstance(destinations, list)
                or not 1 <= len(destinations) <= 16 or len(set(destinations)) != len(destinations)
                or type(port) is not int or not 1 <= port <= 65535):
            raise ValueError
        for value in destinations:
            if not isinstance(value, str) or not value.endswith('/32'):
                raise ValueError
            network = ipaddress.IPv4Network(value)
            if str(network) != value or any(network.subnet_of(denied) for denied in DENIED):
                raise ValueError
    except (ValueError, TypeError, KeyError):
        raise ValueError(ERROR) from None


if __name__ == '__main__':
    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict) or set(request) != {'policy', 'enabled', 'uplink'}:
            raise ValueError
        validate(request['policy'])
        uplink = request['uplink']
        if request['policy'] and (request['enabled'] is not True or not isinstance(uplink, str)
                                  or uplink in {'lo', 'tailscale0'}
                                  or not re.fullmatch(r'[A-Za-z0-9._-]{1,15}', uplink)):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise SystemExit(ERROR) from None
