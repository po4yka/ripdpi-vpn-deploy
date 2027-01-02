"""Canonical in-memory client materialization shared by delivery and inspection."""
from __future__ import annotations

import copy
import datetime as dt
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import stat
import time

import yaml

from awg_client import export as awg_export, host_context
from awg_device_binding import resolve_binding
from client_delivery_identity import authority, comparable, digest, validate_options
from encrypted_client_document import MAX_BYTES, private_file, identity
from transport_semantics import (
    hysteria_client_policy, hysteria_port_hopping, transport_errors, xhttp_bundle_tag, xhttp_endpoints, xhttp_tuning,
)
from fleet_inspection import bounded_command, InspectionError
from opslib.vpn_profile import ProfileRefused, refuse_retired, require_toggles
from payload_failover_policy import validate_policy
import address_admission
import bundle_health

ROOT = Path(__file__).resolve().parents[1]
DEADLINE = None


def command(argv, *, env=None, data=None):
    remaining = 30 if DEADLINE is None else min(30, DEADLINE - time.monotonic())
    if remaining <= 0:
        raise ValueError('payload-deadline-exceeded')
    try:
        return bounded_command(argv, input_bytes=data or b'', input_limit=MAX_BYTES, environment=env if env is not None else os.environ.copy(), timeout=remaining, limit=MAX_BYTES)
    except InspectionError:
        raise ValueError('payload-input-unavailable') from None



def read_document(path, *, plaintext=False):
    parent_info = Path(path).absolute().parent.stat()
    if parent_info.st_uid != os.getuid() or parent_info.st_mode & 0o022:
        raise ValueError('unsafe-private-document-directory')
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, 'rb') as handle:
        before = os.fstat(handle.fileno()) if plaintext else private_file(handle.fileno())
        if plaintext and (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid() or before.st_nlink != 1 or before.st_mode & 0o077):
            raise ValueError('unsafe-plaintext-input')
        if before.st_size > MAX_BYTES:
            raise ValueError('private-document-too-large')
        data = handle.read(MAX_BYTES + 1)
        if identity(before) != identity(os.fstat(handle.fileno())):
            raise ValueError('private-document-changed')
    if not plaintext:
        data = command(['sops', '--decrypt', '--input-type', 'json' if Path(path).suffix == '.json' else 'yaml',
                         '--output-type', 'json', '/dev/stdin'], data=data)
    doc = yaml.safe_load(data) if plaintext else json.loads(data)
    if not isinstance(doc, dict):
        raise ValueError('invalid-private-document')
    return doc


def paths(hosts):
    per_host = os.environ.get('SOPS_FILES', '').split(',') if os.environ.get('SOPS_FILES') else []
    if per_host and len(per_host) != len(hosts):
        raise ValueError('invalid-private-input-selection')
    if 'VPN_SECRETS_FILE' in os.environ:
        if per_host:
            raise ValueError('plaintext secrets cannot be combined with SOPS_FILES')
        return [os.environ['VPN_SECRETS_FILE']] * len(hosts)
    return per_host or [os.environ.get('SOPS_FILE') or str(Path.home() / '.config/vpn-provision' / (h.split(':')[1] + '.secrets.sops.yaml')) for h in hosts]


def options(format, *, hosts=None, cohorts=None, awg_host=None, expires='', utls=None):
    result = dict(format=format, hosts=hosts if hosts is not None else (os.environ.get('HOSTS') or os.environ.get('PROVIDER', 'upcloud') + ':' + os.environ.get('ENV', 'prod')).split(','),
                  cohorts=cohorts if cohorts is not None else list(filter(None, os.environ.get('COHORTS', '').split(','))),
                  awg_host=awg_host if awg_host is not None else os.environ.get('AWG_HOST', ''),
                  expires=expires, utls=utls if utls is not None else os.environ.get('UTLS_FINGERPRINT', ''))
    validate_options(result)
    return result


def required_text(value):
    if not isinstance(value, str) or not value:
        raise ValueError('missing-consumed-authority')
    return value


def context(cohort):
    merged = yaml.safe_load((ROOT / 'ansible/roles/snell/defaults/main.yml').read_text()) or {}
    def merge(base, extra):
        for k, v in extra.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                merge(base[k], v)
            else:
                base[k] = copy.deepcopy(v)
    for name in ('all', 'vpn', *(['vpn-' + cohort] if cohort else [])):
        path = ROOT / 'ansible/group_vars' / (name + '.yml')
        if path.exists():
            document = yaml.safe_load(path.read_text()) or {}
            if 'vpn' in document:
                merged.pop('vpn', None)
            merge(merged, document)
        elif cohort:
            refuse_retired(cohort)
            raise ValueError('missing-profile-cohort')
    require_toggles(merged.get('vpn') or {})
    merged.pop('public_site_canonical_url', None)
    return merged


def hysteria_resource_default(profile):
    key = 'hysteria_resource_profile_default'
    if key in profile:
        return profile[key]
    return yaml.safe_load((ROOT / 'ansible/roles/hysteria/defaults/main.yml').read_text())[key]


