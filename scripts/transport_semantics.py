#!/usr/bin/env python3
"""Shared transport input relationships; diagnostics contain no input values.

Pure callers supply resolved role/profile context. The CLI consumes one bounded
JSON request on stdin, never secret arguments, and publishes diagnostics only.
"""
from __future__ import annotations

import argparse
import base64
import binascii
from fractions import Fraction
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import urlsplit

WIRE_PROFILE = "awg-3.1-ranges-v1"
HEADERS = tuple(f"h{index}" for index in range(1, 5))
SIGNATURES = tuple(f"i{index}" for index in range(1, 6))
RANGE_SOURCE = "b5928efb6ca19f0153958460c3d141f04abc5c2e"
RANGE_TOOLS = "ee0f0a9aa34ff0a0da4b3433b9512781cfe02843"
DECIMAL = r"(?:0|[1-9][0-9]{0,9})"
HEADER_PATTERN = rf"{DECIMAL}(?:-{DECIMAL})?"
TOKEN = re.compile(r"<(?:(b) 0x([0-9a-f]+)|(r|rd|rc) ([1-9][0-9]{0,3})|(t))>")
DENY_SOURCE_FIELDS = ("domains_url", "domains_sha256", "ranges_url", "ranges_sha256")
DENY_DIGEST = re.compile(r"[0-9a-f]{64}")
PINNED_DENY_SOURCE = re.compile(r"https://[^/\s]+/(?:\S+/)?(?:[0-9a-f]{40}|releases/download/(?!latest/)[^/\s]+)/\S+")


def header_range(value: object) -> tuple[int, int]:
    if not isinstance(value, str) or re.fullmatch(HEADER_PATTERN, value) is None:
        raise ValueError("invalid-awg-header-range")
    parts = value.split("-")
    lower, upper = int(parts[0]), int(parts[-1])
    if upper > 0xFFFFFFFF or lower > upper or (len(parts) == 2 and lower == upper):
        raise ValueError("invalid-awg-header-range")
    return lower, upper


def signature_size(value: object) -> int:
    """Validate canonical source text without creating generated packet bytes."""
    if not isinstance(value, str) or not 1 <= len(value) <= 4096:
        raise ValueError("invalid-awg-signature")
    offset = size = count = 0
    while offset < len(value):
        token = TOKEN.match(value, offset)
        if token is None:
            raise ValueError("invalid-awg-signature")
        literal, hex_bytes, random_kind, length, timestamp = token.groups()
        if literal:
            if len(hex_bytes) % 2:
                raise ValueError("invalid-awg-signature")
            size += len(hex_bytes) // 2
        elif random_kind:
            size += int(length)
        elif timestamp:
            size += 4
        count += 1
        if count > 64 or size > 1280:
            raise ValueError("invalid-awg-signature")
        offset = token.end()
    return size


def profile_errors(raw: dict, path: str, *, allow_placeholders: bool = False) -> list[tuple[str, str]]:
    errors = []
    if raw.get("wire_profile") != WIRE_PROFILE:
        errors.append((f"{path}.wire_profile", "requires the supported AWG wire profile"))
    ranges = []
    for index, name in enumerate(HEADERS, 1):
        value = raw.get(name)
        if allow_placeholders and isinstance(value, str) and re.fullmatch(r"REPLACE(?:_WITH_[A-Z0-9_]+)?", value):
            continue
        try:
            interval = header_range(value)
            if interval[0] <= 4 and interval != (index, index):
                errors.append((f"{path}.{name}", "requires the standard message type or values above four"))
            if any(interval[0] <= prior[1] and prior[0] <= interval[1] for prior in ranges):
                errors.append((path, "header ranges must be pairwise disjoint"))
            ranges.append(interval)
        except ValueError:
            errors.append((f"{path}.{name}", "requires a canonical uint32 range string"))
    for name in SIGNATURES:
        if name in raw:
            try:
                signature_size(raw[name])
            except ValueError:
                errors.append((f"{path}.{name}", "requires a bounded canonical signature program"))
    return errors


def source_errors(raw: dict, source: dict, path: str) -> list[tuple[str, str]]:
    """Earlier peers support singleton headers with their original type mapping."""
    reviewed = (source.get("amneziawg_go_commit") == RANGE_SOURCE
                and source.get("amneziawg_tools_commit") == RANGE_TOOLS)
    if reviewed:
        return []
    if any(name in raw for name in SIGNATURES):
        return [(path, "signature programs require the reviewed source pair")]
    errors = []
    for index, name in enumerate(HEADERS, 1):
        try:
            lower, upper = header_range(raw.get(name))
        except ValueError:
            continue
        if lower != upper:
            errors.append((f"{path}.{name}", "header ranges require the reviewed source pair"))
        elif lower <= 4 and lower != index:
            errors.append((f"{path}.{name}", "requires the standard message type or a value above four"))
    return errors


