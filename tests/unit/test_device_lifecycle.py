"""Real encrypted intent and local publisher IO; runtime callbacks are orchestration only."""
import base64
import copy
import hashlib
import json
import os
import secrets
import socket
import ssl
import subprocess
from pathlib import Path

import pytest
import yaml
import client_payload
import device_lifecycle_credentials
import device_lifecycle
from device_lifecycle import Lifecycle
from device_lifecycle_io import LocalIO
from device_migration_io import encoded
from encrypted_client_document import operate
from test_device_migration import LocalPublisherBase
from test_device_migration_route import HOSTNAME, route_io
from test_device_migration_route import tls_server as tls_server  # noqa: PLC0414
from test_subscription_document import service as service  # noqa: PLC0414
from test_vpn_consumer_reliability import context as context, data  # noqa: PLC0414

ROOT = Path(__file__).resolve().parents[2]


class Runtime(LocalPublisherBase):
    def __init__(self, service):
        super().__init__(service)
        self.events = []
        self.probe_state = None
        self.fail_runtime = False
        self.revocations = []

    def revalidate(self):
        pass

    def verify_publisher_scope(self):
        pass

    def source_identity(self):
        return {"DEPLOY_SOURCE_REVISION": "a"*40, "DEPLOYABLE_SOURCE_DIGEST": "b"*64}

    def admit_output(self, path):
        LocalIO.admit_output(self, path)

    def publication_io(self, host):
        self.route.hosts[host] = self.route.hosts['delivery']
        return self.route

    def verify_origin(self, host):
        LocalIO.verify_origin(self, host)

    def verify_routes(self, host):
        self.events.append(('route', host))

    def runtime(self, host, document, *, check=False, verify_only=False, revocation=None):
        self.events.append(('check' if check else 'verify' if verify_only else 'adopt', host))
        self.revocations.append(copy.deepcopy(revocation))
        if self.fail_runtime:
            self.fail_runtime = False
            raise OSError('runtime acknowledgement lost')
        if not check and not verify_only and host == 'upcloud:prod':
            self.service.REVOKED_FILE.write_text('\n'.join(document.get('subscription', {}).get('revoked_tokens', [])))

    def probe(self, host, profiles, mode):
        self.events.append(('probe', host))
        return {'schema_version': 1, 'control': 'passed', 'cleanup': 'confirmed', 'profiles': [
            {'id': p['id'], 'state': self.probe_state or ('accepted' if mode == 'accept' else 'denied'),
             'control_ok': True, 'setup_ok': True, 'cleanup_ok': True, 'peer_absent': mode == 'deny', 'runtime_healthy': True}
            for p in profiles]}

    def read_route(self, host, token, payload, *, revoked=False):
        self.route.read_route('delivery', token, b'' if revoked else payload, expected_status=410 if revoked else 200)

    output = LocalIO.output
    discard_output = LocalIO.discard_output


@pytest.fixture
def operation(service, tmp_path, monkeypatch, tls_server):
    tmp_path.chmod(0o700)
    key = tmp_path / 'test.age'
    subprocess.run(['age-keygen', '-o', str(key)], capture_output=True, check=True)
    recipient = subprocess.check_output(['age-keygen', '-y', str(key)], text=True).strip()
    monkeypatch.setenv('SOPS_AGE_KEY_FILE', str(key))
    path = tmp_path / 'node.sops.yaml'
    doc = yaml.safe_load((ROOT / 'tests/fixtures/secrets-sample.yml').read_text())
    cipher = subprocess.run(['sops', '--encrypt', '--age', recipient, '--input-type', 'json', '--output-type', 'yaml', '/dev/stdin'],
                            input=encoded(doc), capture_output=True, check=True).stdout
    path.write_bytes(cipher)
    path.chmod(0o600)
    manifest = {'schema_version': 1, 'id': '11111111-1111-4111-8111-111111111111', 'action': 'issue', 'device': 'new-phone',
                'inventory': str(tmp_path / 'inventory.ini'), 'known_hosts': str(tmp_path / 'known_hosts'), 'journal_host': 'upcloud:prod',
                'nodes': [{'host': 'upcloud:prod', 'alias': 'node', 'cohort': 'device-full-tailnet',
                           'secrets_file': str(path), 'awg_instance': 'awg0', 'xray_cohorts': []}],
                'publishers': [{'host': 'upcloud:prod', 'origin': 'https://delivery.example:8444', 'directory': '/var/lib/vpn-subscription'}],
                'delivery': {'hosts': ['upcloud:prod'], 'awg_host': 'upcloud:prod', 'format': 'ripdpi', 'expires': '', 'output': str(tmp_path / 'recipient.json')},
                'probe': {'url': 'https://control.example/', 'status': 200, 'body_sha256': '1'*64, 'timeout_seconds': 3}}
    with tls_server(service.Handler) as (port, _):
        runtime = Runtime(service)
        runtime.route = route_io(port)
        resolve = socket.getaddrinfo
        runtime.publisher_address = '127.0.0.1'
        def lookup(name, *args, **kwargs):
            if name in (HOSTNAME, 'other.example.test'):
                name = runtime.publisher_address
            return resolve(name, *args, **kwargs)
        monkeypatch.setattr(socket, 'getaddrinfo', lookup)
        yield Lifecycle(manifest, runtime)


def prepare(instance):
    review = instance.inspect()[-1]
    prepared = instance.prepare(review['approval'])
    assert prepared['phase'] == 'prepared'


def second_authority(manifest):
    node = manifest['nodes'][0]
    source = Path(node['secrets_file'])
    second = source.with_name('secondary.sops.yaml')
    second.write_bytes(source.read_bytes())
    second.chmod(0o600)
    manifest['nodes'].append(dict(node, host='upcloud:secondary', alias='secondary', secrets_file=str(second)))
    return second