def hysteria_defaults(mapping):
    """Bind each liveness outbound to its own host's effective role default."""
    result = {}
    for host, cohort in mapping.items():
        profile = context(cohort)
        if profile['vpn']['enable_hysteria']:
            result['p2-hysteria2-' + host.replace(':', '-')] = hysteria_resource_default(profile)
    return result


def inventory_cohort(hostname):
    path = ROOT / 'ansible/inventory/generated.ini'
    section = ''
    cohorts = set()
    for line in path.read_text().splitlines() if path.exists() else []:
        line = line.strip()
        if line.startswith('[') and line.endswith(']'):
            section = line[1:-1]
        elif line and not line.startswith('#') and line.split()[0] == hostname and section.startswith('vpn-') and ':' not in section:
            if section != 'vpn-observability-control':
                cohorts.add(section[4:])
    if len(cohorts) > 1:
        raise ValueError('ambiguous-vpn-cohort')
    return next(iter(cohorts), '')


def materialize(client, o, **kwargs):
    global DEADLINE
    previous = DEADLINE
    DEADLINE = min(previous if previous is not None else float('inf'), time.monotonic() + 60)
    try:
        return _materialize(client, o, **kwargs)
    finally:
        DEADLINE = previous


def native_delivery(document, resolved, client, host, endpoint):
    """Private official-client artifacts; never a subscription payload."""
    from urllib.parse import quote
    from awg_client import config as awg_config
    from awg_device_binding import public_key
    result = {'amneziawg_configs': {}, 'naive_uris': {}}
    bindings = []
    vpn = resolved['vpn']
    if vpn['enable_amneziawg']:
        binding = resolve_binding(document, resolved, client, host)
        private = document['client_registry'][client]['awg_private_key']
        if public_key(private) != binding.peer['public_key']:
            raise ValueError('native-device-private-key-mismatch')
        block = awg_export(document, resolved, client, host, binding.identity['instance'], endpoint)
        result['amneziawg_configs'][host] = awg_config(block).replace('<CLIENT_PRIVATE_KEY>', private)
        bindings.append({**binding.identity, 'peer_public_key': binding.peer['public_key']})
    if vpn['enable_naive']:
        users = [row for row in document['naive_secrets']['clients'] if row['name'] == client]
        if len(users) != 1:
            raise ValueError('missing-native-naive-device')
        user = users[0]
        result['naive_uris'][host] = ('naive+https://' + quote(user['username'], safe='') + ':' + quote(user['password'], safe='')
            + '@' + document['naive_secrets']['server_name'] + ':' + str(resolved.get('naive_bind_port', 443)))
    return result, bindings


def _materialize(client, o, *, documents=None, source_paths=None, private_only=False, per_app_bypass=None,
                 per_app_via_tun=None, extended=False, xhttp_only=False, endpoints=None, include_health=True, admission=True):
    rules = _check_request(client, o, per_app_bypass, per_app_via_tun, extended=extended, xhttp_only=xhttp_only)
    health_file = os.environ.get('BUNDLE_HEALTH_FILE') if extended and include_health else None
    health = bundle_health.load_config(health_file) if health_file else None
    sources = source_paths if source_paths is not None else paths(o['hosts'])
    if not isinstance(sources, list) or len(sources) != len(o['hosts']) or any(not isinstance(p, str) or not p for p in sources):
        raise ValueError('invalid-private-input-selection')
    xhttp_transport_only = xhttp_only or o['format'] == 'xray'
    loaded = {} if documents is None else dict(documents)
    outbounds, snell_tags, awg, extras = [], [], [], {}
    native = {'amneziawg_configs': {}, 'naive_uris': {}}
    topology = {'split_hop_egress': False, 'hysteria_realm': None}
    awg_enabled = False
    bindings = []
    failover_policies = []
    field_reports = []
    owners = []
    awg_endpoints = {}
    for index, host in enumerate(o['hosts']):
        owners.append((len(outbounds), len(awg), host))
        document, ip, cohort, profile = _host_inputs(
            host, sources[index], loaded, o['cohorts'][index] if o['cohorts'] else None,
            private_only=private_only, endpoints=endpoints, admit=extended and admission)
        if extended:
            failover_policies.append(validate_policy(profile.get('client_payload_failover')))
            field_reports.append(bundle_health.field_report_block(document))
        if transport_errors(document, profile):
            raise ValueError('invalid-transport-input')
        vpn = profile['vpn']
        if o['format'] == 'native':
            if (not private_only or o['expires'] or per_app_bypass or per_app_via_tun
                    or any(vpn[key] for key in
                           ('enable_xray_reality', 'enable_nginx_xhttp', 'enable_hysteria', 'enable_snell'))):
                raise ValueError('native-delivery-requires-only-official-client-transports')
            resolved = dict(profile)
            resolved.update({key: value for key, value in host_context(cohort).items() if key in ('amneziawg', 'amneziawg_cohort')})
            private_payload, private_bindings = native_delivery(document, resolved, client, host, ip)
            for key in native:
                native[key].update(private_payload[key])
            bindings.extend(private_bindings)
            continue
        awg_enabled |= _enabled(vpn, xhttp_transport_only, 'enable_amneziawg')
        host_outbounds, host_snell_tags, host_extras = _proxy_outbounds(
            client, o, document, profile, vpn, ip, host.replace(':', '-'), extended=extended, xhttp_transport_only=xhttp_transport_only)
        outbounds += host_outbounds
        snell_tags += host_snell_tags
        extras.update(host_extras)
        if extended:
            realm = vpn.get('hysteria_realm')
            if realm and topology['hysteria_realm'] and realm != topology['hysteria_realm']:
                raise ValueError('conflicting vpn.hysteria_realm values across HOSTS')
            topology['hysteria_realm'] = topology['hysteria_realm'] or realm
            if _enabled(vpn, xhttp_transport_only, 'enable_amneziawg') and (not o['awg_host'] or o['awg_host'] == host):
                awg_context = host_context(cohort)
                awg.append(awg_export(document, awg_context, client, host, None, ip))
                binding = resolve_binding(document, awg_context, client, host)
                awg_endpoints[awg[-1]['tag']] = (binding.identity, ip)
                bindings.append({**binding.identity, 'peer_public_key': binding.peer['public_key']})
    owners.append((len(outbounds), len(awg), None))
    if o['format'] == 'native':
        if not any(native.values()):
            raise ValueError('no-native-device-delivery')
        return {'native': native}, bindings
    if not outbounds and not (o['format'] == 'ripdpi' and awg_enabled):
        raise ValueError('no enabled outbounds resolved from Ansible profile toggles')
    if o['format'] == 'xray':
        return _native_xray_config(outbounds), []
    payload, automatic = _singbox_payload(outbounds, snell_tags, rules)
    if extended:
        payload['ripdpi'] = _ripdpi_section(o, automatic, awg, extras, topology, failover_policies, field_reports,
                                            health, owners, outbounds, awg_endpoints)
    return payload, bindings