INTERFACE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}\Z")
PLACEHOLDER = re.compile(r"REPLACE_WITH_[A-Z0-9_]+\Z", re.IGNORECASE | re.ASCII)
AWG_PARAMETERS = {"jc": 4, "jmin": 40, "jmax": 70, "s1": 50, "s2": 100}
AWG_PUBLISHED_PORT = 51820
AWG_PORT_RANGE = (20000, 32767)
AWG_MTU_MIN, AWG_MTU_MAX, AWG_MTU_DEFAULT = 1280, 1420, 1280
MAX_INPUT_BYTES = 4 * 1024 * 1024
EGRESS_CREDENTIALS = (
    "direct_xray_password", "direct_hysteria_password", "warp_xray_password",
    "direct_gateway_password", "warp_gateway_password",
)
XHTTP_PATH = re.compile(r"/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*\Z")
DNS_NAME = re.compile(
    r"(?=^.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
PUBLIC_ORIGIN_TEMPLATE = "https://{{ nginx_xhttp.server_name }}{{ ':' ~ nginx_xhttp_public_port if nginx_xhttp_public_port | int != 443 else '' }}"


PUBLISHED_XHTTP_PATH = "/app-sync"


def xhttp_path_valid(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 256 and XHTTP_PATH.fullmatch(value) is not None


def served_origin(host: object, port: object) -> str:
    if (not isinstance(host, str) or DNS_NAME.fullmatch(host) is None
            or type(port) is not int or not 1 <= port <= 65535):
        raise ValueError("invalid-primary-origin")
    return "https://" + host + ("" if port == 443 else ":" + str(port))


def key_valid(value: object, *, allow_placeholders: bool = False) -> bool:
    if isinstance(value, str) and allow_placeholders and PLACEHOLDER.fullmatch(value):
        return True
    try:
        raw = base64.b64decode(value, validate=True) if isinstance(value, str) else b""
        return len(raw) == 32 and any(raw) and base64.b64encode(raw).decode() == value
    except (ValueError, TypeError, binascii.Error):
        return False


def origin_valid(value: object) -> bool:
    if not isinstance(value, str) or any(ord(char) < 33 for char in value):
        return False
    try:
        url = urlsplit(value)
        host = url.hostname
        if not host:
            return False
        try:
            address = ipaddress.ip_address(host)
            authority = "[" + str(address) + "]" if address.version == 6 else str(address)
        except ValueError:
            if DNS_NAME.fullmatch(host) is None:
                return False
            authority = host
        port = url.port
        return (url.scheme == "https" and url.username is None and url.password is None
                and not url.path and not url.query and not url.fragment
                and (port is None or 1 <= port <= 65535)
                and value == "https://" + authority + ("" if port in (None, 443) else ":" + str(port)))
    except ValueError:
        return False


XHTTP_TUNING_BOUNDS = {"max_connections": 4}


def xhttp_tuning(raw: dict) -> dict:
    """The bounded-pool profile is qualified only for the exact native engine."""
    tuning = raw.get("xhttp_tuning")
    if "xhttp_tuning" not in raw:
        return {}
    if (raw.get("version") != "v26.10.31" or not isinstance(tuning, dict)
            or set(tuning) != {"profile", *XHTTP_TUNING_BOUNDS}
            or tuning.get("profile") != "bounded-pool" or raw.get("xhttp_mode", "auto") != "stream-up"
            or any(type(tuning.get(key)) is not int or not 1 <= tuning[key] <= maximum
                   for key, maximum in XHTTP_TUNING_BOUNDS.items())):
        raise ValueError("invalid-xhttp-tuning")
    return {"maxConnections": tuning["max_connections"], "hMaxRequestTimes": 0,
            "hMaxReusableSecs": 0, "cMaxReuseTimes": 0}


def xhttp_bundle_tag(tag: str) -> str:
    if tag.endswith(":alternate"):
        return "p1-xhttp-_alternate-" + tag.removeprefix("p1-xhttp-").removesuffix(":alternate")
    return tag


def xhttp_endpoints(doc: dict, context: dict) -> list[dict]:
    """Resolve only configured direct listeners, retaining each TLS identity."""
    frontend = {**context.get("nginx_xhttp", {}), **doc.get("nginx_xhttp", {})}
    primary = {"name": "primary", "host": frontend.get("server_name"),
               "port": context.get("nginx_xhttp_public_port", 8443)}
    served_origin(primary["host"], primary["port"])
    enabled = frontend.get("fallback_enabled", False)
    if type(enabled) is not bool:
        raise ValueError("invalid-xhttp-alternate")
    if "acme" in frontend:
        managed_http_acme(frontend["acme"], primary["host"])
        if enabled or "cert_pem" in frontend or "key_pem" in frontend:
            raise ValueError("conflicting-xhttp-tls-authority")
    endpoints = [primary]
    if enabled:
        alternate = {"name": "alternate", "host": frontend.get("fallback_server_name", primary["host"]),
                     "port": context.get("nginx_xhttp_fallback_port", 2083)}
        served_origin(alternate["host"], alternate["port"])
        cdn = {**context.get("cdn_front", {}), **doc.get("cdn_front", {})}
        reserved = (primary["port"], context.get("xray_port", 443), context.get("xray_fallback_port", 0),
                    cdn.get("port", context.get("cdn_front_port", 8443)))
        if alternate["port"] in reserved:
            raise ValueError("invalid-xhttp-alternate")
        if alternate["host"] != primary["host"] and not all(
                isinstance(frontend.get(key), str) and frontend[key].strip()
                for key in ("fallback_cert_pem", "fallback_key_pem")):
            raise ValueError("missing-xhttp-alternate-tls")
        endpoints.append(alternate)
    return endpoints


def xhttp_errors(doc: dict, context: dict) -> list[tuple[str, str]]:
    raw = doc.get("xray", {})
    errors = []
    if not isinstance(raw, dict) or not xhttp_path_valid(raw.get("xhttp_path")):
        errors.append(("xray.xhttp_path", "must be a bounded nonroot path of slash-separated alphanumeric underscore or dash segments"))
    elif raw["xhttp_path"] == PUBLISHED_XHTTP_PATH:
        errors.append(("xray.xhttp_path", "must not be the published example path; generate a random one"))
    if raw and isinstance(raw, dict) and raw.get("xhttp_mode", "auto") not in ("auto", "packet-up", "stream-up"):
        errors.append(("xray.xhttp_mode", "must be an admitted XHTTP mode"))
    if isinstance(raw, dict):
        try:
            xhttp_tuning(raw)
        except ValueError:
            errors.append(("xray.xhttp_tuning", "requires exact qualified engine and bounded typed fields"))
    if doc.get("nginx_xhttp") or context.get("nginx_xhttp"):
        try:
            xhttp_endpoints(doc, context)
        except (AttributeError, TypeError, ValueError):
            errors.append(("nginx_xhttp", "invalid direct endpoint identity port or alternate TLS authority"))
    origin = context.get("public_site_canonical_url")
    if origin is not None:
        frontend = doc.get("nginx_xhttp", {})
        try:
            expected = served_origin(frontend.get("server_name"), context.get("nginx_xhttp_public_port", 8443))
        except (AttributeError, ValueError):
            expected = None
        if expected is None or not origin_valid(origin) or origin != expected:
            errors.append(("public_site_canonical_url", "must match the served primary HTTPS host and port"))
    return errors



def hostname_valid(value):
    if not isinstance(value, str) or DNS_NAME.fullmatch(value) is None:
        return False
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return True
    return False


def managed_http_acme(raw, primary):
    """Admit a fixed public HTTP-01 authority before host mutation."""
    if (not isinstance(raw, dict) or set(raw) != {"email", "domains"}
            or not isinstance(raw["email"], str) or len(raw["email"]) > 254
            or re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", raw["email"]) is None
            or not isinstance(raw["domains"], list) or not 1 <= len(raw["domains"]) <= 4
            or any(not hostname_valid(name) or len(name) > 253 or name != name.lower() for name in raw["domains"])
            or raw["domains"][0] != primary or len(set(raw["domains"])) != len(raw["domains"])):
        raise ValueError("invalid-http-acme-authority")
    return raw


def hysteria_native_acme(raw):
    """Admit only the role-owned native certificate cache and HTTP challenge."""
    if (not isinstance(raw, dict) or set(raw) != {'domains', 'email', 'ca', 'dir', 'type', 'http'}
            or raw.get('ca') != 'letsencrypt' or raw.get('dir') != '/var/lib/hysteria/acme'
            or raw.get('type') != 'http' or raw.get('http') != {'altPort': 80}
            or type(raw['http']['altPort']) is not int
            or not isinstance(raw.get('domains'), list) or len(raw['domains']) != 1):
        raise ValueError('invalid-native-acme-authority')
    managed_http_acme({key: raw[key] for key in ('domains', 'email')}, raw['domains'][0])
    return raw


def ech_config(raw):
    """Parse the supported X25519/HKDF-SHA256 ECHConfigList wire contract."""
    import base64
    if not isinstance(raw, str) or not 1 <= len(raw) <= 16384:
        raise ValueError("invalid-ech-config")
    try:
        data = base64.b64decode(raw, validate=True)
        if base64.b64encode(data).decode() != raw:
            raise ValueError()
        def vector(blob, width=2):
            if len(blob) < width:
                raise ValueError()
            size = int.from_bytes(blob[:width], 'big')
            if size > len(blob) - width:
                raise ValueError()
            return blob[width:width+size], blob[width+size:]
        configs, rest = vector(data)
        if rest or not configs:
            raise ValueError()
        result, ids = [], set()
        while configs:
            version, configs = configs[:2], configs[2:]
            body, configs = vector(configs)
            if version != b'\xfe\x0d' or len(body) < 3 or body[0] in ids or body[1:3] != b'\x00\x20':
                raise ValueError()
            ids.add(body[0])
            public, body = vector(body[3:])
            suites, body = vector(body)
            if len(public) != 32 or not suites or len(suites) % 4 or not body:
                raise ValueError()
            if any(suites[i:i+2] != b'\x00\x01' or suites[i+2:i+4] not in (b'\x00\x01', b'\x00\x02', b'\x00\x03') for i in range(0, len(suites), 4)):
                raise ValueError()
            name, body = vector(body[1:], 1)
            extensions, body = vector(body)
            name = name.decode('ascii')
            if body or extensions or not hostname_valid(name) or len(result) >= 4:
                raise ValueError()
            result.append(name)
        return result
    except (ValueError, UnicodeError, IndexError):
        raise ValueError("invalid-ech-config") from None


def ech_keys_config(pem, *, verify_private=False):
    """Return only public bytes derived from bounded Hysteria ECH KEYS PEM."""
    import base64
    if not isinstance(pem, str) or len(pem) > 32768:
        raise ValueError("invalid-ech-authority")
    blocks = re.findall(r'-----BEGIN (ECH KEYS|ECH CONFIGS)-----\s*([A-Za-z0-9+/=\s]+?)\s*-----END \1-----', pem)
    if [kind for kind, _ in blocks] not in (['ECH KEYS'], ['ECH KEYS', 'ECH CONFIGS']):
        raise ValueError("invalid-ech-authority")
    remainder = re.sub(r'-----BEGIN (ECH KEYS|ECH CONFIGS)-----\s*[A-Za-z0-9+/=\s]+?\s*-----END \1-----', '', pem)
    if remainder.strip():
        raise ValueError("invalid-ech-authority")
    try:
        raw = base64.b64decode(''.join(blocks[0][1].split()), validate=True)
        configs = b''
        count = 0
        while raw:
            if len(raw) < 38 or raw[:2] != b'\x00\x20':
                raise ValueError()
            size = int.from_bytes(raw[34:36], 'big')
            if size < 4 or 36+size > len(raw) or count >= 4:
                raise ValueError()
            if verify_private:
                from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
                public = X25519PrivateKey.from_private_bytes(raw[2:34]).public_key().public_bytes_raw()
                if raw[45:77] != public:
                    raise ValueError()
            configs += raw[36:36+size]
            raw = raw[36+size:]
            count += 1
        if not configs:
            raise ValueError()
        config = len(configs).to_bytes(2, 'big') + configs
        encoded = base64.b64encode(config).decode()
        ech_config(encoded)
        if len(blocks) == 2 and base64.b64decode(''.join(blocks[1][1].split()), validate=True) != config:
            raise ValueError()
        return encoded
    except (ValueError, IndexError, OverflowError):
        raise ValueError("invalid-ech-authority") from None


def hysteria_port_hopping(ports, interval):
    """Validate the producer's fixed-range policy without exposing input values."""
    if (not isinstance(ports, str) or len(ports) > 11
            or not re.fullmatch(r"[0-9]+[:-][0-9]+", ports)):
        raise ValueError('invalid-hysteria-hopping')
    lower, upper = map(int, re.split(r"[:-]", ports))
    if not 1 <= lower <= upper <= 65535:
        raise ValueError('invalid-hysteria-hopping')
    if (not isinstance(interval, str) or len(interval) > 32
            or not re.fullmatch(r"[0-9]+[smh]", interval)):
        raise ValueError('invalid-hysteria-hopping')
    milliseconds = int(interval[:-1]) * {'s': 1000, 'm': 60000, 'h': 3600000}[interval[-1]]
    if not 5000 <= milliseconds <= 9223372036854:
        raise ValueError('invalid-hysteria-hopping')
    return dict(ports=f'{lower}:{upper}', interval=interval)


def _hysteria_hop_milliseconds(raw):
    """Match the client's exact Go duration units without rounding."""
    if not isinstance(raw, str) or not 1 <= len(raw.encode('utf-8')) <= 128:
        raise ValueError('invalid-hysteria-hopping')
    units = {'h': 3600000, 'm': 60000, 's': 1000, 'ms': 1,
             'us': Fraction(1, 1000), 'µs': Fraction(1, 1000),
             'μs': Fraction(1, 1000), 'ns': Fraction(1, 1000000)}
    total, offset = Fraction(0), 0
    for match in re.finditer(r'([0-9]+(?:\.[0-9]*)?|\.[0-9]+)(ns|us|µs|μs|ms|s|m|h)', raw):
        value = Fraction(match[1]) * units[match[2]]
        if match.start() != offset or (value * 1000000).denominator != 1:
            raise ValueError('invalid-hysteria-hopping')
        total += value
        offset = match.end()
    if offset != len(raw) or total.denominator != 1 or not 5000 <= total <= 9223372036854:
        raise ValueError('invalid-hysteria-hopping')
    return int(total)


def hysteria_hopping_matches(outbound, hopping):
    """Compare two present policies; an extras-only policy remains valid."""
    if not any(name in outbound for name in ('server_ports', 'hop_interval', 'hop_interval_max')):
        return True
    values = outbound.get('server_ports')
    values = [values] if isinstance(values, str) else values
    if (not isinstance(values, list) or not 1 <= len(values) <= 65535
            or not all(isinstance(value, str) for value in values)
            or sum(map(len, values)) + len(values) - 1 > 1048576):
        raise ValueError('invalid-hysteria-hopping')
    ranges = []
    for value in values:
        if not re.fullmatch(r'[0-9]{1,5}(?::[0-9]{1,5})?', value):
            raise ValueError('invalid-hysteria-hopping')
        bounds = list(map(int, value.split(':')))
        lower, upper = bounds[0], bounds[-1]
        if not 1 <= lower <= upper <= 65535:
            raise ValueError('invalid-hysteria-hopping')
        ranges.append((lower, upper))
    merged = []
    for lower, upper in sorted(ranges):
        if merged and lower <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], upper))
        else:
            merged.append((lower, upper))
    minimum = _hysteria_hop_milliseconds(outbound.get('hop_interval', '30s'))
    maximum = (_hysteria_hop_milliseconds(outbound['hop_interval_max'])
               if 'hop_interval_max' in outbound else minimum)
    expected = hysteria_port_hopping(hopping['ports'], hopping['interval'])
    return (merged == [tuple(map(int, expected['ports'].split(':')))]
            and minimum == maximum == _hysteria_hop_milliseconds(expected['interval']))