def test_issue_does_not_prepare_an_intent_at_publisher_capacity(operation):
    other = encoded({'schema_version': 1, 'client': 'other', 'expires': '', 'payload_b64': base64.b64encode(b'{}').decode()})
    for index in range(256):
        operation.io.service._publish_subscription(f'{index:064x}', other)
    with pytest.raises(ValueError, match='publisher-capacity'):
        prepare(operation)
    assert not client_payload.read_document(operation.journal_path).get('device_operations')


def test_issue_produces_real_encrypted_authority_grant_and_usable_private_output(operation):
    initial = client_payload.read_document(operation.journal_path)
    prepare(operation)
    assert client_payload.read_document(operation.journal_path)['xray'] == initial['xray']
    result = operation.run()
    assert result['phase'] == 'complete' and result['recipient_artifact']
    artifact = json.loads(Path(operation.manifest['delivery']['output']).read_bytes())
    assert artifact['subscription_url'].startswith('https://delivery.example:8444/sub/')
    assert '<CLIENT_PRIVATE_KEY>' not in artifact['amneziawg_configs']['upcloud:prod']
    assert 'PrivateKey = ' in artifact['amneziawg_configs']['upcloud:prod']
    doc = client_payload.read_document(operation.journal_path)
    assert doc['client_registry']['phone'] == initial['client_registry']['phone']
    assert doc['client_registry']['new-phone']['subscription_origin'] == 'https://delivery.example:8444'
    private = doc['client_registry']['new-phone']['awg_private_key']
    assert private.encode() not in Path(operation.journal_path).read_bytes()
    assert operation.run() == result


def test_full_records_stored_before_the_path_minimum_keep_the_journal_writable(operation):
    prepare(operation)
    document = client_payload.read_document(operation.journal_path)
    record = document['device_operations'][operation.manifest['id']]
    record['phase'] = 'complete'
    assert device_lifecycle.checked(document)[0] is document
    record['after']['upcloud:prod']['xray']['xhttp_path'] = '/app-sync'
    assert device_lifecycle.postimage(document, device_lifecycle.content(document))[0]['device_operations'] == \
        document['device_operations']
    document['xray']['xhttp_path'] = '/app-sync'
    with pytest.raises(ValueError, match='invalid-device-operation-document'):
        device_lifecycle.postimage(document, device_lifecycle.content(document))


def test_unknown_probe_blocks_completion_without_rolling_credentials_back(operation):
    prepare(operation)
    operation.io.probe_state = 'unknown'
    with pytest.raises(ValueError, match='native-probe'):
        operation.run()
    assert operation.status()['phase'] != 'complete'
    assert 'new-phone' in client_payload.read_document(operation.journal_path)['client_registry']
    operation.io.probe_state = None
    assert operation.run()['phase'] == 'complete'


def test_delivery_nodes_record_the_origin_of_a_separate_publisher(operation):
    manifest = copy.deepcopy(operation.manifest)
    second_authority(manifest)
    manifest['publishers'][0]['host'] = 'upcloud:secondary'
    issue = Lifecycle(manifest, operation.io)
    prepare(issue)
    assert issue.run()['phase'] == 'complete'
    docs = issue.documents()
    assert issue.name not in docs['upcloud:secondary']['client_registry']
    entry = docs['upcloud:prod']['client_registry'][issue.name]
    assert entry['subscription_origin'] == 'https://delivery.example:8444'
    assert entry['token_sha256'] in issue.snapshots()['upcloud:secondary']['rows']


