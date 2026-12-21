"""Resumable encrypted device issue, refresh and complete fleet revocation."""
from __future__ import annotations

import base64
import copy
import json
import secrets
from datetime import UTC, datetime
from functools import cache

from client_delivery_identity import authority, digest
from client_payload import ROOT, materialize, native_delivery, options
from device_lifecycle_credentials import ACTIVE, discover, issue, profile, revoke
from device_lifecycle_probe import render_profiles
from device_lifecycle_receipt import OUTPUT, RETIRES, complete, counters, retiring, verify_grants
from device_migration import envelope, parse_snapshot, un64
from device_migration_io import encoded, sha
from encrypted_client_document import MAX_BYTES, check_candidate, operate
from secrets_document_schema import current_errors


@cache
def document_validator():
    import jsonschema
    return jsonschema.Draft202012Validator(json.loads((ROOT / 'secrets/schema.json').read_text()))


def checked(document):
    if current_errors(document_validator(), document):
        raise ValueError('invalid-device-operation-document')
    return document, {}


def postimage(current, candidate):
    result = copy.deepcopy(candidate)
    if 'device_operations' in current:
        result['device_operations'] = current['device_operations']
    return checked(result)


def content(document):
    return {key: copy.deepcopy(value) for key, value in document.items() if key != 'device_operations'}


def fingerprint(document):
    return sha(encoded(content(document)))


def b64(value):
    return base64.b64encode(value).decode()


def revocation_intent(journal, operation_id):
    immutable = {key: journal[key] for key in (
        'schema_version', 'manifest_sha256', 'action', 'device', 'source',
        'before', 'after', 'profiles', 'grants', 'artifact')}
    immutable['canaries'] = {host: {key: row[key] for key in ('token', 'document_b64')}
                             for host, row in journal['canaries'].items()}
    immutable['source'] = journal.get('resume_source', journal['source'])
    if 'retired_profiles' in journal:
        immutable['retired_profiles'] = journal['retired_profiles']
    return {'operation_id': operation_id, 'intent_sha256': sha(encoded(immutable))}


