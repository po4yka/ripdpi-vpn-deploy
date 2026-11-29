#!/usr/bin/env python3
"""Admit a node address into a client bundle only on fresh, signed filtered-side TCP, TLS and bulk-transfer evidence
and only when its recorded ASN is outside the Avoid tier of contract/hoster-asn-tiers.json."""
from __future__ import annotations

import argparse
import base64
import importlib.util
import datetime as dt
import ipaddress
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / 'contract' / 'node-address-check.schema.json'
MAX_AGE = dt.timedelta(days=7)
CLOCK_SKEW = dt.timedelta(minutes=5)
MAX_FILE_BYTES = 16384
MAX_ASN_FILE_BYTES = 1048576
TIERS = ROOT / 'contract' / 'hoster-asn-tiers.json'

NOT_CONFIGURED = 'address-admission: set ADDRESS_ATTESTATION_DIR and ADDRESS_VANTAGE_KEYS before bundle admission'
INVALID = 'address-admission: an attestation is malformed, unsigned, from the future or from an untrusted vantage'
NO_RESULT = ('address-admission: no fresh filtered-side TCP, TLS and bulk result for a node address; '
             'run the address check before bundle admission')
ONE_FAILED = ('address-admission: one filtered-side vantage failed a node address; '
              'recheck from a second independent vantage or recreate the node')
BLOCK_CLOSED = ('address-admission: two independent filtered-side vantages failed the /24 block of a node; '
                'recreate the node with a new address')

ASN_NOT_CONFIGURED = ('address-admission: set ADDRESS_ASN_FILE to the probe-asn records of the node addresses '
                      'before bundle admission')
ASN_UNKNOWN = ('address-admission: no ASN record for a node address; append the output of '
               'scripts/probe-asn.sh <node-address> to ADDRESS_ASN_FILE')
AVOID = ('address-admission: AS{asn} ({family}) is in the Avoid tier of contract/hoster-asn-tiers.json; '
         'recreate the node on another hoster family, or list the ASN in ADDRESS_AVOID_ASN_ACK to accept the risk')
TIERS_INVALID = 'address-admission: contract/hoster-asn-tiers.json is unreadable or malformed'
AVOID_ACKNOWLEDGED = ('address-admission: WARNING: AS{asn} ({family}) is in the Avoid tier and is admitted only because '
                      'ADDRESS_AVOID_ASN_ACK lists it; a post-handshake cut on the hoster family affects this node')
NOT_MEASURED = ('address-admission: WARNING: AS{asn} ({family}) is not measured under the post-handshake cut; '
                'usable, not claimed safe')


class AdmissionRefused(ValueError):
    """The node address must not enter a client bundle."""


Evidence = tuple  # (address, vantage key bytes, checked_at, outcome)


def signed_bytes(record: dict) -> bytes:
    """RFC 8785 bytes for the ASCII-only, integer-only document without its signature."""
    body = {key: value for key, value in record.items() if key != 'signature'}
    return json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def outcome(probes: dict) -> str:
    # ICMP never decides. A completed handshake alone is no pass: a cut after the first TLS record keeps it working.
    stages = (probes['tcp'], probes['tls'], probes['bulk'])
    if stages == ('pass', 'pass', 'pass'):
        return 'pass'
    if 'fail' in stages:
        return 'fail'
    return 'inconclusive'


def trusted_keys(path: Path) -> set[bytes]:
    keys = set()
    for line in path.read_text(encoding='ascii').splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            key = base64.b64decode(line, validate=True)
            if len(key) != 32:
                raise ValueError('vantage key is not a raw Ed25519 public key')
            keys.add(key)
    return keys


