"""Refuse a secrets document that admits a device identity this node recorded as revoked."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

LEDGER = Path('/var/lib/ripdpi/device-identities.json')
LIMIT = 4 * 1024 * 1024
DIGEST = re.compile('[0-9a-f]{64}')
EMPTY = {'admitted': {}, 'issued': {}, 'retired': {}, 'revoked': set()}


class Refusal(RuntimeError):
    """Categorical refusal; device names and digests never form diagnostics."""


def digests(value):
    if not isinstance(value, list) or any(not isinstance(item, str) or not DIGEST.fullmatch(item) for item in value):
        raise Refusal('identity-input-invalid')
    return set(value)


def named(value):
    if not isinstance(value, dict):
        raise Refusal('identity-input-invalid')
    digests(list(value))
    return {name: digests(items) for name, items in value.items()}


def moments(value, *, required):
    if not isinstance(value, dict) or any(type(item) is not int and (required or item is not None) for item in value.values()):
        raise Refusal('identity-input-invalid')
    digests(list(value))
    return value


def owned_text(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'r') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > LIMIT:
            raise Refusal('identity-record-unsafe')
        return stream.read(LIMIT + 1)


def read_ledger(path):
    text = owned_text(path)
    if text is None:
        return EMPTY
    if path.lstat().st_uid != os.geteuid():
        raise Refusal('identity-record-unsafe')
    value = json.loads(text)
    if not isinstance(value, dict) or set(value) != {'schema', *EMPTY} or value['schema'] != 1:
        raise Refusal('identity-record-invalid')
    return {'admitted': named(value['admitted']), 'issued': moments(value['issued'], required=True),
            'retired': moments(value['retired'], required=True), 'revoked': digests(value['revoked'])}


def denied_tokens(path):
    """A malformed line names no token, and the next deploy must be able to repair the file."""
    lines = (line.strip().lower() for line in (owned_text(path) or '').splitlines())
    return {line for line in lines if DIGEST.fullmatch(line)}


def reconcile(ledger, admitted, issued, retired):
    """Return the next ledger, or refuse a document that is older than a revocation or a return on this node."""
    current = set().union(*admitted.values())
    returning = ({*admitted, *issued} & set(ledger['retired'])) - set(retired)
    if current & ledger['revoked'] or any(
            issued.get(name) is None or issued[name] <= ledger['retired'][name] for name in returning):
        raise Refusal('revoked-identity-readmitted')
    if any(moment < ledger['issued'].get(name, 0) for name, moment in retired.items()):
        raise Refusal('returned-device-retired-again')
    revoked = ledger['revoked'].union(*(ledger['admitted'].get(name, set()) for name in retired)) - current
    known = {name: (ledger['admitted'].get(name, set()) | admitted.get(name, set())) - revoked
             for name in {*ledger['admitted'], *admitted}}
    return {'admitted': {name: items for name, items in known.items() if items},
            'issued': {**ledger['issued'], **{name: moment for name, moment in issued.items() if moment is not None}},
            'retired': {**ledger['retired'], **{name: max(moment, ledger['retired'].get(name, 0))
                                                for name, moment in retired.items()}}, 'revoked': revoked}


def write_ledger(path, ledger):
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump({'schema': 1, 'admitted': {name: sorted(items) for name, items in ledger['admitted'].items()},
                       'issued': ledger['issued'], 'retired': ledger['retired'],
                       'revoked': sorted(ledger['revoked'])}, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def main():
    path = Path(sys.argv[1]) if len(sys.argv) == 2 else LEDGER
    request = json.load(sys.stdin)
    if not isinstance(request, dict) or set(request) != {
            'admitted', 'issued', 'retired', 'denied_tokens', 'denied_file', 'check'}:
        raise Refusal('identity-input-invalid')
    if not denied_tokens(request['denied_file']) <= digests(request['denied_tokens']):
        raise Refusal('revoked-token-readmitted')
    before = read_ledger(path)
    after = reconcile(before, named(request['admitted']), moments(request['issued'], required=False),
                      moments(request['retired'], required=True))
    if after != before and request['check'] is not True:
        write_ledger(path, after)
    print(json.dumps({'changed': after != before}))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        category = str(error) if isinstance(error, Refusal) else 'identity-ledger-failed'
        print('device-identity-refused:' + category, file=sys.stderr)
        raise SystemExit(1)