def _package_rules(bypass, via_tun):
    rules = []
    seen = set()
    for value, target in ((bypass, 'direct'), (via_tun, 'select')):
        if value is None:
            continue
        packages = value.split(',')
        for package in packages:
            if package in seen or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*', package):
                raise ValueError('invalid-per-app-routing')
            seen.add(package)
        rules.append(dict(package_name=packages, action='route', outbound=target))
    return rules


def _check_request(client, o, per_app_bypass, per_app_via_tun, *, extended, xhttp_only):
    """Refuse invalid options, an unsupported option combination or an invalid client name before any private input is read."""
    validate_options(o)
    if o['format'] == 'xray' and (per_app_bypass or per_app_via_tun or o['expires']):
        raise ValueError('unsupported-native-xhttp-options')
    if extended and o['format'] != 'ripdpi':
        raise ValueError('bundle requires RIPDPI format')
    if xhttp_only and (o['format'] != 'ripdpi' or extended):
        raise ValueError('--xhttp-only requires --profile-format ripdpi')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', client):
        raise ValueError('invalid-client')
    return _package_rules(per_app_bypass, per_app_via_tun)


def _host_inputs(host, source, loaded, cohort, *, private_only, endpoints, admit):
    """Return the private document, service address, cohort and merged profile of one host.

    `loaded` caches documents by absolute path. A `None` cohort comes from the
    inventory group of the host's Terraform server hostname."""
    source = str(Path(source).absolute())
    if source not in loaded:
        loaded[source] = read_document(source, plaintext=not private_only and 'VPN_SECRETS_FILE' in os.environ)
    provider, environment = host.split(':')
    env = dict(os.environ, PROVIDER=provider, ENV=environment)
    ip = (endpoints[host] if endpoints is not None else command([str(ROOT / 'scripts/terraform-env.sh'), 'output', '-raw', 'service_ipv4'], env=env).decode().strip())
    if admit:
        address_admission.require(ip)
    if cohort is None:
        cohort = inventory_cohort(command(
            [str(ROOT / 'scripts/terraform-env.sh'), 'output', '-raw', 'server_hostname'], env=env).decode().strip())
    return loaded[source], ip, cohort, context(cohort)


def _enabled(vpn, xhttp_transport_only, key):
    """Return the profile toggle `key`; with `xhttp_transport_only`, every transport other than XHTTP is off."""
    return vpn[key] and (not xhttp_transport_only or key == 'enable_nginx_xhttp')