def test_recipient_route_must_serve_exact_payload_before_release(operation, monkeypatch):
    prepare(operation)
    path = Path(operation.manifest['delivery']['output'])
    expected = base64.b64decode(operation._journal()['artifact'])
    read_route = operation.io.read_route

    def wrong_payload(host, token, payload, **kwargs):
        return read_route(host, token, payload + b' ', **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(operation.io, 'read_route', wrong_payload)
        with pytest.raises(ValueError, match='route-mismatch'):
            operation.run()
    assert not path.exists()
    assert operation.run()['phase'] == 'complete'
    assert path.read_bytes() == expected


def test_failed_final_probe_withholds_the_recipient_artifact(operation, monkeypatch):
    prepare(operation)
    probe = operation.io.probe

    def fail_second(*args):
        result = probe(*args)
        operation.io.probe_state = 'unknown'
        return result

    monkeypatch.setattr(operation.io, 'probe', fail_second)
    with pytest.raises(ValueError, match='native-probe'):
        operation.run()
    assert operation.status()['grants_confirmed'] == 1
    assert not Path(operation.manifest['delivery']['output']).exists()


def test_new_process_refuses_changed_inventory_content(operation):
    operation.io.fences = {operation.manifest['inventory']: 'a' * 64}
    prepare(Lifecycle(operation.manifest, operation.io))
    operation.io.fences = {operation.manifest['inventory']: 'b' * 64}
    with pytest.raises(ValueError, match='manifest-changed'):
        Lifecycle(operation.manifest, operation.io).run()
    assert not operation.io.events


def test_revoke_published_but_unfinished_issue(operation):
    prepare(operation)
    operation.io.fail_after = True
    with pytest.raises(OSError):
        operation.run()
    result = operation.run(operation.status()['revocation_approval'])
    assert result['action'] == 'revoke' and result['phase'] == 'complete'
    assert not Path(operation.manifest['delivery']['output']).exists()
    rows = operation.snapshots()['upcloud:prod']['rows']
    assert len(rows) == 1 and all(row['revoked'] for row in rows.values())


def test_emergency_revoke_requires_denial_on_former_delivery_node(operation, monkeypatch):
    manifest = copy.deepcopy(operation.manifest)
    second = second_authority(manifest)
    former = 'upcloud:secondary'
    manifest['publishers'] = []
    manifest['delivery']['hosts'].append(former)
    manifest['delivery']['format'] = 'singbox'
    issue = Lifecycle(manifest, operation.io)
    prepare(issue)
    assert issue.run()['phase'] == 'complete'

    def retain_disabled_transport(doc):
        doc['naive_secrets'] = {'server_name': 'old.example.test', 'clients': [
            {'name': issue.name, 'username': issue.name, 'password': secrets.token_urlsafe(32)}]}
        return doc, {}

    operate(second, retain_disabled_transport)
    manifest.update(id='55555555-5555-4555-8555-555555555555', action='refresh')
    manifest['delivery']['hosts'].remove(former)
    manifest['delivery']['output'] += '.next'
    refresh = Lifecycle(manifest, operation.io)
    prepare(refresh)
    probe = operation.io.probe
    def still_active(host, profiles, mode):
        result = probe(host, profiles, mode)
        if host == former:
            assert mode == 'deny'
            for profile, row in zip(profiles, result['profiles'], strict=True):
                if profile['engine'] == 'naive':
                    row['state'] = 'accepted'
        return result
    with monkeypatch.context() as patch:
        patch.setattr(operation.io, 'probe', still_active)
        with pytest.raises(ValueError, match='native-probe'):
            refresh.run(refresh.status()['revocation_approval'])
    assert refresh.status()['phase'] != 'complete'
    operation.io.events.clear()
    resumed = Lifecycle(manifest, operation.io).run()
    assert resumed['action'] == 'revoke' and resumed['phase'] == 'complete'
    assert {host for event, host in operation.io.events if event == 'probe'} == {former, 'upcloud:prod'}


@pytest.mark.parametrize('action', ['rotate', 'replace'])
@pytest.mark.parametrize('emergency', [False, True])
def test_replace_credentials_or_rotate_grants(operation, action, emergency):
    prepare(operation)
    operation.run()
    before = client_payload.read_document(operation.journal_path)['client_registry']['new-phone']
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='33333333-3333-4333-8333-333333333333', action=action)
    manifest['delivery']['output'] += '.next'
    change = Lifecycle(manifest, operation.io)
    prepare(change)
    if emergency:
        change.io.fail_after = True
        with pytest.raises(OSError):
            change.run()
        pending = change.status()
        change.io.fail_runtime = True
        with pytest.raises(OSError, match='runtime acknowledgement lost'):
            change.run(pending['revocation_approval'])
        assert change.status() == pending
        assert change.run(pending['revocation_approval'])['action'] == 'revoke'
        assert not Path(manifest['delivery']['output']).exists()
        rows = change.snapshots()['upcloud:prod']['rows']
        assert len(rows) == 1 and rows[before['token_sha256']]['revoked']
        return
    assert change.run()['phase'] == 'complete'
    assert change.verify()['verified']
    after = client_payload.read_document(operation.journal_path)['client_registry']['new-phone']
    assert after['subscription_origin'] == 'https://delivery.example:8444'
    assert (before['awg_private_key'] == after['awg_private_key']) == (action == 'rotate')
    assert before['token_sha256'] != after['token_sha256']
    rows = change.snapshots()['upcloud:prod']['rows']
    assert rows[before['token_sha256']]['revoked'] and not rows[after['token_sha256']]['revoked']
    assert Path(manifest['delivery']['output']).is_file()
    assert not {'after', 'profiles', 'retired_profiles', 'grants', 'artifact', 'canaries'} & change._journal().keys()
    assert operation.status()['archived'] is True
    with pytest.raises(ValueError, match='not-prepared'):
        operation.run()


def test_lost_publisher_ack_reuses_same_token_and_exact_artifact(operation):
    prepare(operation)
    intended = copy.deepcopy(operation._journal())
    operation.io.fail_after = True
    with pytest.raises(OSError):
        operation.run()
    assert operation.run()['phase'] == 'complete'
    actual = operation.snapshots()['upcloud:prod']['rows']
    assert {k: v['document_b64'] for k, v in actual.items()} == {k: v['after'] for k, v in intended['grants']['upcloud:prod'].items()}
    assert Path(operation.manifest['delivery']['output']).read_bytes() == base64.b64decode(intended['artifact'])
    assert 'artifact' not in operation._journal()


@pytest.mark.parametrize('stage', ['prepared', 'runtime', 'published'])
def test_expired_issue_requires_review_then_resumes_full_revocation(operation, monkeypatch, stage):
    manifest = copy.deepcopy(operation.manifest)
    manifest['delivery']['expires'] = '2099-01-01T00:00:00Z'
    issue = Lifecycle(manifest, operation.io)
    prepare(issue)
    token = next(iter(issue._journal()['grants']['upcloud:prod']))
    if stage == 'runtime':
        operation.io.probe_state = 'unknown'
        with pytest.raises(ValueError, match='native-probe'):
            issue.run()
        operation.io.probe_state = None
    if stage == 'published':
        operation.io.fail_after = True
        with pytest.raises(OSError):
            issue.run()
    issue.now = lambda: '2100-01-01T00:00:00Z'
    monkeypatch.setattr(operation.io.service, '_expiry_due', lambda _: True)
    approval = issue.status()['expiry_recovery_approval']
    with pytest.raises(ValueError, match='expiry-recovery-approval'):
        issue.run('0'*64)
    assert issue.status()['action'] == 'issue'
    operation.io.fail_after = True
    with pytest.raises(OSError):
        issue.run(approval)
    result = Lifecycle(manifest, operation.io, now=issue.now).run()
    assert result['phase'] == 'complete' and result['action'] == 'revoke'
    assert not result['recipient_artifact'] and not Path(manifest['delivery']['output']).exists()
    doc = client_payload.read_document(operation.journal_path)
    assert all(row['name'] != 'new-phone' for row in doc['xray']['clients'])
    assert token in doc['subscription']['revoked_tokens']
    rows = issue.snapshots()['upcloud:prod']['rows']
    if stage == 'published':
        assert rows[token]['revoked'] and rows[token]['expired']
    else:
        assert token not in rows


