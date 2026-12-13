"""Compact completion evidence held in the encrypted journal authority."""
from __future__ import annotations

from device_migration import envelope, un64
from device_migration_io import encoded, sha


RETIRES = ('revoke', 'rotate', 'replace')
OUTPUT = ('issue', 'rotate', 'replace')


def retiring(action, grant):
    return action in RETIRES and grant['before'] is not None


def counters(journal):
    artifact = journal['artifact'] is not None and journal['phase'] == 'complete'
    if 'recipient_file' in journal and not artifact:
        artifact = None
    return {'nodes_written': len(journal['written']), 'nodes_adopted': len(journal['adopted']),
            'native_credential_profiles': sum(len(rows) for key in ('profiles', 'retired_profiles')
                                              for rows in journal.get(key, {}).values()),
            'grants_confirmed': len(journal['published']), 'grants_expired': len(journal.get('expired', [])),
            'recipient_artifact': artifact}


def complete(journal):
    result = {key: journal[key] for key in ('manifest_sha256', 'phase', 'action', 'device', 'source',
                                            'resume_source', 'revocation') if key in journal}
    expired = set(journal.get('expired', []))
    grants = {host + '/' + token: [sha(un64(grant['after'])), retiring(journal['action'], grant)]
              for host, rows in journal['grants'].items() for token, grant in rows.items()
              if host + '/' + token not in expired}
    result.update(schema_version=2, history=journal['history'], counts=counters(journal), runtime_hosts=journal['adopted'],
                  authority_sha256=sha(encoded(journal['after'])), grants_sha256=sha(encoded(grants)))
    result['checksum'] = sha(encoded(result))
    return result


def verify_grants(receipt, snapshots):
    grants = {}
    for host, snapshot in snapshots.items():
        if snapshot['bootstrap']:
            raise ValueError('new-bootstrap-grant-during-device-operation')
        for token, row in snapshot['rows'].items():
            raw = un64(row['document_b64'])
            if envelope(raw)[0]['client'] != receipt['device']:
                continue
            if receipt['action'] == 'refresh' and (row['revoked'] or row['expired']):
                continue
            if row['expired'] and not row['revoked']:
                raise ValueError('device-delivery-expired')
            grants[host + '/' + token] = [sha(raw), row['revoked']]
    if sha(encoded(grants)) != receipt['grants_sha256']:
        raise ValueError('device-final-publication-unconfirmed')