def _proxy_outbounds(client, o, document, profile, vpn, ip, host_tag, *, extended, xhttp_transport_only):
    """Return one host's proxy outbounds (REALITY, XHTTP, Hysteria2, Snell order), its Snell tags and Hysteria2 extras."""
    fingerprint = o['utls'] or profile.get('xray_utls_fingerprint', 'chrome')
    xray = document.get('xray', {})
    reality = _enabled(vpn, xhttp_transport_only, 'enable_xray_reality')
    xhttp = o['format'] in ('ripdpi', 'xray') and _enabled(vpn, xhttp_transport_only, 'enable_nginx_xhttp')
    credential = _xray_credential(xray, client, required=reality or xhttp)
    outbounds, snell_tags, extras = [], [], {}
    if reality:
        outbounds += _reality_outbounds(client, xray, profile, vpn, credential, ip, host_tag, fingerprint)
    if xhttp:
        outbounds += _xhttp_outbounds(document, profile, xray, credential, ip, host_tag, fingerprint,
                                      native=xhttp_transport_only, extended=extended)
    if _enabled(vpn, xhttp_transport_only, 'enable_hysteria'):
        hysteria, extra = _hysteria_outbound(client, document, profile, ip, host_tag, o['format'])
        outbounds.append(hysteria)
        extras[hysteria['tag']] = extra
    if _enabled(vpn, xhttp_transport_only, 'enable_snell'):
        snell = _snell_outbounds(client, document, profile, ip, host_tag)
        outbounds += snell
        snell_tags += [entry['tag'] for entry in snell]
    return outbounds, snell_tags, extras


def _xray_credential(xray, client, *, required):
    """Return the device's Xray credential; refuse unless exactly one exists when a transport requires it."""
    selected = [row for row in xray.get('clients', []) if row.get('name') == client]
    if required and len(selected) != 1:
        raise ValueError('missing-selected-xray-client')
    return selected[0] if selected else {}


def _reality_outbounds(client, xray, profile, vpn, credential, ip, host_tag, fingerprint):
    """Return the P0 VLESS + REALITY outbounds: one per client cohort, else the main and fallback ports."""
    server_names = xray.get('server_names')
    reality_key = xray.get('reality_public_key')
    if (not isinstance(server_names, list) or not server_names
            or not isinstance(server_names[0], str) or not server_names[0]
            or not isinstance(reality_key, str) or not reality_key or not xray.get('reality_private_key')):
        raise ValueError('missing-selected-reality-authority')
    flow = vpn.get('xray_flow_mode') or profile.get('p0_reality_flow_mode', 'vision')
    shapes = profile.get('p0_reality_shapes', {})
    finalmask = vpn.get('xray_finalmask', shapes[flow]['finalmask'])
    cohorts = xray.get('cohorts', [])
    members = [row for row in cohorts if client in row['clients']]
    if cohorts and not members:
        raise ValueError('missing-client-cohort')
    if not cohorts:
        members = [dict(name='', port=profile.get('xray_port', 443), flow_mode=flow, finalmask=finalmask)]
        fallback = profile.get('xray_fallback_port', 0)
        if fallback and fallback != profile.get('xray_port', 443):
            members.append(dict(name='fallback', port=fallback, flow_mode=flow, finalmask=finalmask))
    outbounds = []
    for member in members:
        shape = shapes[member.get('flow_mode', flow)]
        if member.get('finalmask', finalmask):
            raise ValueError('P0 REALITY finalmask requires an Xray client')
        if shape['client_mux']:
            raise ValueError('P0 REALITY Mux.Cool requires an Xray client; sing-mux is incompatible')
        reality = dict(type='vless', tag='p0-reality-' + host_tag + ('-' + member['name'] if member['name'] else ''), server=ip,
                       server_port=member['port'], uuid=credential['uuid'],
                       tls=dict(enabled=True, server_name=server_names[0], utls=dict(enabled=True, fingerprint=fingerprint),
                                reality=dict(enabled=True, public_key=reality_key, short_id=credential['short_id'])))
        if shape['client_flow']:
            reality['flow'] = shape['client_flow']
        outbounds.append(reality)
    return outbounds


def _xhttp_outbounds(document, profile, xray, credential, ip, host_tag, fingerprint, *, native, extended):
    """Return the P1 VLESS + XHTTP outbounds, one per nginx endpoint.

    `native` (native Xray or --xhttp-only output) pins the Xray version and admits every XHTTP mode."""
    mode = xray.get('xhttp_mode', 'auto')
    tuning = xhttp_tuning(xray)
    if native and xray.get('version') != 'v26.10.31':
        raise ValueError('unsupported-native-xhttp-version')
    if not native and mode not in ('auto', 'stream-up'):
        raise ValueError('unsupported-recipient-xhttp-mode')
    outbounds = []
    for endpoint in xhttp_endpoints(document, profile):
        server_name = endpoint['host']
        suffix = ':alternate' if endpoint['name'] == 'alternate' else ''
        endpoint_tag = 'p1-xhttp-' + host_tag + suffix
        outbounds.append(dict(type='vless', tag=xhttp_bundle_tag(endpoint_tag) if extended else endpoint_tag, server=ip,
                              server_port=endpoint['port'], uuid=credential['uuid'],
                              tls=dict(enabled=True, server_name=server_name, utls=dict(enabled=True, fingerprint=fingerprint)),
                              transport=dict(type='xhttp', host=server_name, path=xray['xhttp_path'], mode=mode,
                                             **({'xmux': tuning} if tuning else {}))))
    return outbounds


