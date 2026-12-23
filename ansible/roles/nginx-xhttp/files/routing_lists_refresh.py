#!/usr/bin/python3
"""Refresh client routing lists from a moving feed and publish only admitted pairs.

The feed is untrusted input that decides which destinations leave the tunnel, so
a candidate must satisfy the operator's policy before it replaces served files.
Any refusal leaves the previous generation in place.
"""

import bisect
import hashlib
import http.client
import ipaddress
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CONFIG_PATH = '/etc/vpn-routing-lists.json'
FILES = ('geosite.dat', 'geoip.dat')
TIMEOUT_SECONDS = 60
GENERATIONS = 'generations'
KEEP_GENERATIONS = 2
MANIFEST = 'manifest.json'
PLAIN, REGEX, DOMAIN, FULL = 0, 1, 2, 3
INVERSE_MATCH = 3
MAPPED_IPV4 = ipaddress.ip_network('::ffff:0:0/96')
LOCAL_RANGES = tuple(map(ipaddress.ip_network, (
    '10.0.0.0/8', '100.64.0.0/10', '127.0.0.0/8', '169.254.0.0/16', '172.16.0.0/12', '192.168.0.0/16',
    '224.0.0.0/4', '::1/128', 'fc00::/7', 'fe80::/10', 'ff00::/8')))
LOCAL_NAMES = frozenset(('internal', 'lan', 'local', 'localhost'))
BLOCK_MAX_BYTES = 32 << 20
MAX_BLOCK_RULES = 10000
BLOCK_NAME = re.compile(r'[a-z0-9_-]+(\.[a-z0-9_-]+)*')


class Refused(Exception):
    """A categorical refusal; the category is safe to log."""


class _HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != 'https':
            raise Refused('feed-redirect-not-https')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, limit):
    opener = urllib.request.build_opener(_HttpsOnlyRedirects)
    request = urllib.request.Request(url, headers={'User-Agent': 'vpn-routing-lists'})
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(limit + 1)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
        raise Refused('feed-unreachable') from error
    if len(body) > limit:
        raise Refused('feed-too-large')
    return body


def _varint(data, offset):
    value = shift = 0
    while True:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7f) << shift
        shift += 7
        if byte < 0x80:
            return value, offset
        if shift > 63:
            raise ValueError('varint')


def _fields(data):
    offset = 0
    while offset < len(data):
        key, offset = _varint(data, offset)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, offset = _varint(data, offset)
        elif wire == 2:
            size, offset = _varint(data, offset)
            value = data[offset:offset + size]
            if len(value) != size:
                raise ValueError('truncated')
            offset += size
        else:
            raise ValueError('wire-type')
        yield field, value


def _entries(data, parse_item):
    """Parse a v2ray list: repeated {1: tag, 2: repeated item}."""
    tags = {}
    try:
        for field, entry in _fields(data):
            if field != 1:
                continue
            tag, items = None, []
            for inner, value in _fields(entry):
                if inner == 1:
                    tag = value.decode().lower()
                elif inner == 2:
                    items.append(parse_item(value))
                elif inner == INVERSE_MATCH and value:
                    raise Refused('feed-unbounded-rule')
            if tag is None or tag in tags:
                raise ValueError('tag')
            tags[tag] = items
    except (ValueError, IndexError, TypeError, AttributeError) as error:
        raise Refused('feed-malformed') from error
    return tags


def _domain(raw):
    kind, value = PLAIN, ''
    for field, item in _fields(raw):
        if field == 1:
            kind = item
        elif field == 2:
            value = item.decode().lower()
    return kind, value


def _cidr(raw):
    address, prefix = b'', 0
    for field, item in _fields(raw):
        if field == 1:
            address = item
        elif field == 2:
            prefix = item
    return ipaddress.ip_network((address, prefix), strict=False)


def parse_geosite(data):
    return _entries(data, _domain)


def parse_geoip(data):
    return _entries(data, _cidr)


def _tags(rules, scheme):
    prefix = scheme + ':'
    return [rule[len(prefix):].lower() for rule in rules if rule.startswith(prefix)]