def hysteria_client_policy(raw, default):
    """Select the server's BBR policy or whole-Mbps client hints for this host."""
    resource = raw.get('resource_profile', default)
    if resource in ('bbr-conservative', 'bbr-standard'):
        return {'bbr_profile': resource.removeprefix('bbr-')}
    if resource != 'bandwidth-capped':
        raise ValueError('invalid-hysteria-resource-profile')
    result = {}
    for target, field, default in (('up_mbps', 'bandwidth_down', '200 mbps'),
                                   ('down_mbps', 'bandwidth_up', '100 mbps')):
        value = raw.get(field, default)
        match = re.fullmatch(r'([1-9][0-9]*)\s*(bps|kbps|mbps|gbps)', value) if isinstance(value, str) and len(value) <= 32 else None
        if not match:
            raise ValueError('invalid-hysteria-bandwidth')
        rate = int(match[1]) * {'bps': 1, 'kbps': 1000, 'mbps': 1000000, 'gbps': 1000000000}[match[2]]
        if rate > 1000000000:
            raise ValueError('invalid-hysteria-bandwidth')
        result[target] = (rate + 999999) // 1000000
    return result


def hysteria_profile_errors(raw):
    import hashlib
    import base64
    errors = []
    password = raw.get('salamander_password')
    if raw.get('salamander_enabled') is True and (not isinstance(password, str) or not password):
        errors.append(('hysteria.salamander_password', 'required when Salamander is enabled'))
    tuning = raw.get('resource_profile')
    if 'resource_profile' in raw and tuning not in ('bandwidth-capped', 'bbr-conservative', 'bbr-standard'):
        errors.append(('hysteria.resource_profile', 'unsupported resource profile'))
    if tuning is not None and raw.get('version') != 'v2.13.0':
        errors.append(('hysteria.resource_profile', 'exact supported runtime required'))
    for field in ('bandwidth_up', 'bandwidth_down'):
        value = raw.get(field)
        if value is not None:
            match = re.fullmatch(r'([1-9][0-9]*)\s*(bps|kbps|mbps|gbps)', value) if isinstance(value, str) and len(value) <= 32 else None
            if not match or int(match[1]) * {'bps':1,'kbps':1000,'mbps':1000000,'gbps':1000000000}[match[2]] > 1000000000:
                errors.append(('hysteria.' + field, 'bandwidth must be positive and at most 1 Gbps'))
    if 'ech' not in raw:
        return errors
    ech = raw['ech']
    fields = {'profile', 'generation', 'inner_name', 'public_name', 'config_list', 'keys_pem'}
    try:
        if not isinstance(ech, dict) or set(ech) != fields or ech['profile'] != 'ech-required':
            raise ValueError()
        if raw.get('version') != 'v2.13.0' or raw.get('salamander_enabled', False) is not False:
            raise ValueError()
        names = ech_config(ech['config_list'])
        if (not hostname_valid(ech['inner_name']) or ech['inner_name'] == ech['public_name']
                or any(name != ech['public_name'] for name in names)
                or ech_keys_config(ech['keys_pem'], verify_private=True) != ech['config_list']
                or hashlib.sha256(base64.b64decode(ech['config_list'])).hexdigest() != ech['generation']
                or not origin_valid(raw.get('masquerade_url'))
                or urlsplit(raw['masquerade_url']).hostname != ech['inner_name']
                or raw.get('server_name', ech['inner_name']) != ech['inner_name']):
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        errors.append(('hysteria.ech', 'invalid coordinated ECH authority or profile'))
    return errors