def test_lost_encrypted_write_ack_recognizes_exact_committed_postimage(operation):
    prepare(operation)
    original = operation.writer
    first = True
    def lost(path, transform):
        nonlocal first
        result = original(path, transform)
        if first:
            first = False
            raise OSError('lost local acknowledgement')
        return result
    operation.writer = lost
    with pytest.raises(OSError):
        operation.run()
    assert operation.run()['phase'] == 'complete'


def test_approval_covers_full_current_authority(operation):
    approved = operation.inspect()[-1]['approval']
    operate(operation.journal_path, lambda doc: (dict(doc, timezone='UTC'), {}))
    with pytest.raises(ValueError, match='approval'):
        operation.prepare(approved)
    assert 'device_operations' not in client_payload.read_document(operation.journal_path)


@pytest.mark.parametrize('limit', ['journal', 'encrypted'])
def test_capacity_failure_leaves_original_ciphertext_and_no_intent(operation, monkeypatch, limit):
    path = Path(operation.journal_path)
    before = path.read_bytes()
    if limit == 'journal':
        monkeypatch.setattr('device_lifecycle.MAX_BYTES', 4096)
        error = 'device-operation-journal-capacity'
    else:
        monkeypatch.setattr('encrypted_client_document.MAX_BYTES', len(before) + 4096)
        error = 'private-document-too-large'
    with pytest.raises(ValueError, match=error):
        prepare(operation)
    assert path.read_bytes() == before
    assert not list(path.parent.glob('.*.client.*'))


def test_operation_65_compacts_completed_records_and_fences_replay(operation):
    prepare(operation)
    operation.run()
    revoke = Lifecycle(dict(operation.manifest, id='22222222-2222-4222-8222-222222222222', action='revoke', delivery=None), operation.io)
    stale = revoke.inspect()[-1]['approval']

    def full_history(doc):
        receipt = doc['device_operations'][operation.manifest['id']]
        receipt['history'] = [
            {'operation_id': f'00000000-0000-4000-8000-{i:012d}', 'manifest_sha256': f'{i:064x}',
             'result_sha256': f'{i + 1:064x}', 'device': 'new-phone', 'action': 'refresh'}
            for i in range(63)
        ]
        receipt.pop('checksum')
        receipt['checksum'] = hashlib.sha256(encoded(receipt)).hexdigest()
        return doc, {}

    operate(operation.journal_path, full_history)
    with pytest.raises(ValueError, match='approval'):
        revoke.prepare(stale)
    prepare(revoke)
    assert revoke.run()['phase'] == 'complete'
    records = client_payload.read_document(operation.journal_path)['device_operations']
    assert list(records) == [revoke.manifest['id']]
    history = records[revoke.manifest['id']]['history']
    assert len(history) == 63
    assert all(set(row) == {'operation_id', 'action', 'device', 'manifest_sha256', 'result_sha256'} for row in history)
    assert history[-1]['operation_id'] == operation.manifest['id']
    assert history[0]['operation_id'] == '00000000-0000-4000-8000-000000000001'
    assert operation.status()['archived'] is True
    with pytest.raises(ValueError, match='not-prepared'):
        operation.run()
    reused = Lifecycle(dict(revoke.manifest, id=operation.manifest['id']), operation.io)
    with pytest.raises(ValueError, match='already-used'):
        reused.inspect()
    with pytest.raises(ValueError, match='not-prepared'):
        reused.status()


def test_revoke_all_real_grants_preserves_unrelated_user_and_confirms_policy(operation):
    prepare(operation)
    operation.run()
    original = client_payload.read_document(operation.journal_path)
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='22222222-2222-4222-8222-222222222222', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    expected = revoke._journal()['revocation']
    operation.io.revocations.clear()
    assert revoke.run()['phase'] == 'complete'
    assert operation.io.revocations and all(value == expected for value in operation.io.revocations)
    assert revoke._journal()['revocation'] == expected
    altered = revoke._journal()
    altered['source']['DEPLOYABLE_SOURCE_DIGEST'] = 'c'*64
    with pytest.raises(ValueError, match='intent-changed'):
        revoke._validate_journal(altered)
    doc = client_payload.read_document(operation.journal_path)
    assert doc['client_registry']['new-phone']['status'] == 'revoked'
    assert 'subscription_origin' not in doc['client_registry']['new-phone']
    assert doc['client_registry']['phone'] == original['client_registry']['phone']
    assert all(row['name'] != 'new-phone' for row in doc['xray']['clients'])
    assert all(row['revoked'] for row in revoke.snapshots()['upcloud:prod']['rows'].values())