def _host(name):
    return name.lower().rstrip('.')


def _direct_sites(config, sites):
    for rule in config['profile']['DirectSites']:
        scheme, _, value = rule.partition(':')
        if scheme == 'geosite':
            for kind, name in sites[value.lower()]:
                yield kind, name, False
        elif scheme in ('domain', 'full'):
            name = _host(value)
            if not BLOCK_NAME.fullmatch(name):
                raise Refused('feed-broad-domain')
            yield DOMAIN if scheme == 'domain' else FULL, name, name in LOCAL_NAMES
        else:
            raise Refused('block-unbounded-direct' if config.get('block') else 'feed-unbounded-rule')


def _direct_networks(profile, addresses):
    for rule in profile['DirectIp']:
        if rule.startswith('geoip:'):
            for network in addresses[rule.partition(':')[2].lower()]:
                yield network, False
        else:
            try:
                network = ipaddress.ip_network(rule)
            except ValueError as error:
                raise Refused('feed-malformed') from error
            yield network, any(network.version == local.version and network.subnet_of(local) for local in LOCAL_RANGES)


def _site_matches(host, domains, exact):
    return host in exact or any(suffix in domains for suffix in _suffixes(host))


def admit(config, sites, addresses):
    """Refuse a candidate that could widen what leaves the tunnel."""
    profile = config['profile']
    policy = config['policy']
    direct_sites = _tags(profile['DirectSites'], 'geosite')
    direct_ips = _tags(profile['DirectIp'], 'geoip')
    referenced_sites = direct_sites + _tags(profile['ProxySites'] + profile.get('BlockSites', []), 'geosite')
    referenced_ips = direct_ips + _tags(profile['ProxyIp'] + profile.get('BlockIp', []), 'geoip')
    for tag in referenced_sites:
        if not sites.get(tag):
            raise Refused('feed-missing-tag')
    for tag in referenced_ips:
        if not addresses.get(tag):
            raise Refused('feed-missing-tag')

    allowed_labels = set(policy['single_label_allow'])
    domains, exact = set(), set()
    for kind, value, local in _direct_sites(config, sites):
        if kind not in (DOMAIN, FULL):
            raise Refused('feed-unbounded-rule')
        labels = value.split('.')
        if not all(labels) or (len(labels) < 2 and not local and value not in allowed_labels):
            raise Refused('feed-broad-domain')
        (domains if kind == DOMAIN else exact).add(value)
    canaries = [ipaddress.ip_address(value) for value in policy['must_not_direct_ips']]
    for network, local in _direct_networks(profile, addresses):
        floor = policy['min_ipv4_prefix'] if network.version == 4 else policy['min_ipv6_prefix']
        if (not local and network.prefixlen < floor) or (network.version == 6 and network.overlaps(MAPPED_IPV4)):
            raise Refused('feed-broad-network')
        if any(address in network for address in canaries):
            raise Refused('feed-direct-canary')

    for host in policy['must_direct']:
        if not _site_matches(_host(host), domains, exact):
            raise Refused('feed-lost-required-direct')
    for host in policy['must_not_direct']:
        if _site_matches(_host(host), domains, exact):
            raise Refused('feed-direct-canary')


def _suffixes(name):
    labels = name.split('.')
    return ['.'.join(labels[index:]) for index in range(len(labels))]


def _deny_lines(block, key):
    try:
        body = download(block[f'{key}_url'], BLOCK_MAX_BYTES)
    except Refused as refusal:
        raise Refused(str(refusal).replace('feed-', 'block-', 1)) from refusal
    if hashlib.sha256(body).hexdigest() != block[f'{key}_sha256']:
        raise Refused('block-digest-mismatch')
    try:
        return [line.decode('ascii').lower() for line in map(bytes.strip, body.splitlines())
                if line and not line.startswith(b'#')]
    except UnicodeDecodeError as error:
        raise Refused('block-malformed') from error