def hysteria_errors(raw: object, canonical_origin: object = None) -> list[tuple[str, str]]:
    if not isinstance(raw, dict):
        return [("hysteria", "must be a mapping")]
    errors = hysteria_profile_errors(raw)
    if 'acme' in raw:
        try:
            managed_http_acme(raw['acme'], raw.get('server_name'))
            if len(raw['acme']['domains']) != 1 or any(key in raw for key in ('cert_pem', 'key_pem', 'ech')):
                raise ValueError()
        except (TypeError, ValueError, KeyError):
            errors.append(('hysteria.acme', 'requires one fixed HTTP-01 identity and exclusive native TLS authority'))
    if raw.get("masquerade_type", "proxy") != "proxy":
        errors.append(("hysteria.masquerade_type", "only owned HTTPS proxy is supported"))
    if not origin_valid(raw.get("masquerade_url")):
        errors.append(("hysteria.masquerade_url", "must be an HTTPS origin"))
    if canonical_origin is not None and (not origin_valid(canonical_origin)
                                        or raw.get("masquerade_url") != canonical_origin):
        errors.append(("hysteria.masquerade_url", "must match the owned canonical origin"))
    if "clients" in raw:
        clients = raw["clients"]
        if not isinstance(clients, list) or any(not isinstance(item, dict) for item in clients):
            errors.append(("hysteria.clients", "must be a client collection"))
        else:
            names = set()
            passwords = set()
            for index, item in enumerate(clients):
                name, password = item.get("name"), item.get("password")
                if not isinstance(name, str) or not name or not isinstance(password, str) or not password:
                    errors.append((f"hysteria.clients.{index}", "invalid userpass client"))
                    continue
                if name in names:
                    errors.append(("hysteria.clients", "duplicate name"))
                if password in passwords:
                    errors.append(("hysteria.clients", "duplicate device password"))
                names.add(name)
                passwords.add(password)
    return errors