def test_revoke_controller_resumes_real_awg_journal_through_check_then_apply(operation, context, monkeypatch):
    prepare(operation)
    operation.run()
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='22222222-2222-4222-8222-222222222222', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    c = context
    candidate = b'[Interface]\nListenPort=51820\n# revoked peer removed\n'
    events = []
    runtime, ready = operation.io.runtime, c.awg.Adapter.ready
    failures = []
    def reject_once(self):
        if not failures:
            failures.append(True)
            raise c.tx.Refusal('injected-readiness-failure')
        return ready(self)
    monkeypatch.setattr(c.awg.Adapter, 'ready', reject_once)
    def reconcile(host, document, *, check=False, verify_only=False, revocation=None):
        if not verify_only:
            events.append('check' if check else 'apply')
            payload = {'check': check, 'revocation': revocation, 'candidates': [data(c.cfg, candidate)],
                       'firewall': base64.b64encode(c.fw.HEADER + b'table inet filter {}\n').decode()}
            c.awg.operate('recover', {'check': check, 'revocation': revocation})
            c.awg.operate('apply', payload)
        return runtime(host, document, check=check, verify_only=verify_only, revocation=revocation)
    monkeypatch.setattr(operation.io, 'runtime', reconcile)
    with pytest.raises(c.tx.Refusal, match='candidate-refused'):
        revoke.run()
    assert (c.awg.STATE / 'pending.json').exists()
    assert c.states['awg-quick@a0.service']['ActiveState'] == 'inactive'
    assert revoke.run()['phase'] == 'complete'
    assert events == ['check', 'apply', 'check', 'apply']
    assert c.cfg.read_bytes() == candidate
    assert not (c.awg.STATE / 'pending.json').exists()
    assert not (c.awg.STATE / 'firewall.json').exists()


@pytest.mark.parametrize('recovery', ['resume', 'revoke', 'foreign', 'replaced-during-withdrawal'])
def test_recipient_written_before_receipt_is_reconciled_after_restart(operation, monkeypatch, recovery):
    prepare(operation)
    output = Path(operation.manifest['delivery']['output'])
    intended = base64.b64decode(operation._journal()['artifact'])
    write = operation.io.output

    def interrupted(*args):
        write(*args)
        raise OSError('receipt not saved')

    with monkeypatch.context() as patch:
        patch.setattr(operation.io, 'output', interrupted)
        with pytest.raises(OSError, match='receipt not saved'):
            operation.run()
    assert output.read_bytes() == intended
    retry = Lifecycle(operation.manifest, operation.io)
    pending = retry.status()
    assert pending['recipient_artifact'] is None
    if recovery == 'resume':
        assert retry.run()['recipient_artifact'] is True
        assert output.read_bytes() == intended
        return
    identity = None
    if recovery in ('foreign', 'replaced-during-withdrawal'):
        replacement = output.with_suffix('.new')
        replacement.write_bytes(intended)
        replacement.chmod(0o600)
        identity = replacement.stat()
        if recovery == 'foreign':
            replacement.replace(output)
        else:
            rename = os.rename

            def replace_before_move(src, dst, **kwargs):
                if src == output.name:
                    replacement.replace(output)
                return rename(src, dst, **kwargs)

            monkeypatch.setattr(os, 'rename', replace_before_move)
    result = retry.run(pending['revocation_approval'])
    assert result['action'] == 'revoke' and result['phase'] == 'complete'
    rows = retry.snapshots()['upcloud:prod']['rows']
    assert len(rows) == 1 and next(iter(rows.values()))['revoked']
    if identity is not None:
        assert os.path.samestat(identity, output.stat())
        assert result['recipient_artifact'] is None and output.read_bytes() == intended
    else:
        assert result['recipient_artifact'] is False and not output.exists()


def test_output_collision_retains_existing_bytes_and_incomplete_operation(operation):
    prepare(operation)
    output = Path(operation.manifest['delivery']['output'])
    output.write_bytes(b'owned-by-another-operation')
    output.chmod(0o600)
    with pytest.raises(ValueError, match='output-conflict'):
        operation.run()
    assert output.read_bytes() == b'owned-by-another-operation'
    assert operation.status()['phase'] != 'complete'


def test_existing_output_refuses_before_encrypted_intent(operation):
    output = Path(operation.manifest['delivery']['output'])
    output.write_bytes(b'keep')
    output.chmod(0o600)
    with pytest.raises(ValueError, match='already-exists'):
        operation.inspect()
    assert 'device_operations' not in client_payload.read_document(operation.journal_path)


def test_source_change_after_review_refuses_mutation(operation, monkeypatch):
    review = operation.inspect()[-1]
    monkeypatch.setattr(operation.io, 'source_identity', lambda: {'DEPLOY_SOURCE_REVISION': 'c'*40, 'DEPLOYABLE_SOURCE_DIGEST': 'd'*64})
    with pytest.raises(ValueError, match='approval'):
        operation.prepare(review['approval'])
    assert 'device_operations' not in client_payload.read_document(operation.journal_path)


def test_source_change_on_resume_preserves_pending_intent(operation, monkeypatch):
    prepare(operation)
    monkeypatch.setattr(operation.io, 'source_identity', lambda: {'DEPLOY_SOURCE_REVISION': 'c'*40, 'DEPLOYABLE_SOURCE_DIGEST': 'd'*64})
    with pytest.raises(ValueError, match='source-changed'):
        operation.run()
    assert operation.status()['phase'] == 'prepared'


NEW_SOURCE = {'DEPLOY_SOURCE_REVISION': 'c'*40, 'DEPLOYABLE_SOURCE_DIGEST': 'd'*64}


def test_reviewed_source_rebind_resumes_before_runtime_adoption(operation, monkeypatch):
    prepare(operation)
    prepared = operation._journal()
    with pytest.raises(ValueError, match='source-unchanged'):
        operation.run('0'*64)
    monkeypatch.setattr(operation.io, 'source_identity', lambda: NEW_SOURCE)
    approval = operation.status()['source_rebind_approval']
    with pytest.raises(ValueError, match='source-changed'):
        operation.run()
    with pytest.raises(ValueError, match='exact-device-source-rebind-approval-required'):
        operation.run('0'*64)
    assert operation._journal() == prepared
    assert operation.run(approval)['phase'] == 'complete'
    journal = operation._journal()
    assert journal['source'] == prepared['source'] and journal['resume_source'] == NEW_SOURCE
    assert 'source_rebind_approval' not in operation.status()