def _intervals(networks):
    merged = {4: [], 6: []}
    for network in sorted(networks, key=lambda item: (item.version, int(item.network_address))):
        low, high = int(network.network_address), int(network.broadcast_address)
        spans = merged[network.version]
        if spans and low <= spans[-1][1] + 1:
            spans[-1][1] = max(spans[-1][1], high)
        else:
            spans.append([low, high])
    return {version: ([low for low, _ in spans], [high for _, high in spans]) for version, spans in merged.items()}


def _allow_name(value):
    """Match the server's allow-list spelling: lowercase IDNA A-labels."""
    try:
        return _host(value).encode('idna').decode('ascii').lower()
    except UnicodeError:
        return None


def block_rules(config, sites, addresses):
    """Client block rules for deny entries that direct rules would route around the server."""
    block = config.get('block')
    if not block:
        return [], []
    profile = config['profile']
    if not profile.get('RouteOrder', '').startswith('block'):
        raise Refused('block-order')
    domains, exact = set(), set()
    for kind, value, _ in _direct_sites(config, sites):
        (domains if kind == DOMAIN else exact).add(value)

    deny = set(_deny_lines(block, 'domains'))
    rules = {f'domain:{name}' for name in deny if any(suffix in domains for suffix in _suffixes(name))}
    rules.update(f'domain:{value}' for value in domains if any(suffix in deny for suffix in _suffixes(value)))
    rules.update(f'full:{value}' for value in exact if any(suffix in deny for suffix in _suffixes(value)))
    allow = {name for name in map(_allow_name, block.get('allow_domains', [])) if name}

    def allowed(rule):
        name = rule.partition(':')[2]
        return any(suffix in allow for suffix in _suffixes(name)) or any(
            value.endswith('.' + name) for value in allow)

    names = sorted(rule for rule in rules if not allowed(rule))
    if not all(BLOCK_NAME.fullmatch(rule.partition(':')[2]) for rule in names):
        raise Refused('block-malformed')

    starts, ends = {}, {}
    for version, (low, high) in _intervals(
            network for network, local in _direct_networks(profile, addresses) if not local).items():
        starts[version], ends[version] = low, high
    pieces = []
    for line in _deny_lines(block, 'ranges'):
        try:
            network = ipaddress.ip_network(line, strict=False)
        except ValueError as error:
            raise Refused('block-malformed') from error
        low, high = int(network.network_address), int(network.broadcast_address)
        version = network.version
        first = bisect.bisect_left(ends[version], low)
        last = bisect.bisect_right(starts[version], high)
        address = ipaddress.IPv4Address if version == 4 else ipaddress.IPv6Address
        for index in range(first, last):
            pieces.extend(ipaddress.summarize_address_range(
                address(max(low, starts[version][index])), address(min(high, ends[version][index]))))
    ranges = [str(network) for version in (4, 6)
              for network in ipaddress.collapse_addresses(piece for piece in pieces if piece.version == version)]
    if len(names) + len(ranges) > MAX_BLOCK_RULES:
        raise Refused('block-too-large')
    return names, ranges


def served_profile(config, sites, addresses):
    profile = dict(config['profile'])
    block_sites, block_ips = block_rules(config, sites, addresses)
    for key, rules in (('BlockSites', block_sites), ('BlockIp', block_ips)):
        own = list(profile.get(key, []))
        profile[key] = own + [rule for rule in rules if rule not in own]
    return profile


def _counts(config, sites, addresses):
    profile = config['profile']
    return {
        **{f'geosite:{tag}': len(sites[tag]) for tag in _tags(profile['DirectSites'], 'geosite')},
        **{f'geoip:{tag}': len(addresses[tag]) for tag in _tags(profile['DirectIp'], 'geoip')},
    }


def check_drift(config, previous, counts):
    ratio = config['policy']['max_change_ratio']
    for tag, count in counts.items():
        known = previous.get('counts', {}).get(tag)
        if known and not known / ratio <= count <= known * ratio:
            raise Refused('feed-size-drift')