def verify(record: object, keys: set[bytes], validator, now: dt.datetime) -> Evidence | None:
    """Return the evidence of a valid fresh record, None when stale."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if not isinstance(record, dict) or any(validator.iter_errors(record)):
        raise AdmissionRefused(INVALID)
    # JSON Schema accepts 443.0 as an integer; RFC 8785 signers never emit it.
    if type(record['schema_version']) is not int or type(record['port']) is not int:
        raise AdmissionRefused(INVALID)
    probes, signature = record['probes'], record['signature']
    key = base64.b64decode(signature['public_key'])
    try:
        address = ipaddress.ip_address(record['address'])
        checked = dt.datetime.strptime(record['checked_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
        if (str(address) != record['address'] or (probes['tls'] != 'not_run' and probes['tcp'] != 'pass')
                or (probes['bulk'] != 'not_run' and probes['tls'] != 'pass')):
            raise ValueError('inconsistent attestation')
        if key not in keys:
            raise ValueError('untrusted vantage')
        Ed25519PublicKey.from_public_bytes(key).verify(base64.b64decode(signature['value']), signed_bytes(record))
    except (ValueError, InvalidSignature):
        raise AdmissionRefused(INVALID) from None
    if checked > now + CLOCK_SKEW:
        raise AdmissionRefused(INVALID)
    if now - checked > MAX_AGE:
        return None
    return address, key, checked, outcome(probes)


def load(directory: Path, keys_path: Path, now: dt.datetime) -> list[Evidence]:
    import jsonschema

    try:
        validator = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding='utf-8')))
        keys = trusted_keys(keys_path)
    except (OSError, ValueError):
        raise AdmissionRefused(NOT_CONFIGURED) from None
    evidence = []
    for path in sorted(directory.glob('*.json')):
        try:
            if not path.is_file() or path.is_symlink():
                raise ValueError('attestation is not a regular file')
            with path.open('rb') as handle:
                data = handle.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                raise ValueError('attestation too large')
            record = json.loads(data.decode('utf-8'))
        except (OSError, ValueError):
            raise AdmissionRefused(INVALID) from None
        result = verify(record, keys, validator, now)
        if result is not None:
            evidence.append(result)
    return evidence


def decide(evidence: list[Evidence], address: str) -> None:
    try:
        node = ipaddress.ip_address(address)
    except ValueError:
        raise AdmissionRefused(INVALID) from None
    # Only the newest result of each vantage for each address counts.
    latest: dict[tuple[bytes, object], tuple[dt.datetime, str]] = {}
    for seen, key, checked, result in evidence:
        if (key, seen) not in latest or checked > latest[key, seen][0]:
            latest[key, seen] = (checked, result)
    # Two independent control points close a /24 even when another vantage passed; IPv6 is judged per address.
    block = ipaddress.ip_network(f'{node}/24', strict=False) if node.version == 4 else ipaddress.ip_network(node)
    failed = {key for (key, seen), (_, result) in latest.items() if result == 'fail' and seen in block}
    if len(failed) >= 2:
        raise AdmissionRefused(BLOCK_CLOSED)
    if any(seen == node and result == 'pass' for (_, seen), (_, result) in latest.items()):
        return
    raise AdmissionRefused(ONE_FAILED if failed else NO_RESULT)


def recorded_asn(records: Path, address: str) -> int:
    """ASN of the newest probe-asn record (IP, ASN, PREFIX, COUNTRY, ORG; tab-separated) for the address."""
    try:
        with records.open('rb') as handle:
            data = handle.read(MAX_ASN_FILE_BYTES + 1)
        if len(data) > MAX_ASN_FILE_BYTES:
            raise ValueError('ASN record file too large')
        lines = data.decode('utf-8').splitlines()
        node = ipaddress.ip_address(address)
    except (OSError, ValueError):
        raise AdmissionRefused(ASN_NOT_CONFIGURED) from None
    asn = None
    for line in lines:
        fields = line.split('\t')
        try:
            seen = ipaddress.ip_address(fields[0])
        except ValueError:
            continue  # not a probe-asn record line
        if seen == node and len(fields) >= 2:
            value = fields[1]
            asn = int(value) if value.isascii() and value.isdigit() and int(value) > 0 else None
    if asn is None:
        raise AdmissionRefused(ASN_UNKNOWN)
    return asn


def tier_warning(address: str, env) -> str | None:
    """Raise AdmissionRefused for an unacknowledged Avoid-tier ASN; return the warning to print, if any."""
    records = env.get('ADDRESS_ASN_FILE')
    if not records:
        raise AdmissionRefused(ASN_NOT_CONFIGURED)
    asn = recorded_asn(Path(records), address)
    spec = importlib.util.spec_from_file_location('hoster_avoid_asns', ROOT / 'scripts' / 'hoster-avoid-asns.py')
    tiers = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(tiers)
        entries = tiers.load(TIERS)
    except (OSError, SystemExit):  # load() exits with a diagnostic that names a local path
        raise AdmissionRefused(TIERS_INVALID) from None
    entry = next((e for e in entries if e['asn'] == asn), {'family': 'unlisted', 'tier': 'unmeasured'})
    text = {'asn': asn, 'family': entry['family']}
    if entry['tier'] == 'avoid':
        acknowledged = {value.upper().removeprefix('AS') for value in env.get('ADDRESS_AVOID_ASN_ACK', '').replace(',', ' ').split()}
        if str(asn) not in acknowledged:
            raise AdmissionRefused(AVOID.format(**text))
        return AVOID_ACKNOWLEDGED.format(**text)
    return NOT_MEASURED.format(**text) if entry['tier'] == 'unmeasured' else None


def require(address: str, *, env=os.environ, now: dt.datetime | None = None) -> str | None:
    """Raise AdmissionRefused unless a trusted filtered-side vantage reached the address and its ASN is admitted.

    Return the hoster-tier warning; bundle paths keep stderr clean, so only the operator CLI prints it.
    """
    directory, keys = env.get('ADDRESS_ATTESTATION_DIR'), env.get('ADDRESS_VANTAGE_KEYS')
    if not directory or not keys or not Path(directory).is_dir():
        raise AdmissionRefused(NOT_CONFIGURED)
    decide(load(Path(directory), Path(keys), now or dt.datetime.now(dt.timezone.utc)), address)
    return tier_warning(address, env)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address', help='node address exactly as the bundle publishes it')
    args = parser.parse_args()
    try:
        warning = require(args.address)
    except AdmissionRefused as error:
        print(error, file=sys.stderr)
        return 1
    if warning:
        print(warning, file=sys.stderr)
    print('address-admission: admitted')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