def test_status_reports_stored_evidence_without_a_clean_source(operation, monkeypatch):
    prepare(operation)
    def dirty():
        raise ValueError('clean source required')
    monkeypatch.setattr(operation.io, 'source_identity', dirty)
    status = operation.status()
    assert status['phase'] == 'prepared' and 'source_rebind_approval' not in status


def test_source_rebind_refuses_after_runtime_adoption(operation, monkeypatch):
    prepare(operation)
    operation.run()
    monkeypatch.setattr(operation.io, 'source_identity', lambda: NEW_SOURCE)
    assert 'source_rebind_approval' not in operation.status()
    with pytest.raises(ValueError, match='rebind-after-runtime-adoption'):
        operation.run('0'*64)


def test_source_rebind_renews_the_revocation_intent(operation, monkeypatch):
    prepare(operation)
    operation.run()
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='33333333-3333-4333-8333-333333333333', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    prepared = revoke._journal()['revocation']
    monkeypatch.setattr(operation.io, 'source_identity', lambda: NEW_SOURCE)
    assert revoke.run(revoke.status()['source_rebind_approval'])['phase'] == 'complete'
    renewed = revoke._journal()['revocation']
    assert renewed['operation_id'] == prepared['operation_id'] and renewed['intent_sha256'] != prepared['intent_sha256']
    assert operation.io.revocations[-1] == renewed


def test_rebind_renews_a_journal_rebound_without_a_renewed_intent(operation, monkeypatch):
    prepare(operation)
    operation.run()
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='44444444-4444-4444-8444-444444444444', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    def stale(doc):
        doc['device_operations'][manifest['id']]['resume_source'] = NEW_SOURCE
        return doc, {}
    operate(revoke.journal_path, stale)
    later = {'DEPLOY_SOURCE_REVISION': 'e'*40, 'DEPLOYABLE_SOURCE_DIGEST': 'f'*64}
    monkeypatch.setattr(operation.io, 'source_identity', lambda: later)
    with pytest.raises(ValueError, match='revocation-intent-changed'):
        revoke.run()
    assert revoke.run(revoke.status()['source_rebind_approval'])['phase'] == 'complete'


def test_forged_terminal_phase_without_evidence_is_rejected(operation):
    prepare(operation)
    other = Lifecycle(dict(operation.manifest, id='22222222-2222-4222-8222-222222222222', device='other-phone'), operation.io)
    with pytest.raises(ValueError, match='resume-existing'):
        other.inspect()
    def corrupt(doc):
        doc['device_operations'][operation.manifest['id']]['phase'] = 'complete'
        return doc, {}
    operate(operation.journal_path, corrupt)
    with pytest.raises(ValueError, match='incomplete-device-operation'):
        operation.status()
    with pytest.raises(ValueError, match='incomplete-device-operation'):
        prepare(other)


def test_completed_run_rechecks_actual_runtime_and_native_access(operation):
    prepare(operation)
    operation.run()
    sealed = Path(operation.journal_path).read_bytes()
    assert operation.verify()['verified']
    operation.io.probe_state = 'unknown'
    with pytest.raises(ValueError, match='native-probe'):
        operation.run()
    assert Path(operation.journal_path).read_bytes() == sealed
    assert operation.status()['phase'] == 'complete'


def test_verification_requires_current_dns_and_tls_without_republishing(operation):
    prepare(operation)
    operation.run()
    before = operation.snapshots()
    operation.io.events.clear()
    operation.io.publisher_address = '192.0.2.12'
    with pytest.raises(ValueError, match='origin-pivot-unconfirmed'):
        operation.verify()
    operation.io.publisher_address = '127.0.0.1'
    publication = operation.io.route.plan['publication']
    origin = publication['origin']
    publication['origin'] = origin.replace(HOSTNAME, 'other.example.test')
    with pytest.raises(ssl.SSLCertVerificationError):
        operation.run()
    publication['origin'] = origin
    assert operation.verify()['verified']
    assert operation.snapshots() == before
    assert not any(event == 'route' for event, _ in operation.io.events)


@pytest.mark.parametrize('expires_during_refresh', [False, True])
def test_refresh_keeps_all_existing_links_and_expiry(operation, monkeypatch, expires_during_refresh):
    prepare(operation)
    operation.run()
    private = client_payload.read_document(operation.journal_path)['client_registry']['new-phone']['awg_private_key']
    snapshots = operation.snapshots()['upcloud:prod']['rows']
    first_token, first = next(iter(snapshots.items()))
    other = json.loads(base64.b64decode(first['document_b64']))
    other['expires'] = '2099-01-01T00:00:00Z'
    second_token = 'f'*64
    operation.io.publisher('upcloud:prod', 'publish', second_token, None, encoded(other))
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='33333333-3333-4333-8333-333333333333', action='refresh')
    manifest['delivery']['output'] = None
    refresh = Lifecycle(manifest, operation.io)
    changed = copy.deepcopy(manifest)
    changed['publishers'][0]['origin'] = 'https://other.example.test'
    with pytest.raises(ValueError, match='exact-canonical-grant'):
        Lifecycle(changed, operation.io).inspect()
    operation.io.service._publish_subscription(first_token, encoded(other))
    with pytest.raises(ValueError, match='exact-canonical-grant'):
        refresh.inspect()
    operation.io.service._publish_subscription(first_token, base64.b64decode(first['document_b64']))
    prepare(refresh)
    if expires_during_refresh:
        monkeypatch.setattr(operation.io.service, '_expiry_due', lambda _: True)
    result = refresh.run()
    assert result['phase'] == 'complete'
    assert result['grants_confirmed'] == (1 if expires_during_refresh else 2)
    assert result.get('grants_expired', 0) == int(expires_during_refresh)
    after = refresh.snapshots()['upcloud:prod']['rows']
    assert set(after) == {first_token, second_token}
    if expires_during_refresh:
        assert base64.b64decode(after[second_token]['document_b64']) == encoded(other)
    entry = client_payload.read_document(operation.journal_path)['client_registry']['new-phone']
    assert entry['token_sha256'] == first_token
    assert entry['subscription_origin'] == 'https://delivery.example:8444'
    assert entry['token_expires'] == entry['delivery_options']['expires'] == ''
    assert json.loads(base64.b64decode(after[second_token]['document_b64']))['expires'] == other['expires']
    assert entry['awg_private_key'] == private