def _hysteria_outbound(client, document, profile, ip, host_tag, output_format):
    """Return the P2 Hysteria2 outbound and its RIPDPI extras (obfs, upstream tag, port hopping)."""
    hysteria = document['hysteria']
    ech = hysteria.get('ech')
    policy = hysteria_client_policy(hysteria, hysteria_resource_default(profile))
    if ech and output_format != 'singbox':
        raise ValueError('ECH requires the verified official sing-box engine; RIPDPI export is unsupported')
    if 'bbr_profile' in policy and output_format != 'singbox':
        raise ValueError('BBR resource profiles require the verified official sing-box engine; RIPDPI export is unsupported')
    matches = [row for row in hysteria.get('clients', []) if row['name'] == client]
    if len(matches) != 1:
        raise ValueError('missing-selected-hysteria-client')
    outbound = dict(type='hysteria2', tag='p2-hysteria2-' + host_tag, server=ip, server_port=profile.get('hysteria_port', 443),
                    password=client + ':' + required_text(matches[0].get('password')), tls=dict(enabled=True, server_name=required_text(hysteria.get('server_name') or (ech or {}).get('inner_name') or (document.get('nginx_xhttp') or {}).get('server_name'))))
    outbound.update(policy)
    if ech:
        outbound['tls']['ech'] = dict(enabled=True, config=[
            '-----BEGIN ECH CONFIGS-----', ech['config_list'], '-----END ECH CONFIGS-----'])
    extra = dict(insecure=False)
    if hysteria.get('salamander_enabled'):
        outbound['obfs'] = dict(type='salamander', password=required_text(hysteria.get('salamander_password')))
        extra['obfs'] = outbound['obfs']
        if hysteria.get('version') and not hysteria['version'].startswith('REPLACE_WITH_'):
            extra['salamander_upstream_tag'] = hysteria['version']
    if profile.get('hysteria_port_range'):
        ports = profile['hysteria_port_range']
        interval = profile.get('hysteria_hop_interval', '30s')
        hopping = (hysteria_port_hopping(ports, interval) if output_format == 'ripdpi'
                   else dict(ports=ports.replace('-', ':'), interval=interval))
        outbound.update(server_ports=[hopping['ports']], hop_interval=hopping['interval'])
        extra['port_hopping'] = hopping
    return outbound, extra


def _snell_outbounds(client, document, profile, ip, host_tag):
    """Return the P3 Snell outbounds: a fresh and a reuse entry for each profile variant."""
    outbounds = []
    for variant in profile['snell']['variants']:
        secret = next((row for row in document['snell_secrets']['variants'] if row['id'] == variant['id']), None)
        if secret is None:
            raise ValueError('missing-snell-variant')
        user = next(row for row in secret['users'] if row['name'] == client)
        for reuse in (False, True):
            entry = dict(type='snell', tag='p3-snell-' + variant['id'] + ('-reuse-' if reuse else '-fresh-') + host_tag,
                         server=ip, server_port=variant['listen_port'], version=variant['client_version'],
                         psk=required_text(secret.get('psk')), userkey=required_text(user.get('userkey')), reuse=reuse, network='tcp')
            entry.update(dict(obfs_mode='none') if variant['client_version'] == 4 else dict(mode=variant.get('mode', 'default')))
            outbounds.append(entry)
    return outbounds


def _local_proxy_account(uuid):
    """Return the loopback listener account; the one-way derivation keeps repeated exports equal and hides the UUID."""
    return dict(user='local') | {'pass': hmac.new(uuid.encode(), b'ripdpi-local-proxy', 'sha256').hexdigest()[:32]}


def _native_xray_config(outbounds):
    """Return the native Xray configuration for XHTTP-only outbounds."""
    if len(outbounds) > 16 or len({outbound['tag'] for outbound in outbounds}) != len(outbounds):
        raise ValueError('invalid-native-xhttp-endpoint-set')
    native_out, inbounds, rules = [], [], []
    for index, outbound in enumerate(outbounds):
        transport, tls = outbound['transport'], outbound['tls']
        tag = outbound['tag']
        native_out.append(dict(protocol='vless', tag=tag, settings=dict(
            address=outbound['server'], port=outbound['server_port'],
            id=outbound['uuid'], encryption='none'), streamSettings=dict(
                network='xhttp', security='tls', tlsSettings=dict(serverName=tls['server_name'],
                allowInsecure=False, fingerprint=tls['utls']['fingerprint']),
                xhttpSettings={key: value for key, value in transport.items() if key != 'type'})))
        inbounds.append(dict(tag=tag, listen='127.0.0.1', port=1080 + index,
                             protocol='socks', settings=dict(
                                 auth='password', accounts=[_local_proxy_account(outbound['uuid'])], udp=False)))
        rules.append(dict(type='field', inboundTag=[tag], outboundTag=tag))
    return dict(log=dict(loglevel='warning'), inbounds=inbounds,
                outbounds=[dict(protocol='blackhole', tag='block'), *native_out],
                routing=dict(rules=rules))