def _current(root):
    """Read the manifest behind the served link, whichever token it belongs to."""
    manifests = []
    try:
        for name in os.listdir(root):
            if name.startswith('.') or not os.path.islink(os.path.join(root, name)):
                continue
            with open(os.path.join(root, name, MANIFEST), encoding='utf-8') as handle:
                manifests.append(json.load(handle))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise Refused('state-unreadable') from error
    return max(manifests, key=lambda manifest: manifest.get('published', 0), default={})


def _write(directory, name, data):
    path = os.path.join(directory, name)
    with open(path, 'wb') as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def publish(config, profile, payloads, digests, counts, now):
    root, token = config['root'], config['token']
    generations = os.path.join(root, GENERATIONS)
    os.makedirs(generations, mode=0o750, exist_ok=True)
    for name in os.listdir(generations):
        if name.startswith('.stage-'):
            shutil.rmtree(os.path.join(generations, name), ignore_errors=True)
    stage = os.path.join(generations, f'.stage-{os.getpid()}')
    os.mkdir(stage)
    try:
        profile = dict(profile)
        for key, name in (('Geositeurl', 'geosite.dat'), ('Geoipurl', 'geoip.dat')):
            profile[key] = f"{config['base_url']}/{name}"
        profile['LastUpdated'] = str(now)
        for name in FILES:
            _write(stage, name, payloads[name])
            _write(stage, f'{name}.sha256', f'{digests[name]}  {name}\n'.encode())
        _write(stage, 'profile.json', json.dumps(profile, ensure_ascii=False, indent=2).encode())
        manifest = {'digests': digests, 'counts': counts, 'published': now}
        _write(stage, MANIFEST, json.dumps(manifest).encode())
        _sync_directory(stage)
        target = os.path.join(generations, f'{now}-{digests["geosite.dat"][:12]}')
        os.rename(stage, target)
        _sync_directory(generations)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    link = os.path.join(root, f'.{token}.next')
    if os.path.lexists(link):
        os.unlink(link)
    os.symlink(os.path.relpath(target, root), link)
    os.replace(link, os.path.join(root, token))
    for name in os.listdir(root):
        if name != token and os.path.islink(os.path.join(root, name)):
            os.unlink(os.path.join(root, name))
    _sync_directory(root)
    active = os.path.basename(target)
    finished = sorted(name for name in os.listdir(generations) if not name.startswith('.'))
    for name in finished[:-KEEP_GENERATIONS]:
        if name != active:
            shutil.rmtree(os.path.join(generations, name), ignore_errors=True)


def refresh(config, now=None):
    limit = config['policy']['max_bytes']
    payloads, digests = {}, {}
    for name, key in (('geosite.dat', 'geosite_url'), ('geoip.dat', 'geoip_url')):
        body = download(config[key], limit)
        digest = hashlib.sha256(body).hexdigest()
        published = download(f'{config[key]}.sha256', 4096).split()
        if not published or published[0].decode('ascii', 'replace').lower() != digest:
            raise Refused('feed-digest-mismatch')
        payloads[name], digests[name] = body, digest
    sites = parse_geosite(payloads['geosite.dat'])
    addresses = parse_geoip(payloads['geoip.dat'])
    admit(config, sites, addresses)
    counts = _counts(config, sites, addresses)
    profile = served_profile(config, sites, addresses)
    previous = _current(config['root'])
    identity = hashlib.sha256(
        json.dumps([profile, config['base_url']], sort_keys=True).encode()).hexdigest()
    digests['profile'] = identity
    if previous.get('digests') == digests:
        return 'unchanged'
    check_drift(config, previous, counts)
    stamp = max(int(time.time()) if now is None else now, previous.get('published', 0) + 1)
    publish(config, profile, payloads, digests, counts, stamp)
    return 'published'


def main():
    try:
        with open(CONFIG_PATH, encoding='utf-8') as handle:
            config = json.load(handle)
        print(f'routing-lists: {refresh(config)}')
        return 0
    except Refused as refusal:
        print(f'routing-lists: refused {refusal}', file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f'routing-lists: failed {type(error).__name__}', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