class Lifecycle:
    def __init__(self, manifest, io, *, writer=operate, now=None):
        self.manifest, self.io, self.writer = manifest, io, writer
        self.nodes = {node['host']: node for node in manifest['nodes']}
        self.origins = {pub['host']: pub['origin'] for pub in manifest['publishers']}
        self.journal_host = manifest['journal_host']
        self.journal_path = self.nodes[self.journal_host]['secrets_file']
        self.now = now or (lambda: datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'))
        inputs = {str(k): v for k, v in getattr(io, 'fences', {}).items() if k != getattr(io, 'manifest_path', None)}
        self.manifest_digest = sha(encoded({'manifest': manifest, 'inputs': inputs}))
        self.name, self.action = manifest['device'], manifest['action']
        self.private = manifest['delivery'] is not None and (manifest['delivery']['format'] == 'native' or not manifest['publishers'])

    def documents(self):
        self.io.revalidate()
        return {host: self.io.read(node['secrets_file']) for host, node in self.nodes.items()}

    def snapshots(self, canaries=None):
        result = {}
        for pub in self.manifest['publishers']:
            host = pub['host']
            self.io.publisher(host, 'ready')
            result[host] = parse_snapshot(self.io.publisher(host, 'snapshot'), canary=(canaries or {}).get(host))
        return result

    def inspect(self):
        self.io.verify_publisher_scope()
        source = self.io.source_identity()
        if self.action in OUTPUT or self.private:
            self.io.admit_output(self.manifest['delivery']['output'])
        documents, snapshots = self.documents(), self.snapshots()
        for document in documents.values():
            records = document.get('device_operations', {})
            if any(record.get('phase') != 'complete' for record in records.values()):
                raise ValueError('resume-existing-device-operation-first')
            if self.manifest['id'] in records or any(
                    item['operation_id'] == self.manifest['id'] for record in records.values() for item in record.get('history', [])):
                raise ValueError('device-operation-id-already-used')
        found = {host: discover(doc, self.name) for host, doc in documents.items()}
        if self.action == 'issue' and any(found.values()):
            raise ValueError('device-already-exists-in-fleet')
        grants = {host: {token: row for token, row in snapshot['rows'].items()
                        if envelope(un64(row['document_b64']))[0]['client'] == self.name}
                  for host, snapshot in snapshots.items()}
        if self.action != 'issue' and not any(found.values()) and not (self.action == 'revoke' and any(grants.values())):
            raise ValueError('device-not-found-in-fleet')
        if any(snapshot['bootstrap'] for snapshot in snapshots.values()):
            raise ValueError('drain-active-bootstrap-grants-before-device-operation')
        if self.action in ('refresh', 'rotate') and not self.private and not any(not row['revoked'] and not row['expired'] for rows in grants.values() for row in rows.values()):
            raise ValueError('device-has-no-active-grant-to-refresh')
        if (self.action == 'issue' or self.private and self.action != 'replace') and any(grants.values()):
            raise ValueError('device-has-existing-published-grants')
        if self.action in ('refresh', 'rotate'):
            for host in self.manifest['delivery']['hosts']:
                entry = documents[host].get('client_registry', {}).get(self.name)
                if not isinstance(entry, dict) or entry.get('status') not in ACTIVE:
                    raise ValueError('refresh-requires-active-device-authority-on-every-delivery-host')
                if self.action == 'rotate' and entry.get('hosts') != self.manifest['delivery']['hosts']:
                    raise ValueError('rotate-requires-same-device-hosts')
                if not self.private:
                    token = entry.get('token_sha256')
                    publishers = [name for name, rows in grants.items() if token in rows]
                    if len(publishers) != 1 or self.origins[publishers[0]] != entry.get('subscription_origin'):
                        raise ValueError('refresh-requires-exact-canonical-grant')
                    row = grants[publishers[0]][token]
                    if (row['revoked'] or row['expired'] or entry.get('token_hash_prefix') != token[:8]
                            or envelope(un64(row['document_b64']))[0]['expires'] != entry['token_expires']):
                        raise ValueError('refresh-requires-exact-canonical-grant')
        review = {'operation_id': self.manifest['id'], 'action': self.action, 'device': self.name, 'source': source,
                  'nodes': {host: sorted(kinds) for host, kinds in found.items()},
                  'grants': {host: len(rows) for host, rows in grants.items()}}
        review['approval'] = sha(encoded({'manifest': self.manifest_digest, 'documents': {host: sha(encoded(doc)) for host, doc in documents.items()},
                                         'snapshots': snapshots, 'source': source}))
        return documents, snapshots, grants, review

    def _save(self, journal, *, initial=None):
        if len(encoded(journal)) > MAX_BYTES // 2:
            raise ValueError('device-operation-journal-capacity')
        self._validate_journal(journal)
        self.io.revalidate()
        if self.io.source_identity() != self._resume_source(journal):
            raise ValueError('device-source-changed')
        def transform(document):
            allowed = {journal['before'][self.journal_host], fingerprint(journal['after'][self.journal_host])}
            if fingerprint(document) not in allowed:
                raise ValueError('device-journal-authority-changed')
            if initial is not None:
                if document != initial:
                    raise ValueError('device-journal-authority-changed')
                document['device_operations'] = {}
            records = document['device_operations']
            previous = records.get(self.manifest['id'])
            if initial is None and (previous is None or previous['manifest_sha256'] != self.manifest_digest):
                raise ValueError('device-operation-manifest-changed')
            if previous and previous['phase'] == 'complete':
                raise ValueError('device-operation-already-complete')
            records[self.manifest['id']] = complete(journal) if journal['phase'] == 'complete' else copy.deepcopy(journal)
            return checked(document)
        self.writer(self.journal_path, transform)

    def _render(self, documents, format, expires, *, token_hash=None):
        delivery = self.manifest['delivery']
        hosts = delivery['hosts']
        selected = options(format, hosts=hosts, cohorts=[self.nodes[host]['cohort'] for host in hosts],
                           awg_host=delivery['awg_host'], expires=expires, utls='')
        paths = [self.nodes[host]['secrets_file'] for host in hosts]
        payload, bindings = materialize(self.name, selected, documents={node['secrets_file']: documents[host] for host, node in self.nodes.items()},
            source_paths=paths, private_only=True, extended=format == 'ripdpi', endpoints={host: self.io.endpoint(host) for host in hosts})
        for host in hosts:
            entry = documents[host]['client_registry'][self.name]
            if token_hash is not None and token_hash != entry.get('token_sha256'):
                continue
            auth = authority(documents[host], create=True)
            entry.update(status='delivered', hosts=list(hosts), cohorts=list(selected['cohorts']), delivery_sources=list(paths),
                         delivery_options=selected, token_expires=expires, awg_delivery_host=selected['awg_host'],
                         last_payload_identity=digest(self.name, selected, payload, bindings, auth))
            entry['formats'] = sorted(set(entry.get('formats', [])) | {format})
            entry.pop('migration_delivery', None)
            if self.private:
                entry.pop('subscription_origin', None)
                entry.pop('token_sha256', None)
                entry['token_hash_prefix'] = ''
        return payload

    def _issue_expired(self):
        expires = self.manifest['delivery']['expires'] if self.action in OUTPUT else ''
        return bool(expires and datetime.fromisoformat(expires) <= datetime.fromisoformat(self.now()))

    def prepare(self, approval):
        documents, snapshots, grants, review = self.inspect()
        if approval != review['approval']:
            raise ValueError('exact-device-operation-approval-required')
        if self._issue_expired():
            raise ValueError('device-delivery-expired')
        before = {host: fingerprint(doc) for host, doc in documents.items()}
        after = {host: content(doc) for host, doc in documents.items()}
        if self.action in ('revoke', 'replace'):
            after = revoke(after, self.name)
        if self.action == 'replace':
            for doc in after.values():
                doc.get('client_registry', {}).pop(self.name, None)
        if self.action in ('issue', 'replace'):
            after = issue(after, self.nodes, self.name, self.manifest['delivery']['hosts'], self.now())
        journal = {'schema_version': 1, 'manifest_sha256': self.manifest_digest, 'phase': 'prepared', 'action': self.action,
                   'device': self.name, 'source': review['source'], 'before': before, 'after': after, 'profiles': {}, 'grants': {},
                   'written': [], 'adopted': [], 'published': [], 'artifact': None, 'canaries': {}, 'revocation': None}
        if self.action in ('revoke', 'replace'):
            key = 'retired_profiles' if self.action == 'replace' else 'profiles'
            journal[key] = self._revocation_profiles(documents)
        for host in documents:
            if self.action != 'revoke' and host in self.manifest['delivery']['hosts']:
                journal['profiles'][host] = render_profiles(after[host], self.nodes[host]['cohort'], self.name, host, self.io.endpoint(host))
        if self.private and self.manifest['delivery']['format'] == 'native':
            payload = self._render(after, 'native', '')
            journal['artifact'] = b64(encoded({'schema_version': 1, 'device': self.name,
                'subscription_url': None, 'profile': None, **payload['native']}))
        elif self.action in OUTPUT or self.private:
            expires = '' if self.private else self.manifest['delivery']['expires']
            payload = self._render(after, self.manifest['delivery']['format'], expires)
            artifact = {'schema_version': 1, 'device': self.name, 'subscription_url': None,
                        'profile': payload, 'amneziawg_configs': {}, 'naive_uris': {}}
            if not self.private:
                token = secrets.token_urlsafe(32)
                token_hash = sha(token.encode())
                host = self.manifest['publishers'][0]['host']
                document = encoded({'schema_version': 1, 'client': self.name, 'expires': expires, 'payload_b64': b64(encoded(payload))})
                journal['grants'][host] = {token_hash: {'before': None, 'after': b64(document)}}
                artifact['subscription_url'] = self.origins[host] + '/sub/' + token
                for selected in self.manifest['delivery']['hosts']:
                    after[selected]['client_registry'][self.name].update(
                        token_hash_prefix=token_hash[:8], token_sha256=token_hash, subscription_origin=self.origins[host])
            for selected in self.manifest['delivery']['hosts']:
                native, _ = native_delivery(after[selected], profile(self.nodes[selected]['cohort']), self.name,
                                            selected, self.io.endpoint(selected))
                for key in native:
                    artifact[key].update(native[key])
            journal['artifact'] = b64(encoded(artifact))
        if self.action in RETIRES or self.action == 'refresh' and not self.private:
            for host, rows in grants.items():
                changes = journal['grants'].setdefault(host, {})
                for token_hash, row in rows.items():
                    original = un64(row['document_b64'])
                    if self.action in RETIRES:
                        revoked = after[host].setdefault('subscription', {}).setdefault('revoked_tokens', [])
                        if token_hash not in revoked:
                            revoked.append(token_hash)
                        updated = original
                    else:
                        if row['revoked'] or row['expired']:
                            continue
                        grant, previous = envelope(original)
                        format = 'ripdpi' if 'ripdpi' in previous else 'singbox'
                        if any('protocol' in item for item in previous.get('outbounds', [])):
                            raise ValueError('unsupported-device-grant-format')
                        payload = self._render(after, format, grant['expires'], token_hash=token_hash)
                        updated = encoded(dict(grant, payload_b64=b64(encoded(payload))))
                    changes[token_hash] = {'before': row['document_b64'], 'after': b64(updated)}
        if self.action in RETIRES:
            self._prepare_revocation(journal)
        if self.action != 'revoke':
            for host, changes in journal['grants'].items():
                existing = snapshots[host]['rows']
                size = sum(len(un64(row['document_b64'])) for row in existing.values())
                for grant in changes.values():
                    size += len(un64(grant['after'])) - (len(un64(grant['before'])) if grant['before'] else 0)
                    if size > 2 * 1024 * 1024 or len(set(existing) | set(changes)) > 256:
                        raise ValueError('device-publisher-capacity')
        initial = documents[self.journal_host]
        checked(initial)
        history = []
        for operation_id, record in initial.get('device_operations', {}).items():
            self._validate_evidence(record)
            history.extend(record.get('history', []))
            history.append({'operation_id': operation_id, 'action': record['action'], 'device': record['device'],
                            'manifest_sha256': record['manifest_sha256'], 'result_sha256': sha(encoded(record))})
        journal['history'] = history[-63:]
        self._check_capacity(documents, journal)
        self._save(journal, initial=initial)
        return self.status()

    def _check_capacity(self, documents, journal):
        """Reserve space for progress and a source rebind before committing the first intent."""
        projected = dict(journal, phase='runtime-adopted', written=list(self.nodes), adopted=sorted(self._runtime_hosts(journal)),
                         published=[host + '/' + token for host, grants in journal['grants'].items() for token in grants],
                         resume_source=journal['source'])
        if self.action == 'refresh':
            projected['expired'] = []
        if journal['artifact'] is not None:
            projected['recipient_file'] = {'stage': '.device-' + 'a'*32, 'identity': '9'*20 + ':' + '9'*20}
        if len(encoded(projected)) > MAX_BYTES // 2:
            raise ValueError('device-operation-journal-capacity')
        for host, node in self.nodes.items():
            def transform(current, host=host):
                if current != documents[host]:
                    raise ValueError('device-journal-authority-changed')
                if host == self.journal_host:
                    current['device_operations'] = {self.manifest['id']: projected}
                return postimage(current, journal['after'][host])
            check_candidate(node['secrets_file'], transform)

    def _revocation_profiles(self, documents):
        return {host: render_profiles(document, self.nodes[host]['cohort'], self.name, host,
                                      self.io.endpoint(host), include_disabled=True)
                for host, document in documents.items() if set(discover(document, self.name)) - {'registry'}}

    def _prepare_revocation(self, journal):
        for pub in self.manifest['publishers']:
            host = pub['host']
            if host in journal['canaries']:
                token_hash = sha(journal['canaries'][host]['token'].encode())
                revoked = journal['after'][host].setdefault('subscription', {}).setdefault('revoked_tokens', [])
                if token_hash not in revoked:
                    revoked.append(token_hash)
                continue
            token = secrets.token_urlsafe(32)
            payload = encoded({'device_revocation_nonce': secrets.token_hex(32)})
            document = encoded({'schema_version': 1, 'client': 'device-revocation-check', 'expires': '', 'payload_b64': b64(payload)})
            journal['canaries'][host] = {'token': token, 'document_b64': b64(document), 'positive': False, 'cleanup_started': False, 'cleaned': False}
            journal['after'][host].setdefault('subscription', {}).setdefault('revoked_tokens', []).append(sha(token.encode()))
        journal['revocation'] = revocation_intent(journal, self.manifest['id'])

    def _journal(self, *, renewing=False, records=None):
        if records is None:
            records = self.io.read(self.journal_path).get('device_operations', {})
        journal = records.get(self.manifest['id'])
        if not isinstance(journal, dict) or journal.get('manifest_sha256') != self.manifest_digest:
            raise ValueError('device-operation-not-prepared-or-manifest-changed')
        if journal.get('action') == 'revoke':
            self.action = 'revoke'
            self.private = False
        self._validate_journal(journal, intent=not renewing)
        return copy.deepcopy(journal)

    def _validate_journal(self, journal, *, intent=True):
        root = document_validator()
        summary = journal.get('schema_version') == 2
        definition = 'device_operation_summary' if summary else 'device_operation_record'
        validator = root.evolve(schema=root.schema['$defs'][definition])
        if next(validator.iter_errors(journal), None) is not None:
            raise ValueError('invalid-device-operation-journal')
        if summary:
            if (journal['checksum'] != sha(encoded({k: v for k, v in journal.items() if k != 'checksum'}))
                    or journal['action'] != self.action or journal['device'] != self.name
                    or not set(journal['runtime_hosts']) <= set(self.nodes)):
                raise ValueError('device-revocation-intent-changed')
            return
        expected = revocation_intent(journal, self.manifest['id']) if self.action in RETIRES else None
        if intent and journal['revocation'] != expected:
            raise ValueError('device-revocation-intent-changed')
        hosts = set(self.nodes)
        if 'recipient_file' in journal and (
                (journal['recipient_file'] is None) != (self.action == 'revoke')
                or self.action != 'revoke' and (journal['artifact'] is None or journal['phase'] not in ('runtime-adopted', 'complete'))):
            raise ValueError('invalid-device-operation-journal')
        if (set(journal['before']) != hosts or set(journal['after']) != hosts
                or not set(journal['profiles']) <= hosts or not set(journal['grants']) <= {p['host'] for p in self.manifest['publishers']}
                or not set(journal['written']) <= hosts or not set(journal['adopted']) <= set(journal['written'])
                or journal['action'] != self.action or journal['device'] != self.name
                or (journal['artifact'] is not None) != (self.action in OUTPUT or self.private)
                or not set(journal.get('retired_profiles', {})) <= hosts
                or set(journal['canaries']) != ({pub['host'] for pub in self.manifest['publishers']} if self.action in RETIRES else set())):
            raise ValueError('invalid-device-operation-journal')
        self._validate_evidence(journal)

    def _validate_evidence(self, journal):
        if journal['schema_version'] == 2:
            if journal['checksum'] != sha(encoded({k: v for k, v in journal.items() if k != 'checksum'})):
                raise ValueError('invalid-device-operation-summary')
            return
        hosts = set(journal['before'])
        grant_ids = {host + '/' + token for host, grants in journal['grants'].items() for token in grants}
        expired = set(journal.get('expired', []))
        if (set(journal['after']) != hosts or not set(journal['published']) <= grant_ids
                or expired and (journal['action'] != 'refresh' or expired - grant_ids or expired.intersection(journal['published']))):
            raise ValueError('invalid-device-operation-journal')
        affected = self._runtime_hosts(journal)
        if ((journal['phase'] != 'prepared' and set(journal['written']) != hosts)
                or (journal['phase'] in ('runtime-adopted', 'complete') and set(journal['adopted']) != affected)
                or (journal['phase'] == 'complete' and set(journal['published']) | expired != grant_ids)
                or (journal['written'] and not all(c['positive'] for c in journal['canaries'].values()))
                or (journal['phase'] == 'complete' and not all(c['cleaned'] for c in journal['canaries'].values()))):
            raise ValueError('incomplete-device-operation-evidence')

    @staticmethod
    def _resume_source(journal):
        return journal.get('resume_source', journal['source'])

    def _rebind_approval(self, journal, source):
        return sha(encoded({'operation_id': self.manifest['id'], 'manifest_sha256': self.manifest_digest,
                            'from': self._resume_source(journal), 'to': source}))

    def _rebind(self, journal, approval):
        source = self.io.source_identity()
        if source == self._resume_source(journal):
            raise ValueError('device-source-unchanged')
        if journal['adopted']:
            raise ValueError('device-source-rebind-after-runtime-adoption')
        if approval != self._rebind_approval(journal, source):
            raise ValueError('exact-device-source-rebind-approval-required')
        journal['resume_source'] = source
        if self.action in RETIRES:
            journal['revocation'] = revocation_intent(journal, self.manifest['id'])
        self._save(journal)

    @staticmethod
    def _runtime_hosts(journal):
        if journal['action'] in RETIRES:
            return set(journal['before'])
        return {host for host, before in journal['before'].items() if before != fingerprint(journal['after'][host])} | set(journal['profiles'])

    def _fence(self, journal, *, recovery_documents=None):
        if self.io.source_identity() != self._resume_source(journal):
            raise ValueError('device-source-changed')
        if recovery_documents is None and self._issue_expired():
            raise ValueError('device-delivery-expired')
        for host, doc in (self.documents() if recovery_documents is None else recovery_documents).items():
            expected = {fingerprint(journal['after'][host])} if host in journal['written'] else {journal['before'][host], fingerprint(journal['after'][host])}
            if fingerprint(doc) not in expected:
                raise ValueError('device-authority-changed-during-operation')
        snapshots = self.snapshots(journal['canaries'])
        for host, snapshot in snapshots.items():
            if snapshot['bootstrap']:
                raise ValueError('new-bootstrap-grant-during-device-operation')
            canary = journal['canaries'].get(host)
            current = {token: row for token, row in snapshot['rows'].items()
                       if envelope(un64(row['document_b64']))[0]['client'] == self.name
                       and not (canary is not None and token == sha(canary['token'].encode())
                                and row['document_b64'] == canary['document_b64'])}
            known = journal['grants'].get(host, {})
            for token, row in current.items():
                if token not in known:
                    if self.action == 'refresh' and (row['revoked'] or row['expired']):
                        continue
                    raise ValueError('new-device-grant-during-operation')
                if row['document_b64'] not in (known[token]['before'], known[token]['after']):
                    raise ValueError('device-grant-changed-during-operation')
                if not retiring(self.action, known[token]) and (row['revoked'] or (row['expired'] and self.action != 'refresh' and recovery_documents is None)):
                    raise ValueError('device-grant-no-longer-active')
                if host + '/' + token in journal.get('expired', []) and not row['expired']:
                    raise ValueError('device-grant-expiry-changed')
            for token, grant in known.items():
                confirmed = host + '/' + token in journal['published']
                if token not in current and (confirmed or grant['before'] is not None):
                    raise ValueError('device-grant-disappeared')
                if confirmed and current[token]['document_b64'] != grant['after']:
                    raise ValueError('device-final-publication-unconfirmed')
        return snapshots

    def _probe(self, host, profiles, *, retired=False):
        if not profiles:
            raise ValueError('device-probe-coverage-empty')
        deny = retired or self.action == 'revoke'
        result = self.io.probe(host, profiles, 'deny' if deny else 'accept')
        if (not isinstance(result, dict) or result.get('control') != 'passed' or result.get('cleanup') != 'confirmed'
                or not isinstance(result.get('profiles'), list) or len(result['profiles']) != len(profiles)
                or {row.get('id') for row in result['profiles']} != {row['id'] for row in profiles}):
            raise ValueError('device-native-probe-incomplete')
        expected = 'denied' if deny else 'accepted'
        for row in result['profiles']:
            if row.get('state') != expected or any(row.get(key) is not True for key in ('control_ok', 'setup_ok', 'cleanup_ok')):
                raise ValueError('device-native-probe-incomplete')
            if deny and not (row.get('peer_absent') is True and (
                    row.get('runtime_healthy') is True or row.get('inactive_confirmed') is True)):
                raise ValueError('device-revocation-runtime-witness-incomplete')

    def _recover_issue(self, journal, approval):
        if approval != self._revoke_approval(journal):
            raise ValueError('exact-device-expiry-recovery-approval-required')
        self.io.verify_publisher_scope()
        documents = self.documents()
        snapshots = self._fence(journal, recovery_documents=documents)
        if self.action in ('refresh', 'rotate'):
            journal['profiles'] = self._revocation_profiles(documents)
        after = revoke({host: content(doc) for host, doc in documents.items()}, self.name)
        for host, snapshot in snapshots.items():
            grants = journal['grants'].setdefault(host, {})
            for token, row in snapshot['rows'].items():
                canary = journal['canaries'].get(host)
                if (canary and token == sha(canary['token'].encode())
                        and row['document_b64'] == canary['document_b64']):
                    continue
                if envelope(un64(row['document_b64']))[0]['client'] == self.name:
                    grants[token] = {'before': row['document_b64'], 'after': row['document_b64']}
            revoked = after[host].setdefault('subscription', {}).setdefault('revoked_tokens', [])
            for token in list(grants):
                if token not in revoked:
                    revoked.append(token)
                if token not in snapshot['rows']:
                    del grants[token]
        journal.pop('expired', None)
        prior_revocation = journal['revocation']
        artifact = journal['artifact']
        journal.update(action='revoke', phase='prepared', before={host: fingerprint(doc) for host, doc in documents.items()},
                       after=after, artifact=None, written=[], adopted=[], published=[])
        self._prepare_revocation(journal)
        if prior_revocation:
            for host in self.nodes:
                self.io.runtime(host, after[host], check=True, revocation=journal['revocation'])
        if 'recipient_file' in journal:
            try:
                self.io.discard_output(self.manifest['delivery']['output'], un64(artifact), journal['recipient_file'])
            except (OSError, ValueError):
                journal['recipient_file'] = None
            else:
                del journal['recipient_file']
        self.action = 'revoke'
        self.private = False
        self._save(journal)

    def _revoke_approval(self, journal):
        return sha(encoded({'revoke_pending': self.manifest['id'], 'journal': journal}))

    def run(self, approval=None):
        journal = self._journal(renewing=approval is not None)
        if journal['phase'] == 'complete':
            if approval is not None:
                raise ValueError('device-source-rebind-after-runtime-adoption')
            self.verify()
            return self.status()
        if (self.action != 'revoke' and (self._issue_expired() or approval == self._revoke_approval(journal))
                and self.io.source_identity() == self._resume_source(journal)):
            self._recover_issue(journal, approval)
        elif approval is not None:
            self._rebind(journal, approval)
        self.io.verify_publisher_scope()
        self._fence(journal)
        for host, canary in journal['canaries'].items():
            if not canary['positive']:
                token_hash = sha(canary['token'].encode())
                document = un64(canary['document_b64'])
                self.io.publisher(host, 'publish', token_hash, None, document)
                self.io.read_route(host, canary['token'], un64(envelope(document)[0]['payload_b64']))
                canary['positive'] = True
                self._save(journal)
        for host, node in self.nodes.items():
            candidate = journal['after'][host]
            if host not in journal['written']:
                def transform(current, host=host, candidate=candidate):
                    expected = fingerprint(current)
                    if expected not in {journal['before'][host], fingerprint(candidate)}:
                        raise ValueError('device-authority-CAS-conflict')
                    return postimage(current, candidate)
                self.writer(node['secrets_file'], transform)
                journal['written'].append(host)
                self._save(journal)
            self._fence(journal)
        if journal['phase'] != 'runtime-adopted':
            journal['phase'] = 'authority-written'
            self._save(journal)
        affected = self._runtime_hosts(journal)
        for host in sorted(affected):
            if host not in journal['adopted']:
                self.io.runtime(host, journal['after'][host], check=True, revocation=journal['revocation'])
                self._fence(journal)
                self.io.runtime(host, journal['after'][host], revocation=journal['revocation'])
                self._fence(journal)
                if host in journal['profiles']:
                    self._probe(host, journal['profiles'][host])
                if host in journal.get('retired_profiles', {}):
                    self._probe(host, journal['retired_profiles'][host], retired=True)
                journal['adopted'].append(host)
                self._save(journal)
        journal['phase'] = 'runtime-adopted'
        self._save(journal)
        for host, grants in journal['grants'].items():
            if self.action != 'revoke' and grants:
                self.io.verify_routes(host)
            for token, grant in grants.items():
                snapshots = self._fence(journal)
                row = snapshots[host]['rows'].get(token)
                key = host + '/' + token
                if self.action == 'refresh' and row and row['expired']:
                    if key not in journal['published'] and key not in journal.get('expired', []):
                        journal.setdefault('expired', []).append(key)
                        self._save(journal)
                    continue
                if retiring(self.action, grant):
                    if row is None or not row['revoked']:
                        raise ValueError('device-publisher-revocation-unconfirmed')
                elif row is None or row['document_b64'] != grant['after']:
                    response = self.io.publisher(host, 'publish', token, sha(un64(grant['before'])) if grant['before'] else None, un64(grant['after']))
                    if response.get('document_sha256') != sha(un64(grant['after'])):
                        raise ValueError('device-publication-acknowledgement-unconfirmed')
                if key not in journal['published']:
                    journal['published'].append(key)
                    self._save(journal)
        for host in sorted(affected):
            self.io.runtime(host, journal['after'][host], verify_only=True, revocation=journal['revocation'])
        for host, profiles in journal['profiles'].items():
            self._probe(host, profiles)
        for host, profiles in journal.get('retired_profiles', {}).items():
            self._probe(host, profiles, retired=True)
        snapshots = self._fence(journal)
        for host, grants in journal['grants'].items():
            for token, grant in grants.items():
                row = snapshots[host]['rows'].get(token)
                if host + '/' + token in journal.get('expired', []) and row and row['expired']:
                    continue
                if row is None or row['document_b64'] != grant['after'] or row['revoked'] != retiring(self.action, grant):
                    raise ValueError('device-final-publication-unconfirmed')
                if grant['before'] is None:
                    url = json.loads(un64(journal['artifact']))['subscription_url']
                    prefix = self.manifest['publishers'][0]['origin'] + '/sub/'
                    bearer = url.removeprefix(prefix)
                    if not url.startswith(prefix) or sha(bearer.encode()) != token:
                        raise ValueError('device-recipient-grant-mismatch')
                    payload = un64(envelope(un64(grant['after']))[0]['payload_b64'])
                    self.io.read_route(host, bearer, payload)
        for host, canary in journal['canaries'].items():
            row = snapshots[host]['rows'].get(sha(canary['token'].encode()))
            if ((row is None and not canary['cleanup_started'])
                    or row is not None and (row['document_b64'] != canary['document_b64'] or not row['revoked'] or row['expired'])):
                raise ValueError('device-revocation-canary-authority-unconfirmed')
            self.io.verify_routes(host)
            self.io.read_route(host, canary['token'], b'', revoked=True)
            if not canary['cleaned']:
                canary['cleanup_started'] = True
                self._save(journal)
                result = self.io.publisher(host, 'publish', sha(canary['token'].encode()), sha(un64(canary['document_b64'])), None)
                if result.get('document_sha256') is not None:
                    raise ValueError('device-canary-cleanup-unconfirmed')
                canary['cleaned'] = True
                self._save(journal)
        self.io.verify_publisher_scope()
        final = self._fence(journal)
        if self.action in RETIRES:
            for host in journal['canaries']:
                hashes = {token for token, grant in journal['grants'].get(host, {}).items() if retiring(self.action, grant)}
                if sha(journal['canaries'][host]['token'].encode()) in final[host]['rows']:
                    raise ValueError('device-canary-cleanup-unconfirmed')
                if any(not final[host]['rows'].get(token, {}).get('revoked', False) for token in hashes):
                    raise ValueError('device-final-revocation-changed')
        if journal['artifact'] is not None:
            def remember(record):
                journal['recipient_file'] = record
                self._save(journal)
            self.io.output(self.manifest['delivery']['output'], un64(journal['artifact']),
                           journal.get('recipient_file'), remember)
        journal['phase'] = 'complete'
        self._save(journal)
        return self.status()

    def _verify_authority(self, receipt):
        if self.io.source_identity() != self._resume_source(receipt):
            raise ValueError('device-source-changed')
        if self._issue_expired():
            raise ValueError('device-delivery-expired')
        current = {host: content(doc) for host, doc in self.documents().items()}
        if sha(encoded(current)) != receipt['authority_sha256']:
            raise ValueError('device-authority-changed-during-operation')
        return current

    def verify(self):
        receipt = self._journal()
        if receipt['schema_version'] != 2:
            raise ValueError('device-operation-incomplete')
        self.io.verify_publisher_scope()
        current = self._verify_authority(receipt)
        for host in receipt['runtime_hosts']:
            self.io.runtime(host, current[host], verify_only=True, revocation=receipt['revocation'])
        if self.action != 'revoke':
            for host in self.manifest['delivery']['hosts']:
                profiles = render_profiles(current[host], self.nodes[host]['cohort'], self.name, host, self.io.endpoint(host))
                self._probe(host, profiles)
        self.io.verify_publisher_scope()
        verify_grants(receipt, self.snapshots())
        for host in self.origins:
            self.io.verify_origin(host)
        self._verify_authority(receipt)
        return self.status() | {'verified': True, 'retired_profiles_retested': False}

    def status(self):
        records = self.io.read(self.journal_path).get('device_operations', {})
        for record in records.values():
            for item in record.get('history', []):
                if item['operation_id'] == self.manifest['id'] and item['manifest_sha256'] == self.manifest_digest:
                    return {'operation_id': item['operation_id'], 'action': item['action'], 'device': item['device'],
                            'phase': 'complete', 'archived': True}
        journal = self._journal(renewing=True, records=records)
        counts = journal['counts'] if journal['schema_version'] == 2 else counters(journal)
        result = {'operation_id': self.manifest['id'], 'action': self.action, 'device': self.name,
                  'phase': journal['phase'], **counts}
        if not result['grants_expired']:
            del result['grants_expired']
        if journal['phase'] == 'complete':
            return result
        try:
            source = self.io.source_identity()
        except Exception:  # noqa: BLE001 - a dirty checkout still reports stored evidence
            return result
        if self.action != 'revoke' and source == self._resume_source(journal):
            result['revocation_approval'] = self._revoke_approval(journal)
            if self._issue_expired():
                result['expiry_recovery_approval'] = result['revocation_approval']
        if source != self._resume_source(journal) and not journal['adopted']:
            result['source_rebind_approval'] = self._rebind_approval(journal, source)
        return result