def _singbox_payload(outbounds, snell_tags, rules):
    """Return the sing-box payload around the proxy outbounds and the url-test candidate tags."""
    automatic = [outbound['tag'] for outbound in outbounds if outbound['tag'] not in snell_tags]
    selectors = []
    if snell_tags:
        selectors.append(dict(type='selector', tag='snell-evaluation', outbounds=snell_tags, default=snell_tags[0], interrupt_exist_connections=False))
    selectors.append(dict(type='selector', tag='select', outbounds=automatic + (['auto'] if automatic else ['direct']) + (['snell-evaluation'] if snell_tags else []), default='auto' if automatic else 'direct', interrupt_exist_connections=False))
    if automatic:
        selectors.append(dict(type='urltest', tag='auto', outbounds=automatic, url='https://www.gstatic.com/generate_204',
                              interval='30m', tolerance=50))
    selectors += [dict(type='direct', tag='direct'), dict(type='block', tag='block')]
    payload = dict(log=dict(level='warn', timestamp=True), dns=dict(servers=[dict(type='https', tag='remote', server='1.1.1.1', detour='select')]),
                   inbounds=[dict(type='tun', tag='tun-in', interface_name='tun0', address=['172.19.0.1/30', 'fdfe:dcba:9876::1/126'], auto_route=True, strict_route=True, stack='system')],
                   outbounds=outbounds + selectors, route=dict(rules=rules + [dict(action='sniff'), dict(protocol='dns', action='hijack-dns')], final='select', auto_detect_interface=True))
    return payload, automatic


def _ripdpi_section(o, automatic, awg, extras, topology, failover_policies, field_reports, health, owners, outbounds, awg_endpoints):
    """Return the RIPDPI bundle extension; refuse disagreeing hosts and an ambiguous or missing AWG binding.

    `owners` holds each host's start offsets into `outbounds` and `awg`, then a final end marker."""
    policy = failover_policies[0]
    if any(value != policy for value in failover_policies):
        raise ValueError('conflicting-payload-failover-policy')
    if policy is not None and not automatic:
        raise ValueError('payload-failover-requires-proxy-candidates')
    if len(awg) > 1:
        raise ValueError('ambiguous-device-binding')
    if o['awg_host'] and not awg:
        raise ValueError('missing-device-binding')
    section = dict(schema_version=3, amneziawg=awg, hysteria_extras=extras, topology=topology)
    if any(value != field_reports[0] for value in field_reports):
        raise ValueError('conflicting-field-report-config')
    if field_reports[0] is not None:
        section['field_report'] = field_reports[0]
    if health is not None:
        served = {}
        for (out_start, awg_start, host), (out_end, awg_end, _) in zip(owners, owners[1:]):
            served.update({v['tag']: (host, bundle_health.profile_for(v['tag'], False)) for v in outbounds[out_start:out_end]})
            served.update({v['tag']: (host, bundle_health.profile_for(v['tag'], True)) for v in awg[awg_start:awg_end]})
        section['endpoints'] = bundle_health.endpoint_health(
            served, health, dt.datetime.now(dt.timezone.utc), awg_endpoints=awg_endpoints)
    if policy is not None:
        section['payload_failover'] = policy
    if o['expires']:
        section['expires'] = o['expires']
    return section


def _link(scheme, user, v, query):
    from urllib.parse import quote, urlencode
    host = '[' + v['server'] + ']' if ':' in v['server'] else v['server']
    return f"{scheme}://{user}@{host}:{v['server_port']}?{urlencode(query, quote_via=quote)}#{quote(v['tag'])}"


def _reality_uri(v):
    query = dict(encryption='none', security='reality', type='tcp', sni=v['tls']['server_name'],
                 fp=v['tls']['utls']['fingerprint'], pbk=v['tls']['reality']['public_key'],
                 sid=v['tls']['reality']['short_id'], **({'flow': v['flow']} if v.get('flow') else {}))
    return _link('vless', v['uuid'], v, query)


def share_uri(payload):
    """Return the one VLESS+REALITY share URI of a sing-box client payload."""
    reality = [v for v in payload['outbounds'] if v['type'] == 'vless' and v['tls'].get('reality', {}).get('enabled')]
    if len(reality) != 1:
        raise ValueError('share URI requires exactly one REALITY endpoint; select it with HOSTS and COHORTS')
    return _reality_uri(reality[0])


_INCY_FIELDS = {
    'reality': {'': {'type', 'tag', 'server', 'server_port', 'uuid', 'tls', 'flow'},
                'tls': {'enabled', 'server_name', 'utls', 'reality'}, 'utls': {'enabled', 'fingerprint'},
                'reality': {'enabled', 'public_key', 'short_id'}},
    'xhttp': {'': {'type', 'tag', 'server', 'server_port', 'uuid', 'tls', 'transport'},
              'tls': {'enabled', 'server_name', 'utls'}, 'utls': {'enabled', 'fingerprint'},
              'transport': {'type', 'host', 'path', 'mode'}},
    'hysteria2': {'': {'type', 'tag', 'server', 'server_port', 'password', 'tls', 'up_mbps', 'down_mbps',
                       'obfs', 'server_ports', 'hop_interval'},
                  'tls': {'enabled', 'server_name'}, 'obfs': {'type', 'password'}},
}
_INCY_IGNORED = {'selector', 'urltest', 'direct', 'block', 'dns'}


