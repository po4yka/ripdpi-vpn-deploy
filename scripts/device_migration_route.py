#!/usr/bin/env python3
"""Private bounded route probe, supervised by the controller's total deadline."""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import sys
from urllib.parse import urlsplit

from opslib.authenticated_http import https_origin


def probe(value):
    if not isinstance(value, dict) or set(value) != {'origin', 'address', 'token', 'expected_size', 'expected_sha256', 'expected_status'}:
        raise ValueError('invalid-route-input')
    origin = urlsplit(https_origin(value['origin']))
    ipaddress.ip_address(value['address'])
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}', value['token']):
        raise ValueError('invalid-route-token')
    size = value['expected_size']
    if (value['expected_status'] not in (200, 410) or type(value['expected_status']) is not int
            or type(size) is not int or not re.fullmatch(r'[0-9a-f]{64}', value['expected_sha256'])
            or (value['expected_status'] == 200 and not 1 <= size <= 2 * 1024 * 1024)
            or (value['expected_status'] == 410 and size != 0)):
        raise ValueError('invalid-route-body')
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    connection = http.client.HTTPSConnection(origin.hostname, origin.port or 443, timeout=10, context=context)
    try:
        raw = socket.create_connection((value['address'], origin.port or 443), timeout=10)
        try:
            connection.sock = context.wrap_socket(raw, server_hostname=origin.hostname)
        except BaseException:
            raw.close()
            raise
        connection.request('GET', '/sub/' + value['token'], headers={'Cache-Control': 'no-cache'})
        response = connection.getresponse()
        if response.status != value['expected_status']:
            raise ValueError('route-status-mismatch')
        lengths = response.headers.get_all('Content-Length', [])
        transfers = response.headers.get_all('Transfer-Encoding', [])
        if (not lengths and not transfers
                or transfers and (lengths or len(transfers) != 1 or not response.chunked)
                or lengths and (len(lengths) != 1 or not re.fullmatch(r'[0-9]+', lengths[0]))):
            raise ValueError('route-body-mismatch')
        body = response.read(4097 if response.status == 410 else size + 1)
        if (lengths and int(lengths[0]) != len(body) or response.status == 410 and len(body) > 4096
                or response.status == 200 and (len(body) != size or hashlib.sha256(body).hexdigest() != value['expected_sha256'])):
            raise ValueError('route-body-mismatch')
    finally:
        connection.close()


def main():
    try:
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            return 2
        probe(json.loads(raw))
        return 0
    except (OSError, ValueError, TypeError, RecursionError, http.client.HTTPException):
        return 2


if __name__ == '__main__':
    sys.exit(main())