def mtg_errors(raw: object, *, allow_placeholders: bool = False) -> list[tuple[str, str]]:
    """Admit only the FakeTLS form accepted by the pinned mtg runtime."""
    value = raw.get("mtproto_secret") if isinstance(raw, dict) else None
    path = "probe_matrix_target_secrets.mtproto_secret"
    if isinstance(value, str) and allow_placeholders and PLACEHOLDER.fullmatch(value):
        return []
    try:
        if not isinstance(value, str) or not 1 <= len(value) <= 540:
            raise ValueError
        if re.fullmatch(r"(?:[0-9a-fA-F]{2})+", value):
            decoded = bytes.fromhex(value)
        else:
            if re.fullmatch(r"[A-Za-z0-9_-]+", value) is None:
                raise ValueError
            decoded = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
            if base64.urlsafe_b64encode(decoded).decode().rstrip("=") != value:
                raise ValueError
        if len(decoded) < 18 or decoded[0] != 0xee or not any(decoded[1:17]):
            raise ValueError
        host = decoded[17:].decode("ascii")
        if "." not in host or not hostname_valid(host.lower()):
            raise ValueError
    except (ValueError, UnicodeError, binascii.Error):
        return [(path, "requires FakeTLS prefix, a nonzero sixteen-byte key and a valid hostname")]
    return []


def reality_key_errors(xray, *, allow_placeholders=False):
    if not isinstance(xray, dict):
        return [('xray', 'missing REALITY authority')]
    private, public = xray.get('reality_private_key'), xray.get('reality_public_key')
    if allow_placeholders and all(isinstance(key, str) and PLACEHOLDER.fullmatch(key) for key in (private, public)):
        return []
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    for field, value in (('reality_private_key', private), ('reality_public_key', public)):
        if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{43}', value):
            raw = base64.urlsafe_b64decode(value + '=')
            if any(raw) and base64.urlsafe_b64encode(raw).decode().rstrip('=') == value:
                continue
        return [('xray.' + field, 'expected a canonical unpadded 32-byte REALITY key')]
    derived = X25519PrivateKey.from_private_bytes(base64.urlsafe_b64decode(private + '=')).public_key().public_bytes_raw()
    if base64.urlsafe_b64encode(derived).decode().rstrip('=') != public:
        return [('xray.reality_public_key', 'REALITY key pair does not match')]
    return []


def cohort_errors(raw: object, *, allow_placeholders: bool = False) -> list[tuple[str, str]]:
    if not isinstance(raw, dict):
        return [("xray", "must be a mapping")]
    errors = []
    clients, cohorts = raw.get("clients", []), raw.get("cohorts", [])
    if not isinstance(clients, list) or any(not isinstance(item, dict) for item in clients):
        return [("xray.clients", "must be a client collection")]
    wire_ids = set()
    for index, item in enumerate(clients):
        value = item.get("short_id")
        if isinstance(value, str) and allow_placeholders and PLACEHOLDER.fullmatch(value):
            continue
        path = f"xray.clients.{index}.short_id"
        if not isinstance(value, str) or re.fullmatch(r"(?:[0-9a-fA-F]{2}){1,8}", value) is None:
            errors.append((path, "must be nonempty even-length hex of at most eight bytes"))
            continue
        wire_id = bytes.fromhex(value).ljust(8, b"\x00")
        if wire_id in wire_ids:
            errors.append(("xray.clients", "duplicate short_id wire value"))
        wire_ids.add(wire_id)
    authentication_ids = set()
    for item in clients:
        value = item.get("uuid")
        if not isinstance(value, str) or re.fullmatch(
                r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value) is None:
            continue
        authentication_id = bytearray.fromhex(value.replace("-", ""))
        authentication_id[6:8] = b"\x00\x00"
        authentication_id = bytes(authentication_id)
        if authentication_id in authentication_ids:
            errors.append(("xray.clients", "duplicate UUID authentication identity"))
        authentication_ids.add(authentication_id)
    names = [item.get("name") for item in clients]
    string_names = [name for name in names if isinstance(name, str)]
    known_names = set(string_names)
    if any(not isinstance(name, str) or not name for name in names):
        errors.append(("xray.clients", "invalid client name"))
    if len(string_names) != len(known_names):
        errors.append(("xray.clients", "duplicate name"))
    if not isinstance(cohorts, list):
        return errors + [("xray.cohorts", "must be a cohort collection")]
    cohort_names = set()
    for index, item in enumerate(cohorts):
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or not name:
            errors.append((f"xray.cohorts.{index}.name", "invalid cohort name"))
        elif name in cohort_names:
            errors.append(("xray.cohorts", "duplicate name"))
        else:
            cohort_names.add(name)
        path = f"xray.cohorts.{index}.clients"
        refs = item.get("clients") if isinstance(item, dict) else None
        if not isinstance(refs, list):
            errors.append((path, "explicit client references are required"))
            continue
        if any(not isinstance(ref, str) or not ref for ref in refs):
            errors.append((path, "invalid client reference"))
            continue
        if len(set(refs)) != len(refs):
            errors.append((path, "duplicate client reference"))
        if any(ref not in known_names for ref in refs):
            errors.append((path, "unknown xray client reference"))
    return errors


def parameter_errors(raw: dict, path: str, *, allow_placeholders: bool = False) -> list[tuple[str, str]]:
    errors = profile_errors(raw, path, allow_placeholders=allow_placeholders)
    effective = {**AWG_PARAMETERS, **raw}
    for name in AWG_PARAMETERS:
        value = effective.get(name)
        maximum = 128 if name == "jc" else 1280
        if type(value) is not int or not 0 <= value <= maximum:
            errors.append((f"{path}.{name}", "invalid bounded integer"))
    if all(type(effective.get(name)) is int for name in ("jmin", "jmax")) and effective["jmin"] > effective["jmax"]:
        errors.append((path, "junk bounds must be ordered"))
    if (all(type(effective.get(name)) is int for name in ("s1", "s2"))
            and 148 + effective["s1"] == 92 + effective["s2"]):
        errors.append((path, "initiation and response sizes must differ"))
    return errors