def _incy_fields(kind, v):
    allowed = _INCY_FIELDS[kind]
    nested = {'': v, 'tls': v.get('tls', {}), 'utls': v.get('tls', {}).get('utls', {}),
              'reality': v.get('tls', {}).get('reality', {}), 'transport': v.get('transport', {}),
              'obfs': v.get('obfs', {})}
    if any(set(nested[name]) - fields for name, fields in allowed.items()):
        raise ValueError('unsupported-incy-field')
    if any(nested[name] and nested[name].get('enabled') is not True for name in ('tls', 'utls', 'reality')):
        raise ValueError('unsupported-incy-field')


def incy_links(payload):
    """Return INCY share links for every P0, P1 and Hysteria2 outbound of a RIPDPI payload."""
    from urllib.parse import quote
    links = []
    for v in payload['outbounds']:
        if v['type'] in _INCY_IGNORED:
            continue
        if v['type'] == 'vless' and v['tls'].get('reality', {}).get('enabled'):
            _incy_fields('reality', v)
            links.append(_reality_uri(v))
        elif v['type'] == 'vless' and v.get('transport', {}).get('type') == 'xhttp':
            _incy_fields('xhttp', v)
            t = v['transport']
            if t['mode'] != 'auto':
                raise ValueError('unsupported-incy-xhttp-mode')
            links.append(_link('vless', v['uuid'], v, dict(
                encryption='none', security='tls', type='xhttp', sni=v['tls']['server_name'],
                fp=v['tls']['utls']['fingerprint'], host=t['host'], path=t['path'], mode='auto')))
        elif v['type'] == 'hysteria2':
            _incy_fields('hysteria2', v)
            device, separator, secret = v['password'].partition(':')
            if not (device and separator and secret):
                raise ValueError('unsupported-incy-field')
            query = dict(sni=v['tls']['server_name'], insecure='0')
            query.update({k: str(v[f]) for k, f in (('up', 'up_mbps'), ('down', 'down_mbps')) if f in v})
            if 'obfs' in v:
                if v['obfs']['type'] != 'salamander':
                    raise ValueError('unsupported-incy-field')
                query.update({'obfs': 'salamander', 'obfs-password': v['obfs']['password']})
            if 'server_ports' in v:
                (ports,), interval = v['server_ports'], v['hop_interval']
                query.update(mport=ports.replace(':', '-'),
                             mportHopInt=str(int(interval[:-1]) * {'s': 1, 'm': 60, 'h': 3600}[interval[-1]]))
            links.append(_link('hysteria2', quote(device, safe='') + ':' + quote(secret, safe=''), v, query))
        else:
            raise ValueError('unsupported-incy-outbound')
    if not links:
        raise ValueError('unsupported-incy-outbound')
    return links


def write_incy_links(destination, links):
    """Publish links to a new owner-only file and return a value-free summary."""
    from private_client_artifact import publish
    try:
        publish(destination, ''.join(link + '\n' for link in links))
    except FileExistsError:
        raise ValueError('incy-output-exists') from None
    except (FileNotFoundError, NotADirectoryError):
        raise ValueError('unsafe-recipient-output') from None
    counts = {scheme: sum(link.startswith(scheme + '://') for link in links) for scheme in ('vless', 'hysteria2')}
    return (f"wrote {len(links)} INCY links ({counts['vless']} vless, {counts['hysteria2']} hysteria2)"
            f" to {destination}")