def test_running_publisher_must_actually_deny_revoked_canary(operation, monkeypatch):
    prepare(operation)
    operation.run()
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='44444444-4444-4444-8444-444444444444', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    monkeypatch.setattr(operation.io.service, '_is_revoked', lambda token: False)
    with pytest.raises(ValueError, match='route-mismatch'):
        revoke.run()
    assert revoke.status()['phase'] != 'complete'


def test_revoke_rechecks_running_policy_after_final_native_probes(operation, monkeypatch):
    prepare(operation)
    operation.run()
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='55555555-5555-4555-8555-555555555555', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    original = operation.io.probe
    count = 0
    def change_after_probe(*args):
        nonlocal count
        result = original(*args)
        count += 1
        if count == 2:
            operation.io.service.REVOKED_FILE.write_text('')
        return result
    monkeypatch.setattr(operation.io, 'probe', change_after_probe)
    with pytest.raises(ValueError, match='final-publication'):
        revoke.run()
    assert revoke.status()['phase'] != 'complete'


def test_publisher_less_ripdpi_issue_and_refresh_deliver_only_a_private_artifact(operation):
    manifest = copy.deepcopy(operation.manifest)
    manifest['publishers'] = []
    issue = Lifecycle(manifest, operation.io)
    prepare(issue)
    result = issue.run()
    assert result['phase'] == 'complete' and result['recipient_artifact'] and result['grants_confirmed'] == 0
    artifact = json.loads(Path(manifest['delivery']['output']).read_bytes())
    assert artifact['subscription_url'] is None
    assert {item['type'] for item in artifact['profile']['outbounds']} >= {'vless', 'selector'}
    document = client_payload.read_document(issue.journal_path)
    assert document['client_registry']['new-phone']['awg_private_key'] in artifact['amneziawg_configs']['upcloud:prod']
    assert document['client_registry']['new-phone']['token_hash_prefix'] == ''
    assert 'subscription_origin' not in document['client_registry']['new-phone']
    manifest = copy.deepcopy(manifest)
    manifest.update(id='88888888-8888-4888-8888-888888888888', action='refresh')
    manifest['delivery']['output'] = str(Path(manifest['delivery']['output']).with_name('refreshed.json'))
    refresh = Lifecycle(manifest, operation.io)
    prepare(refresh)
    refreshed = refresh.run()
    assert refreshed['phase'] == 'complete'
    assert json.loads(Path(manifest['delivery']['output']).read_bytes()) == artifact
    manifest.update(id='99999999-9999-4999-8999-999999999999', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    revoked = revoke.run()
    assert revoked['phase'] == 'complete'
    final = client_payload.read_document(revoke.journal_path)
    assert all(row['name'] != 'new-phone' for item in final['amneziawg_secrets']['instances'] for row in item['peers'])


@pytest.mark.parametrize('engine', ['naive', 'amneziawg'])
def test_native_only_issue_refresh_and_revoke_have_usable_private_artifacts(operation, monkeypatch, engine):
    import device_lifecycle_probe
    settings = client_payload.context('device-full-tailnet')
    settings['vpn'] = {name: False for name in settings['vpn']}
    settings['vpn']['enable_' + engine] = True
    for module in (client_payload, device_lifecycle_credentials, device_lifecycle_probe):
        monkeypatch.setattr(module, 'context', lambda _: copy.deepcopy(settings))
    def add_naive(doc):
        doc['naive_secrets'] = {'server_name': 'native.example', 'clients': []}
        return doc, {}
    operate(operation.journal_path, add_naive)
    manifest = copy.deepcopy(operation.manifest)
    manifest['publishers'] = []
    manifest['delivery'].update(format='native', awg_host='')
    issue = Lifecycle(manifest, operation.io)
    prepare(issue)
    assert issue.run()['phase'] == 'complete'
    artifact = json.loads(Path(manifest['delivery']['output']).read_bytes())
    assert artifact['subscription_url'] is None and artifact['profile'] is None
    if engine == 'naive':
        assert artifact['naive_uris']['upcloud:prod'].startswith('naive+https://new-phone:')
    else:
        config = artifact['amneziawg_configs']['upcloud:prod']
        assert '<CLIENT_PRIVATE_KEY>' not in config and '[Interface]' in config and '[Peer]' in config
        assert client_payload.read_document(issue.journal_path)['client_registry']['new-phone']['awg_private_key'] in config
    original = client_payload.read_document(issue.journal_path)
    identity = original['client_registry']['new-phone']['last_payload_identity']
    manifest = copy.deepcopy(manifest)
    manifest.update(id='66666666-6666-4666-8666-666666666666', action='refresh')
    manifest['delivery']['output'] = str(Path(manifest['delivery']['output']).with_name('refreshed.json'))
    refresh = Lifecycle(manifest, operation.io)
    prepare(refresh)
    assert refresh.run()['phase'] == 'complete'
    assert json.loads(Path(manifest['delivery']['output']).read_bytes()) == artifact
    assert client_payload.read_document(issue.journal_path)['client_registry']['new-phone']['last_payload_identity'] == identity
    manifest.update(id='77777777-7777-4777-8777-777777777777', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    assert revoke.run()['phase'] == 'complete'
    final = client_payload.read_document(issue.journal_path)
    assert final['naive_secrets']['clients'] == []
    assert all(row['name'] != 'new-phone' for item in final['amneziawg_secrets']['instances'] for row in item['peers'])


@pytest.mark.parametrize('full', [False, True], ids=['single-grant', 'full-publisher'])
def test_revocation_cleanup_lost_ack_does_not_leak_probe_documents(operation, monkeypatch, full):
    prepare(operation)
    operation.run()
    host = 'upcloud:prod'
    if full:
        row, = operation.snapshots()[host]['rows'].values()
        remaining = 2 * 1024 * 1024 - len(base64.b64decode(row['document_b64']))
        other = encoded({'schema_version': 1, 'client': 'other', 'expires': '',
                         'payload_b64': base64.b64encode(b'{}').decode()})
        for index in range(255):
            size = remaining // (255 - index)
            operation.io.service._publish_subscription(f'{index:064x}', other.ljust(size))
            remaining -= size
    before = operation.snapshots()[host]['rows']
    assert len(before) == (256 if full else 1)
    route = operation.io.route

    def publish_probe(alias, action, token_hash, expected, document, *, cleanup=False):
        result = original(alias, action, token_hash, expected, document)
        if not cleanup:
            operation.io.service._migration_snapshot()
        return result

    monkeypatch.setattr(route, 'publisher', publish_probe)
    monkeypatch.setattr(operation.io, 'verify_routes', lambda host: route.verify_routes())
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='88888888-8888-4888-8888-888888888888', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    original = operation.io.publisher
    first = True
    def lose_cleanup(*args, **kwargs):
        nonlocal first
        result = original(*args, **kwargs)
        if len(args) == 5 and args[1] == 'publish' and args[4] is None and first:
            first = False
            raise OSError('cleanup acknowledgement lost')
        return result
    monkeypatch.setattr(operation.io, 'publisher', lose_cleanup)
    with pytest.raises(OSError):
        revoke.run()
    assert revoke.run()['phase'] == 'complete'
    after = revoke.snapshots()[host]['rows']
    assert after.keys() == before.keys()
    assert sum(row['revoked'] for row in after.values()) == 1
    assert 'canaries' not in revoke._journal()


def test_grant_only_revoke_reconciles_every_node_and_resumes_actual_tls_denial(operation):
    prepare(operation)
    operation.run()
    artifact = json.loads(Path(operation.manifest['delivery']['output']).read_bytes())
    token = artifact['subscription_url'].rsplit('/', 1)[1]
    def remove_authority(document):
        result = device_lifecycle_credentials.revoke({'node': document}, operation.name)['node']
        del result['client_registry'][operation.name]
        return result, {}
    operate(operation.journal_path, remove_authority)
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(id='dddddddd-dddd-4ddd-8ddd-dddddddddddd', action='revoke', delivery=None)
    second_authority(manifest)
    revoke = Lifecycle(manifest, operation.io)
    assert not any(revoke.inspect()[-1]['nodes'].values())
    assert revoke.inspect()[-1]['grants'] == {'upcloud:prod': 1}
    prepare(revoke)
    assert revoke._journal()['profiles'] == {}
    operation.io.events.clear()
    operation.io.fail_runtime = True
    with pytest.raises(OSError, match='acknowledgement'):
        revoke.run()
    assert revoke.status()['phase'] != 'complete'
    result = revoke.run()
    assert result['phase'] == 'complete' and result['native_credential_profiles'] == 0
    assert result['nodes_adopted'] == 2 and result['grants_confirmed'] == 1
    assert {host for event, host in operation.io.events if event == 'adopt'} == {'upcloud:prod', 'upcloud:secondary'}
    assert {host for event, host in operation.io.events if event == 'verify'} == {'upcloud:prod', 'upcloud:secondary'}
    operation.io.read_route('upcloud:prod', token, b'', revoked=True)
    assert revoke.run() == result


def test_revoke_requires_device_authority_or_an_exact_published_grant(operation):
    manifest = copy.deepcopy(operation.manifest)
    manifest.update(action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    with pytest.raises(ValueError, match='device-not-found'):
        revoke.inspect()
    assert 'device_operations' not in client_payload.read_document(operation.journal_path)


def test_real_device_may_share_internal_canary_client_name(operation):
    manifest = copy.deepcopy(operation.manifest)
    manifest['device'] = 'device-revocation-check'
    issue = Lifecycle(manifest, operation.io)
    prepare(issue)
    issue.run()
    manifest.update(id='eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee', action='revoke', delivery=None)
    revoke = Lifecycle(manifest, operation.io)
    prepare(revoke)
    from hashlib import sha256
    canary = revoke._journal()['canaries']['upcloud:prod']
    token_hash = sha256(canary['token'].encode()).hexdigest()
    altered = json.loads(base64.b64decode(canary['document_b64']))
    altered['payload_b64'] = base64.b64encode(encoded({'foreign': True})).decode()
    raw = encoded(altered)
    operation.io.publisher('upcloud:prod', 'publish', token_hash, None, raw)
    with pytest.raises(ValueError, match='new-device-grant'):
        revoke._fence(revoke._journal())
    operation.io.publisher('upcloud:prod', 'publish', token_hash, sha256(raw).hexdigest(), None)
    assert revoke.run()['phase'] == 'complete'
    rows = revoke.snapshots()['upcloud:prod']['rows']
    assert len(rows) == 1 and all(row['revoked'] for row in rows.values())
    assert revoke.run()['phase'] == 'complete'