def awg_published_shape(item: dict) -> bool:
    """Junk count and bounds, or both padding sizes, of the published set identify it without the rest."""
    return any(all(item.get(name) == AWG_PARAMETERS[name] for name in names)
               for names in (("jc", "jmin", "jmax"), ("s1", "s2")))


def generate_awg_shape() -> dict:
    """Draw one instance's junk, padding and port values; never the published set."""
    def draw(low: int, high: int) -> int:
        return low + secrets.randbelow(high - low + 1)

    while True:
        jmin = draw(20, 80)
        shape = {"jc": draw(3, 8), "jmin": jmin, "jmax": jmin + draw(20, 200), "s1": draw(15, 150), "s2": draw(15, 150)}
        if not awg_published_shape(shape) and 148 + shape["s1"] != 92 + shape["s2"]:
            return {"listen_port": draw(*AWG_PORT_RANGE), **shape}


def awg_dns_valid(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 4:
        return False
    try:
        return (len(set(value)) == len(value)
                and all(isinstance(server, str) and ipaddress.IPv4Address(server).is_global
                        and str(ipaddress.IPv4Address(server)) == server for server in value))
    except (ValueError, TypeError):
        return False


def effective_awg_instances(raw: object, defaults: object = None, cohort: object = None) -> list[dict]:
    """Resolve the sole instance authority without repairing old peer layouts."""
    if not isinstance(raw, dict) or set(raw) != {"instances"}:
        raise ValueError("invalid-awg-contract")
    instances = raw["instances"]
    if not isinstance(instances, list) or not instances or any(not isinstance(item, dict) for item in instances):
        raise ValueError("invalid-awg-contract")
    fields = {"name", "listen_port", "address_v4", "address_v6", "server_private_key", "peers",
              "mtu", "s3", "s4", "wire_profile", *AWG_PARAMETERS, *HEADERS, *SIGNATURES}
    if any(set(item) - fields for item in instances):
        raise ValueError("invalid-awg-contract")
    defaults = defaults if isinstance(defaults, dict) else {}
    cohort = cohort if isinstance(cohort, dict) else {}
    if set(cohort) - fields or any(name in defaults for name in SIGNATURES):
        raise ValueError("unsupported-awg-policy")
    return [{**AWG_PARAMETERS, "mtu": cohort.get("mtu", defaults.get("mtu", AWG_MTU_DEFAULT)),
             "dns_servers": ["1.1.1.1", "1.0.0.1"],
             **{key: value for key, value in cohort.items() if key in fields - {"name", "mtu"}},
             **{key: value for key, value in defaults.items() if key in (
                 "listen_port", "address_v4", "address_v6", "dns_servers")},
             **item} for item in instances]


def awg_errors(raw: object, defaults: object = None, cohort: object = None, *,
               allow_placeholders: bool = False, source: dict | None = None,
               production: bool = False) -> list[tuple[str, str]]:
    if not isinstance(raw, dict):
        return [("amneziawg_secrets", "must be a mapping")]
    defaults = defaults if isinstance(defaults, dict) else {}
    cohort = cohort if isinstance(cohort, dict) else {}
    try:
        instances = effective_awg_instances(raw, defaults, cohort)
    except ValueError:
        return [("amneziawg_secrets.instances", "must be the sole nonempty instance authority")]
    errors = []
    for layer in [raw, defaults, cohort, *instances]:
        for name in ("s3", "s4"):
            if type(layer.get(name, 0)) is not int or layer.get(name, 0) != 0:
                errors.append(("amneziawg_secrets", "S3/S4 must remain zero"))
    selected = [(f"amneziawg_secrets.instances.{index}", item) for index, item in enumerate(instances)]
    names, ports, claims = set(), set(), []
    server_addresses = set()
    key_owners: dict[str, str] = {}
    device_names = set()
    for path, item in selected:
        if type(item["mtu"]) is not int or not AWG_MTU_MIN <= item["mtu"] <= AWG_MTU_MAX:
            errors.append((f"{path}.mtu", "requires an integer from 1280 through 1420"))
        if not awg_dns_valid(item["dns_servers"]):
            errors.append(("amneziawg.dns_servers", "requires one to four distinct global IPv4 DNS addresses"))
        name = item.get("name")
        if not isinstance(name, str) or not INTERFACE.fullmatch(name):
            errors.append((f"{path}.name", "invalid interface name"))
        elif name in names:
            errors.append(("amneziawg_secrets.instances", "duplicate name"))
        else:
            names.add(name)
        port = item.get("listen_port", defaults.get("listen_port"))
        if port is not None:
            if type(port) is not int or not 1 <= port <= 65535:
                errors.append((f"{path}.listen_port", "invalid port"))
            elif port in ports:
                errors.append(("amneziawg_secrets.instances", "duplicate listen_port"))
            else:
                ports.add(port)
        if production:
            migrate = ("replace it with generated values (scripts/transport_semantics.py --generate-awg-shape), "
                       "open the new port in public_listeners, deploy, then redeliver every device configuration: "
                       "docs/reference/awg-cohorts.md")
            if port == AWG_PUBLISHED_PORT:
                errors.append((f"{path}.listen_port", "production refuses the WireGuard default port; " + migrate))
            if awg_published_shape(item):
                errors.append((path, "production refuses the published junk or padding values; " + migrate))
        for field, version in (("address_v4", 4), ("address_v6", 6)):
            if field not in item:
                errors.append((f"{path}.{field}", "both server address families are required"))
            else:
                try:
                    if not isinstance(item[field], str):
                        raise ValueError
                    address = ipaddress.ip_interface(item[field])
                    if (address.version != version or address.ip.is_multicast or address.ip.is_unspecified
                            or address.ip.is_loopback or address.ip.is_link_local):
                        raise ValueError
                    server_addresses.add((version, int(address.ip)))
                except (ValueError, TypeError):
                    errors.append((f"{path}.{field}", "invalid interface address family or CIDR"))
        errors.extend(parameter_errors(item, path, allow_placeholders=allow_placeholders))
        errors.extend(source_errors(item, source or {}, path))
        server_key = item.get("server_private_key")
        if not key_valid(server_key, allow_placeholders=allow_placeholders):
            errors.append((f"{path}.server_private_key", "invalid canonical 32-byte key"))
        peers = item.get("peers")
        if not isinstance(peers, list) or any(not isinstance(peer, dict) for peer in peers):
            errors.append((f"{path}.peers", "must be a peer collection"))
            continue
        local_names, local_keys, local_psks = set(), set(), set()
        for index, peer in enumerate(peers):
            peer_path = f"{path}.peers.{index}"
            peer_name = peer.get("name")
            if not isinstance(peer_name, str) or not peer_name:
                errors.append((f"{peer_path}.name", "invalid device name"))
            elif peer_name in local_names:
                errors.append((f"{path}.peers", "duplicate name"))
            else:
                local_names.add(peer_name)
            if peer.get("address_kind", "device") == "device" and isinstance(peer_name, str):
                if peer_name in device_names:
                    errors.append((f"{path}.peers", "duplicate device name across instances"))
                device_names.add(peer_name)
            for field, seen in (("public_key", local_keys), ("preshared_key", local_psks)):
                value = peer.get(field)
                if not key_valid(value, allow_placeholders=allow_placeholders):
                    errors.append((f"{peer_path}.{field}", "invalid canonical 32-byte key"))
                    continue
                if allow_placeholders and PLACEHOLDER.fullmatch(value):
                    continue
                if value in seen:
                    errors.append((f"{path}.peers", f"duplicate {field}"))
                seen.add(value)
                previous = key_owners.get(value)
                if previous is not None and previous != peer_name:
                    errors.append((f"{path}.peers", "key material reused between devices"))
                if isinstance(peer_name, str):
                    key_owners[value] = peer_name
                if value == server_key:
                    errors.append((peer_path, "server and peer key material must differ"))
            if peer.get("public_key") == peer.get("preshared_key"):
                errors.append((peer_path, "peer public and preshared keys must differ"))
            kind = peer.get("address_kind", "device")
            if kind not in ("device", "routed"):
                errors.append((f"{peer_path}.address_kind", "unsupported address kind"))
            prefixes = peer.get("allowed_ips")
            if (not isinstance(prefixes, dict) or not prefixes
                    or set(prefixes) - {"ipv4", "ipv6"}
                    or (kind == "device" and set(prefixes) != {"ipv4", "ipv6"})):
                errors.append((f"{peer_path}.allowed_ips", "requires typed address families; devices require both"))
                continue
            for family, prefix in prefixes.items():
                version = 4 if family == "ipv4" else 6
                try:
                    network = ipaddress.ip_network(prefix, strict=True)
                    if not isinstance(prefix, str) or network.version != version or str(network) != prefix:
                        raise ValueError
                    if kind == "device":
                        server = ipaddress.ip_interface(item[f"address_v{version}"])
                        reserved = {server.ip, server.network.network_address}
                        if version == 4:
                            reserved.add(server.network.broadcast_address)
                        if (network.prefixlen != network.max_prefixlen
                                or network.network_address not in server.network
                                or network.network_address in reserved
                                or network.network_address.is_multicast or network.network_address.is_loopback
                                or network.network_address.is_link_local or network.network_address.is_unspecified):
                            raise ValueError
                except (ValueError, TypeError, KeyError):
                    errors.append((f"{peer_path}.allowed_ips.{family}", "requires a canonical family prefix; devices need an unreserved host in their instance pool"))
                    continue
                claims.append((network.version, int(network.network_address),
                               int(network.broadcast_address), f"{peer_path}.allowed_ips.{family}"))
    family, previous_end = 0, -1
    for version, start, end, claim_path in sorted(claims):
        if any(version == server_version and start <= address <= end
               for server_version, address in server_addresses):
            errors.append((claim_path, "peer prefix contains an instance server address"))
        if version != family:
            family, previous_end = version, -1
        if start <= previous_end:
            errors.append((claim_path, "conflicting peer address claim"))
        previous_end = max(previous_end, end)
    return errors


def egress_errors(raw: object, vpn: object = None, *, required: bool = False,
                  allow_placeholders: bool = False) -> list[tuple[str, str]]:
    """Validate private service authority without exposing credential values."""
    vpn = vpn if isinstance(vpn, dict) else {}
    xray_enabled = bool(vpn.get("enable_xray_reality", True)
                        or vpn.get("enable_nginx_xhttp", False))
    hysteria_enabled = bool(vpn.get("enable_hysteria", False))
    active = required and (xray_enabled or hysteria_enabled)
    if active and not vpn.get("enable_transport_egress", True):
        return [("vpn.enable_transport_egress", "required for enabled proxy transports")]
    if raw is None and not active:
        return []
    if not isinstance(raw, dict):
        return [("transport_egress_secrets", "must be a credential mapping")]
    errors = []
    if set(raw) - set(EGRESS_CREDENTIALS):
        errors.append(("transport_egress_secrets", "unknown credential field"))
    needed = set()
    if active:
        needed.add("direct_gateway_password")
        if xray_enabled:
            needed.add("direct_xray_password")
        if hysteria_enabled:
            needed.add("direct_hysteria_password")
        if xray_enabled and vpn.get("enable_warp_outbound", False):
            needed.update(("warp_xray_password", "warp_gateway_password"))
    values = set()
    for name in EGRESS_CREDENTIALS:
        if name not in raw:
            if name in needed:
                errors.append(("transport_egress_secrets." + name, "required for enabled path"))
            continue
        value = raw[name]
        path = "transport_egress_secrets." + name
        if (allow_placeholders and isinstance(value, str)
                and PLACEHOLDER.fullmatch(value)):
            continue
        if (not isinstance(value, str) or not 32 <= len(value) <= 128
                or any(ord(char) < 32 or ord(char) > 126 for char in value)
                or PLACEHOLDER.fullmatch(value)):
            errors.append((path, "must be a non-placeholder printable ASCII credential of 32 to 128 bytes"))
        elif value in values:
            errors.append((path, "service credentials must be distinct"))
        else:
            values.add(value)
    return errors


def transport_errors(doc: object, context: object = None, *, sections: list[str] | None = None,
                     allow_placeholders: bool = False) -> list[tuple[str, str]]:
    if not isinstance(doc, dict):
        return [("transport", "must be a mapping")]
    context = context if isinstance(context, dict) else {}
    if context.get("public_site_canonical_url") == PUBLIC_ORIGIN_TEMPLATE:
        try:
            context = {**context, "public_site_canonical_url": served_origin(
                doc.get("nginx_xhttp", {}).get("server_name"), context.get("nginx_xhttp_public_port", 8443))}
        except (AttributeError, ValueError):
            return [("public_site_canonical_url", "invalid served primary origin")]
    require_egress = bool(context.get("require_transport_egress",
                                    sections is not None and "egress" in sections))
    if sections is None:
        vpn = context.get("vpn")
        if isinstance(vpn, dict):
            sections = []
            if vpn.get("enable_xray_reality", True) or vpn.get("enable_nginx_xhttp", False):
                sections.append("xray")
            if vpn.get("enable_amneziawg", False):
                sections.append("awg")
            if vpn.get("enable_hysteria", False):
                sections.append("hysteria")
        else:
            sections = [name for name, field in (("xray", "xray"), ("awg", "amneziawg_secrets"), ("hysteria", "hysteria")) if field in doc]
        if "probe_matrix_target_secrets" in doc:
            sections.append("mtg")
        if "transport_egress_secrets" in doc or context.get("require_transport_egress", False):
            sections.append("egress")
    errors = []
    if "mtg" in sections:
        errors.extend(mtg_errors(doc.get("probe_matrix_target_secrets"), allow_placeholders=allow_placeholders))
    if "xray" in sections:
        errors.extend(cohort_errors(doc.get("xray"), allow_placeholders=allow_placeholders))
        xray = doc.get('xray')
        if ((not isinstance(context.get('vpn'), dict) or context['vpn'].get('enable_xray_reality', True))
                and (context.get('require_reality_pair') or isinstance(xray, dict)
                     and {'reality_private_key', 'reality_public_key'} & xray.keys())):
            errors.extend(reality_key_errors(xray, allow_placeholders=allow_placeholders))
    vpn = context.get("vpn")
    if (isinstance(vpn, dict) and vpn.get('enable_hysteria_realm', False)
            and isinstance(doc.get('hysteria'), dict) and 'acme' in doc['hysteria']):
        errors.append(('hysteria.acme', 'Realm requires supplied PEM authority; native ACME cannot supply it'))
    if ("xhttp" in sections
            or ("xray" in sections and (not isinstance(vpn, dict) or vpn.get("enable_nginx_xhttp", False)))
            or ("hysteria" in sections and isinstance(vpn, dict) and vpn.get("enable_nginx_xhttp", False))):
        errors.extend(xhttp_errors(doc, context))
    if "awg" in sections:
        errors.extend(awg_errors(doc.get("amneziawg_secrets"), context.get("amneziawg"), context.get("amneziawg_cohort"), allow_placeholders=allow_placeholders, source=doc,
                                 production="prod" in (context.get("env"), context.get("build_environment"))))

    if "hysteria" in sections:
        errors.extend(hysteria_errors(doc.get("hysteria"), context.get("public_site_canonical_url")))
        if (isinstance(doc.get('hysteria'), dict) and 'acme' in doc['hysteria']
                and isinstance(vpn, dict) and vpn.get('enable_hysteria', False)
                and vpn.get('enable_nginx_xhttp', False)):
            errors.append(('hysteria.acme', 'native HTTP-01 requires its own public TCP/80 listener'))
    if "egress" in sections:
        errors.extend(egress_errors(doc.get("transport_egress_secrets"), context.get("vpn"),
                                    required=require_egress,
                                    allow_placeholders=allow_placeholders))
        errors.extend(destination_filter_errors(doc.get("destination_filter"), context.get("vpn")))
    return errors


def destination_filter_errors(raw: object, vpn: object) -> list[tuple[str, str]]:
    """Admit pinned deny sources; the digest alone cannot make a moving URL reviewable."""
    if not isinstance(vpn, dict) or not vpn.get("enable_destination_filter", False):
        return []
    if vpn.get("enable_cascade_ingress", False):
        return [("vpn.enable_destination_filter", "cascade ingress bypasses the normalizer")]
    if not isinstance(raw, dict) or set(raw) - {*DENY_SOURCE_FIELDS, "allow_domains"}:
        return [("destination_filter", "must be a mapping of known fields")]
    errors = []
    for field in DENY_SOURCE_FIELDS:
        value = raw.get(field)
        pattern = DENY_DIGEST if field.endswith("_sha256") else PINNED_DENY_SOURCE
        if not isinstance(value, str) or not pattern.fullmatch(value):
            errors.append(("destination_filter." + field, "must be a pinned source and digest"))
    return errors


def selected_context(context: object, sections: list[str] | None) -> dict:
    """Load only the selected, repository-owned technical AWG cohort for CLI IO."""
    context = dict(context) if isinstance(context, dict) else {}
    vpn = context.get("vpn", {})
    if not isinstance(vpn, dict):
        raise ValueError
    selected = "awg" in sections if sections is not None else vpn.get("enable_amneziawg", False)
    name = os.environ.get("AWG_COHORT") or vpn.get("awg_cohort", "")
    if not selected or not name:
        return context
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}", name):
        raise ValueError
    import yaml
    directory = Path(__file__).resolve().parent.parent / "ansible/roles/amneziawg/vars/cohorts"
    path = directory / (name + ".yml")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_INPUT_BYTES:
        raise ValueError
    try:
        cohort = yaml.safe_load(path.read_text())
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ValueError from None
    if not isinstance(cohort, dict) or not isinstance(cohort.get("amneziawg_cohort"), dict):
        raise ValueError
    override = context.get("amneziawg_cohort", {})
    if not isinstance(override, dict):
        raise ValueError
    context["amneziawg_cohort"] = {**cohort["amneziawg_cohort"], **override}
    return context


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--section", action="append", choices=("xray", "xhttp", "awg", "hysteria", "egress", "mtg"))
    parser.add_argument("--generate-awg-shape", action="store_true",
                        help="Print generated listen_port, jc, jmin, jmax, s1 and s2 for one new instance as YAML.")
    args = parser.parse_args()
    if args.generate_awg_shape:
        for name, value in generate_awg_shape().items():
            print(f"{name}: {value}")
        return 0
    try:
        payload = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(payload) > MAX_INPUT_BYTES:
            raise ValueError
        request = json.loads(payload)
        if not isinstance(request, dict):
            raise ValueError
        doc = request.get("secrets", request)
        context = selected_context(request.get("context"), args.section)
        errors = transport_errors(doc, context if "context" in request or context else None, sections=args.section)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        print("transport: invalid bounded JSON input", file=sys.stderr)
        return 1
    for path, message in errors:
        print(f"{path}: {message}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
