"""Issue or refresh an exact payload within the private encrypted transaction."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml
from address_admission import AdmissionRefused
from client_delivery_identity import authority, digest, validate_options
from client_payload import ROOT, command, materialize, options, paths
from encrypted_client_document import CommittedPublication, ExternalPublicationUncertain, operate
from opslib.authenticated_http import https_origin


def payload_ssh(target, port):
    """SSH for a call that carries device credentials.

    It ignores the operator's SSH configuration, accepts only a host key that is
    already in the pinned file and forwards nothing, so a replaced or hijacked
    node cannot receive the payload or the agent. An operator who reaches the
    host by another name (a tailnet address) sets SUBSCRIPTION_SSH_HOST, because
    a HostName rule in the SSH configuration no longer applies.
    """
    pins = os.environ.get('INSPECT_KNOWN_HOSTS') or str(Path.home() / '.ssh/known_hosts')
    options = ['BatchMode=yes', 'StrictHostKeyChecking=yes', 'UpdateHostKeys=no', 'UserKnownHostsFile="' + pins + '"',
               'GlobalKnownHostsFile=/dev/null', 'VerifyHostKeyDNS=no', 'ForwardAgent=no', 'ClearAllForwardings=yes',
               'ProxyCommand=none', 'ConnectTimeout=10']
    key = os.environ.get('ANSIBLE_SSH_PRIVATE_KEY_FILE')
    if key:
        options += ['IdentitiesOnly=yes', 'IdentityAgent=none']
    command = ['ssh', '-F', '/dev/null', '-p', port]
    for option in options:
        command += ['-o', option]
    return command + (['-i', key] if key else []) + [target]


def issue(args):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', args.client):
        raise ValueError('invalid-client')
    if 'VPN_SECRETS_FILE' in os.environ:
        raise ValueError('encrypted-issuance-input-required')
    environment = os.environ.get('ENV', 'prod')
    path = Path(os.environ.get('SOPS_FILE') or Path.home() / '.config/vpn-provision' / (environment + '.secrets.sops.yaml'))
    directory = os.environ.get('SUBSCRIPTION_DIR', '/var/lib/vpn-subscription')
    if not re.fullmatch(r'/[A-Za-z0-9_][A-Za-z0-9_./-]*', directory) or '..' in directory:
        raise ValueError('invalid-subscription-directory')
    token = args.refresh_token or secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    publication = {}

    def transform(doc):
        registry = doc.setdefault('client_registry', {})
        existing = registry.get(args.client, {})
        if not isinstance(existing, dict):
            raise ValueError('invalid-client-registry')
        if args.refresh_token:
            matches = [name for name, value in registry.items() if isinstance(value, dict) and value.get('token_hash_prefix') == token_hash[:8]]
            if not matches:
                raise ValueError('no client_registry entry; re-issue the token')
            if len(matches) != 1:
                raise ValueError('ambiguous client_registry entries; re-issue')
            if matches[0] != args.client:
                raise ValueError('token does not belong to requested client')
            if existing.get('token_sha256') != token_hash:
                raise ValueError('token digest mismatch or missing; re-issue')
            if not existing.get('formats') or not existing.get('hosts') or not isinstance(existing.get('awg_delivery_host'), str):
                raise ValueError('registry lacks AWG delivery selection or delivery options; re-issue')
            saved = existing.get('delivery_options')
            o = dict(saved) if saved is not None else options(existing['formats'][-1], hosts=existing['hosts'], cohorts=existing['cohorts'], awg_host=existing['awg_delivery_host'], expires=existing['token_expires'], utls='')
            o.update(hosts=existing['hosts'], cohorts=existing['cohorts'], awg_host=existing['awg_delivery_host'], expires=existing['token_expires'])
            if args.format is not None:
                o['format'] = args.format
        else:
            o = options(args.format or 'singbox')
        if args.expires is not None:
            o['expires'] = command([sys.executable, str(ROOT / 'scripts/normalize-subscription-expiry.py'), args.expires]).decode().strip() if args.expires else ''
        validate_options(o)
        auth = authority(doc, create=True)
        source_paths = existing.get('delivery_sources') if args.refresh_token else None
        source_paths = source_paths or [str(Path(p).absolute()) for p in paths(o['hosts'])]
        payload, bindings = materialize(args.client, o, private_only=True, source_paths=source_paths, documents={str(path.absolute()): doc}, extended=o['format'] == 'ripdpi')
        publication['payload'] = json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
        publication['expires'] = o['expires']
        publication['options'] = o
        hostname = command([str(ROOT / 'scripts/terraform-env.sh'), 'output', '-raw', 'server_hostname']).decode().strip()
        sub_host = (doc.get('subscription') or {}).get('server_name') or (doc.get('nginx_xhttp') or {}).get('server_name') or hostname
        if not isinstance(sub_host, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*', sub_host):
            raise ValueError('invalid-subscription-origin')
        port = command([sys.executable, str(ROOT / 'scripts/resolve-subscription-port.py'), '--host', hostname]).decode().strip()
        if not port.isascii() or not port.isdigit() or not 1 <= int(port) <= 65535:
            raise ValueError('invalid-subscription-port')
        origin = https_origin('https://' + sub_host + (':' + port if port != '443' else ''))
        if args.refresh_token and existing.get('subscription_origin') != origin:
            raise ValueError('subscription publisher changed or missing; re-issue the token')
        publication['url'] = origin + '/sub/' + token
        registry[args.client] = dict(awg_binding=None, awg_private_key='', awg_public_key_fingerprint='') | existing | dict(
            subscription_origin=origin,
            status='delivered', issued_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            formats=[o['format']], hosts=o['hosts'], cohorts=o['cohorts'], token_hash_prefix=token_hash[:8], token_sha256=token_hash, token_expires=o['expires'], awg_delivery_host=o['awg_host'],
            delivery_sources=source_paths, delivery_options=o, last_payload_identity=digest(args.client, o, payload, bindings, auth))
        registry[args.client].pop('migration_delivery', None)
        return doc, {}

    def publish(mark_external_started):
        server_ip = command([str(ROOT / 'scripts/terraform-env.sh'), 'output', '-raw', 'server_ipv4']).decode().strip()
        admin = command([str(ROOT / 'scripts/terraform-env.sh'), 'output', '-raw', 'admin_user']).decode().strip()
        ssh_port = command([str(ROOT / 'scripts/terraform-env.sh'), 'output', '-raw', 'ssh_port']).decode().strip()
        if (not re.fullmatch(r'[A-Za-z0-9_.:-]+', server_ip) or not re.fullmatch(r'[a-z_][a-z0-9_-]*', admin)
                or not ssh_port.isascii() or not ssh_port.isdigit() or not 1 <= int(ssh_port) <= 65535):
            raise ValueError('invalid-delivery-endpoint')
        ssh_host = os.environ.get('SUBSCRIPTION_SSH_HOST') or server_ip
        if not re.fullmatch(r'[A-Za-z0-9_.:-]+', ssh_host):
            raise ValueError('invalid-delivery-endpoint')
        ssh = payload_ssh(admin + '@' + ssh_host, ssh_port)
        publisher = "sudo -u vpn-bootstrap /usr/local/bin/vpn-bootstrap.py"
        try:
            ready = command([*ssh, publisher + " --publication-ready '" + directory + "'"]).decode().strip()
        except ValueError:
            raise ValueError('subscription publisher unavailable, mirror mode is active, or the pinned SSH connection was refused') from None
        if ready != 'subscription-publisher-v1':
            raise ValueError('subscription publisher unavailable, mirror mode is active, or the pinned SSH connection was refused')
        document = dict(schema_version=1, payload_b64=base64.b64encode(publication['payload']).decode('ascii'),
                        client=args.client, expires=publication['expires'])
        mark_external_started()
        receipt = command([*ssh, publisher + " --publish-sub " + token_hash + " '" + directory + "'"],
                          data=json.dumps(document, separators=(',', ':')).encode()).decode().strip()
        if receipt != 'subscription-published-v1':
            raise ValueError('subscription publisher acknowledgement unavailable')

    operate(path, transform, before_publish=publish)
    try:
        subprocess.run([str(ROOT / 'scripts/audit-log.sh'), 'append-best-effort', '--action', 'issue-sub-token', '--client', args.client,
                    '--note', 'format=' + publication['options']['format'] + ' refresh=' + str(bool(args.refresh_token)).lower()
                    + ' overridden=' + ','.join(name for name in ('format', 'expires') if getattr(args, name) is not None)], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        print('subscription-delivery: audit unavailable after committed delivery', file=sys.stderr)
    if args.print_token_only:
        print(token)
        return 0
    else:
        if args.refresh_token:
            keys = ('format', 'expires')
            reused = ','.join(name for name in keys if getattr(args, name) is None)
            changed = ','.join(name for name in keys if getattr(args, name) is not None)
            print(f"refresh options — reused: {reused or 'none'}; overridden: {changed or 'none'}")
            if os.environ.get('HOSTS') or os.environ.get('COHORTS'):
                print('ignored: emitter HOSTS/COHORTS from the environment — registry authoritative on refresh')
        print('Subscription URL (long-lived, refresh-able):\n  ' + publication['url'])
        print('Refresh keeps the same URL. Use the device lifecycle to revoke device access.')
        print('For URL-only revocation, add the token SHA-256 digest to subscription.revoked_tokens and re-deploy.')
    if args.qr:
        if shutil.which('qrencode') is None:
            print('qrencode not installed; skip --qr', file=sys.stderr)
            return 0
        import tempfile
        descriptor, temporary = tempfile.mkstemp(prefix='.' + args.client + '.qr.', dir=Path.cwd())
        os.close(descriptor)
        try:
            command(['qrencode', '-t', 'PNG', '-o', temporary], data=publication['url'].encode())
            os.replace(temporary, args.client + '.sub.qr.png')
        except (OSError, ValueError, subprocess.SubprocessError):
            print('subscription-delivery: delivery committed; QR unavailable', file=sys.stderr)
            return 3
        finally:
            Path(temporary).unlink(missing_ok=True)

    return 0


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'subscription-delivery: invalid arguments. See --help.\n')


def main():
    parser = PrivateParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('client')
    parser.add_argument('--format', choices=['singbox', 'ripdpi'])
    parser.add_argument('--expires')
    parser.add_argument('--refresh-token-stdin', action='store_true',
                        help='Read one existing bearer token from stdin and keep its URL')
    parser.add_argument('--print-token-only', action='store_true')
    parser.add_argument('--qr', action='store_true')
    args = parser.parse_args()
    try:
        args.refresh_token = None
        if args.refresh_token_stdin:
            token = sys.stdin.read(67).removesuffix('\n')
            if not re.fullmatch(r'[A-Za-z0-9_-]{16,64}', token):
                raise ValueError('invalid-refresh-token')
            args.refresh_token = token
        return issue(args)
    except CommittedPublication:
        print('subscription-delivery: committed-durability-uncertain; reconcile remote delivery and encrypted registry before retrying', file=sys.stderr)
        return 3
    except ExternalPublicationUncertain:
        print('subscription-delivery: remote-publication-uncertain; reconcile remote delivery and encrypted registry before retrying', file=sys.stderr)
        return 3
    except AdmissionRefused as error:
        print(error, file=sys.stderr)
        return 2
    except ValueError as error:
        allowed = {'subscription publisher changed or missing; re-issue the token',
                   'no client_registry entry; re-issue the token', 'ambiguous client_registry entries; re-issue', 'token does not belong to requested client',
                   'registry lacks AWG delivery selection or delivery options; re-issue', 'subscription mirror mode is active or delivery unavailable', 'subscription publisher unavailable, mirror mode is active, or the pinned SSH connection was refused'}
        print('subscription-delivery: ' + (str(error) if str(error) in allowed else 'private transaction refused'), file=sys.stderr)
        return 2
    except (OSError, KeyError, TypeError, AttributeError, RecursionError, StopIteration, subprocess.SubprocessError, yaml.YAMLError):
        print('subscription-delivery: private transaction unavailable', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