def granted_singbox(client, grant):
    """Render only the selected subscription's saved options and authenticated payload."""
    doc = read_document(os.environ['VPN_SECRETS_FILE'], plaintext=True)
    registry = doc['client_registry']
    entry = registry[client]
    revoked = doc.get('subscription', {}).get('revoked_tokens', [])
    if (not re.fullmatch(r'[0-9a-f]{64}', grant) or entry.get('token_hash_prefix') != grant[:8]
            or [name for name, row in registry.items() if row.get('token_sha256') == grant] != [client]
            or entry.get('status') not in {'delivered', 'active'} or not isinstance(revoked, list)
            or any(not isinstance(value, str) or value.strip().lower() == grant for value in revoked)):
        raise ValueError('subscription-grant-changed')
    expiry = entry['token_expires']
    if expiry != '':
        deadline = dt.datetime.fromisoformat(expiry)
        if len(expiry) == 10:
            deadline = deadline.replace(tzinfo=dt.UTC)
        if deadline.tzinfo is None or deadline <= dt.datetime.now(dt.UTC):
            raise ValueError('subscription-grant-expired')
    selected = entry['delivery_options']
    validate_options(selected)
    auth = authority(doc)
    record = entry['last_payload_identity']
    if (selected['format'] != 'singbox' or not comparable(record, auth)
            or selected['expires'] != entry['token_expires'] or selected['hosts'] != entry['hosts']
            or selected['cohorts'] != entry['cohorts'] or selected['awg_host'] != entry['awg_delivery_host']):
        raise ValueError('delivery-identity-unavailable')
    payload, bindings = materialize(client, selected, private_only=True, source_paths=entry['delivery_sources'])
    actual = digest(client, selected, payload, bindings, auth)
    if not hmac.compare_digest(actual['digest'], record['digest']):
        raise ValueError('subscription-payload-changed')
    return payload


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('client')
    parser.add_argument('--profile-format', choices=['sing-box', 'ripdpi', 'xray'], default='sing-box')
    parser.add_argument('--bundle', action='store_true')
    parser.add_argument('--xhttp-only', action='store_true')
    parser.add_argument('--server-ipv4', type=ipaddress.IPv4Address,
                        help='use the verified address of one explicitly selected host and cohort')
    parser.add_argument('--per-app-bypass')
    parser.add_argument('--per-app-via-tun')
    parser.add_argument('--share-uri', action='store_true', help='print the one VLESS+REALITY share URI instead of JSON')
    parser.add_argument('--incy-links', metavar='OUTPUT', help='write INCY share links to a new owner-only file')
    args = parser.parse_args()
    try:
        if 'VPN_SUBSCRIPTION_GRANT' in os.environ:
            if (args.profile_format != 'sing-box' or args.bundle or args.share_uri or args.incy_links is not None
                    or args.xhttp_only or args.server_ipv4 or args.per_app_bypass is not None or args.per_app_via_tun is not None):
                raise ValueError('unexpected-grant-options')
            print(json.dumps(granted_singbox(args.client, os.environ['VPN_SUBSCRIPTION_GRANT']), indent=2))
            return 0
        if args.bundle and args.profile_format == 'xray':
            raise ValueError('bundle requires RIPDPI format')
        if args.share_uri and (args.bundle or args.profile_format != 'sing-box'):
            raise ValueError('share URI requires sing-box format')
        incy = args.incy_links is not None
        if incy and (not args.incy_links or args.share_uri or args.bundle or args.xhttp_only
                     or args.profile_format != 'sing-box' or args.per_app_bypass or args.per_app_via_tun
                     or os.environ.get('BUNDLE_EXPIRES')):
            raise ValueError('INCY links take no other output option')
        selected_format = 'ripdpi' if args.bundle or incy else {'sing-box': 'singbox', 'ripdpi': 'ripdpi', 'xray': 'xray'}[args.profile_format]
        o = options(selected_format, expires=os.environ.get('BUNDLE_EXPIRES', ''))
        endpoints = None
        if args.server_ipv4 is not None:
            if len(o['hosts']) != 1 or len(o['cohorts']) != 1:
                raise ValueError('one explicit host and cohort required for a verified address')
            endpoints = {o['hosts'][0]: str(args.server_ipv4)}
        payload, _ = materialize(args.client, o, endpoints=endpoints, per_app_bypass=args.per_app_bypass, per_app_via_tun=args.per_app_via_tun, extended=args.bundle, xhttp_only=args.xhttp_only)
        if incy:
            print(write_incy_links(args.incy_links, incy_links(payload)))
        else:
            print(share_uri(payload) if args.share_uri else json.dumps(payload, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, StopIteration, subprocess.SubprocessError, yaml.YAMLError) as error:
        safe = {'invalid-per-app-routing', 'ambiguous-vpn-cohort', '--xhttp-only requires --profile-format ripdpi', 'ECH requires the verified official sing-box engine; RIPDPI export is unsupported', 'BBR resource profiles require the verified official sing-box engine; RIPDPI export is unsupported', 'invalid-hysteria-hopping', 'P0 REALITY finalmask requires an Xray client', 'P0 REALITY Mux.Cool requires an Xray client; sing-mux is incompatible', 'conflicting vpn.hysteria_realm values across HOSTS', 'ambiguous-device-binding', 'missing-device-binding', 'plaintext secrets cannot be combined with SOPS_FILES', 'missing-snell-variant', 'share URI requires sing-box format', 'share URI requires exactly one REALITY endpoint; select it with HOSTS and COHORTS', 'INCY links take no other output option', 'unsupported-incy-field', 'unsupported-incy-xhttp-mode', 'unsupported-incy-outbound', 'unsafe-recipient-output', 'incy-output-exists', 'recipient-output-changed', 'invalid-health-config', 'health-ttl-exceeds-maximum', 'invalid-field-report-config', 'conflicting-field-report-config', 'payload-input-unavailable', 'payload-deadline-exceeded'}
        detail = str(error) if isinstance(error, (address_admission.AdmissionRefused, ProfileRefused)) or isinstance(error, ValueError) and str(error) in safe else ('plaintext secrets unavailable' if 'VPN_SECRETS_FILE' in os.environ else 'materialization refused')
        print('client-payload: ' + detail, file=__import__('sys').stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
