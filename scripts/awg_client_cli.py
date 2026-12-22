#!/usr/bin/env python3
"""Enroll, revoke and export a device through the sole AWG instance authority."""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys

from awg_client import config, enroll, export, host_context, revoke
from awg_device_binding import NAME, BindingError
from client_payload import incy_links, materialize, options
from encrypted_client_document import CommittedPublication, operate
from opslib.vpn_profile import ProfileRefused


def committed_result(metadata):
    print(json.dumps({**metadata, 'publication': 'committed-durability-uncertain'}))
    print('awg-device-publication-committed-durability-uncertain', file=sys.stderr)
    return 3


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Put -- before a device name that begins with a dash.")
    parser.add_argument('action', choices=['enroll', 'revoke', 'bundle', 'config'])
    parser.add_argument('name')
    parser.add_argument('--host', required=True)
    parser.add_argument('--instance', default=os.environ.get('AWG_INSTANCE') or None)
    parser.add_argument('--cohort', default=os.environ.get('COHORT', ''))
    parser.add_argument('--endpoint')
    parser.add_argument('--output')
    parser.add_argument('--file')
    parser.add_argument('--all-profiles', action='store_true')
    parser.add_argument('--emit-uri', action='store_true')
    parser.add_argument('--xray-cohort', action='append', default=[])
    args = parser.parse_args()
    if NAME.fullmatch(args.name) is None:
        print('client name must contain 1-64 ASCII letters, digits, underscores or hyphens', file=sys.stderr)
        return 2
    committed_metadata = None
    try:
        context = host_context(args.cohort)
        if args.action in ('enroll', 'revoke'):
            if not args.file:
                raise BindingError('missing-encrypted-document')
            transform = lambda doc: (enroll(doc, context, args.name, args.host, args.instance, all_profiles=args.all_profiles,
                                             xray_cohorts=args.xray_cohort)
                                     if args.action == 'enroll' else revoke(doc, context, args.name, args.host, args.instance))
            if args.emit_uri:
                if args.action != 'enroll' or not args.all_profiles or not args.output or not args.endpoint or not args.cohort:
                    raise BindingError('private-uri-output-required')
                from private_client_artifact import new_output
                with new_output(args.output) as (write, validate):
                    def transaction(doc):
                        updated, metadata = transform(doc)
                        source = str(Path(args.file).absolute())
                        selected = options('ripdpi', hosts=[args.host], cohorts=[args.cohort], awg_host='', utls='')
                        payload, _ = materialize(args.name, selected, documents={source: updated}, source_paths=[source],
                                                 private_only=True, endpoints={args.host: str(ipaddress.IPv4Address(args.endpoint))})
                        uris = incy_links(payload)
                        write('\n'.join(uris) + '\n')
                        return updated, {**metadata, 'output': args.output}
                    result = operate(args.file, transaction, before_publish=lambda _mark_external: validate())
                    committed_metadata = result
            else:
                result = operate(args.file, transform)
            print(json.dumps(result))
        else:
            payload = sys.stdin.buffer.read(4 * 1024 * 1024 + 1)
            if len(payload) > 4 * 1024 * 1024:
                raise BindingError('private-document-too-large')
            block = export(json.loads(payload), context, args.name, args.host, args.instance, args.endpoint)
            rendered = config(block) if args.action == 'config' else json.dumps(block) + '\n'
            if args.output:
                from private_client_artifact import publish
                publish(args.output, rendered)
                print(json.dumps({'client': args.name, 'output': args.output}))
            else:
                print(rendered, end='')
        return 0
    except CommittedPublication as error:
        return committed_result(error.metadata)
    except OSError:
        if committed_metadata is not None:
            return committed_result(committed_metadata)
        print('awg-device-operation-refused', file=sys.stderr)
        return 2
    except ProfileRefused as error:
        print(error, file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, subprocess.TimeoutExpired):
        print('awg-device-operation-refused', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
