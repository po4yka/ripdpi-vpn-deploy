from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / 'ansible/roles/runtime-release/files/device_identity_ledger.py'
DIGESTS = ROOT / 'scripts/device_identity_digests.py'
PREFLIGHT = 'tasks/revoked-identity-preflight.yml'


def document(*devices, retired=(), rotated=False, status='revoked'):
    suffix = '-rotated' if rotated else ''
    registry = {name: {'status': 'active', 'issued_at': '2026-11-01T10:00:00Z'} for name in devices}
    registry.update({name: {'status': status, 'issued_at': '2026-11-01T10:00:00Z'} for name in retired})
    return {'xray': {'clients': [{'name': name, 'uuid': name + '-UUID' + suffix, 'short_id': 'aa'} for name in devices]},
            'hysteria': {'clients': [{'name': name, 'password': name + '-hy' + suffix} for name in devices]},
            'naive_secrets': {'clients': [{'name': name, 'password': name + '-naive' + suffix} for name in devices]},
            'amneziawg_secrets': {'instances': [{'peers': [{'name': name, 'public_key': name + '-awg' + suffix}
                                                           for name in devices]}]},
            'snell_secrets': {'variants': [{'users': [{'name': name, 'userkey': name + '-snell' + suffix}
                                                      for name in devices]}]},
            'client_registry': registry}


def digested(value):
    done = subprocess.run([sys.executable, str(DIGESTS)], input=json.dumps(value), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture
def node(tmp_path):
    ledger, deny = tmp_path / 'state/device-identities.json', tmp_path / 'revoked'

    def deploy(value, *, tokens=(), check=False):
        request = {**digested(value), 'denied_tokens': list(tokens), 'denied_file': str(deny), 'check': check}
        return subprocess.run([sys.executable, '-Es', str(LEDGER), str(ledger)], input=json.dumps(request),
                              capture_output=True, text=True)
    return deploy, ledger, deny


def refused(result, category):
    assert result.returncode == 1 and result.stdout == ''
    assert result.stderr == 'device-identity-refused:' + category + '\n'


def test_digests_cover_every_transport_and_hold_no_credential():
    result = digested(document('phone', retired=['laptop']))
    (items,), (issued,), (retired,) = (list(result[key].values()) for key in ('admitted', 'issued', 'retired'))
    assert len(items) == 5 and issued == retired == 1793527200
    assert 'phone' not in json.dumps(result) and 'laptop' not in json.dumps(result)


@pytest.mark.parametrize('section', ['xray', 'hysteria', 'naive_secrets', 'amneziawg_secrets', 'snell_secrets'])
@pytest.mark.parametrize('status', ['revoked', 'burned'])
def test_document_older_than_a_revocation_is_refused_for_each_transport(node, section, status):
    deploy, ledger, _deny = node
    assert deploy(document('phone', 'laptop')).returncode == 0
    assert deploy(document('phone', retired=['laptop'], status=status)).returncode == 0
    accepted = ledger.read_bytes()
    older = {section: document('phone', 'laptop')[section]}
    refused(deploy(older), 'revoked-identity-readmitted')
    refused(deploy(older, check=True), 'revoked-identity-readmitted')
    assert ledger.read_bytes() == accepted


def test_first_run_remembers_a_device_that_was_revoked_before_the_ledger_existed(node):
    deploy, _ledger, _deny = node
    assert deploy(document('phone', retired=['laptop'])).returncode == 0
    refused(deploy(document('phone', 'laptop')), 'revoked-identity-readmitted')


@pytest.mark.parametrize('issued', ['2026-10-01T10:00:00Z', '2026-11-01', None])
def test_revoked_device_is_refused_for_every_earlier_issue_time(node, issued):
    deploy, _ledger, _deny = node
    assert deploy(document('phone', retired=['laptop'])).returncode == 0
    older = document('phone', 'laptop', rotated=True)
    if issued is None:
        older['client_registry'].pop('laptop')
    else:
        older['client_registry']['laptop']['issued_at'] = issued
    refused(deploy(older), 'revoked-identity-readmitted')


def test_revocation_does_not_retire_what_an_earlier_deploy_removed(node):
    deploy, _ledger, _deny = node
    before = document('phone', 'tablet')
    assert deploy(before).returncode == 0
    reduced = {key: value for key, value in before.items() if key != 'snell_secrets'}
    assert deploy(reduced).returncode == 0
    without = {key: value for key, value in document('phone', retired=['tablet']).items() if key != 'snell_secrets'}
    assert deploy(without).returncode == 0
    returned = document('phone', retired=['tablet'])
    assert deploy(returned).returncode == 0
    refused(deploy(before), 'revoked-identity-readmitted')


def test_planned_rotation_can_return_to_the_previous_generation(node):
    deploy, _ledger, _deny = node
    assert deploy(document('phone')).returncode == 0
    assert deploy(document('phone', rotated=True)).returncode == 0
    assert deploy(document('phone')).returncode == 0


def test_returning_device_needs_a_new_identity(node):
    deploy, _ledger, _deny = node
    assert deploy(document('phone')).returncode == 0
    assert deploy(document(retired=['phone'])).returncode == 0
    returning = document('phone', rotated=True)
    refused(deploy(returning), 'revoked-identity-readmitted')
    returning['client_registry']['phone']['issued_at'] = '2026-12-01T10:00:00Z'
    assert deploy(returning).returncode == 0


def test_old_document_cannot_retire_a_device_that_returned(node):
    deploy, ledger, _deny = node
    retired, returned = document('phone', retired=['laptop']), document('phone', 'laptop', rotated=True)
    returned['client_registry']['laptop']['issued_at'] = '2026-12-01T10:00:00Z'
    assert [deploy(value).returncode for value in (document('phone', 'laptop'), retired, returned)] == [0, 0, 0]
    accepted = ledger.read_bytes()
    refused(deploy(retired), 'returned-device-retired-again')
    assert ledger.read_bytes() == accepted
    assert deploy(returned).returncode == 0
    again = document('phone', retired=['laptop'])
    again['client_registry']['laptop']['issued_at'] = '2026-12-01T10:00:00Z'
    assert deploy(again).returncode == 0
    refused(deploy(returned), 'revoked-identity-readmitted')


def test_device_can_be_revoked_after_a_reversed_rotation(node):
    deploy, _ledger, _deny = node
    before, rotated = document('phone', 'laptop'), document('phone', 'laptop', rotated=True)
    for name in ('phone', 'laptop'):
        rotated['client_registry'][name]['issued_at'] = '2026-12-01T10:00:00Z'
    assert [deploy(value).returncode for value in (before, rotated, before)] == [0, 0, 0]
    assert deploy(document('phone', retired=['laptop'])).returncode == 0
    for older in (before, rotated):
        refused(deploy(older), 'revoked-identity-readmitted')


@pytest.mark.parametrize('issued_at', [None, '', 'unknown'])
def test_revoked_entry_without_a_time_cannot_retire_a_returned_device(node, issued_at):
    deploy, _ledger, _deny = node
    retired, returned = document('phone', retired=['laptop']), document('phone', 'laptop', rotated=True)
    retired['client_registry']['laptop']['issued_at'] = issued_at
    returned['client_registry']['laptop']['issued_at'] = '2026-12-01T10:00:00Z'
    assert [deploy(value).returncode for value in (retired, returned)] == [0, 0]
    refused(deploy(retired), 'returned-device-retired-again')
    assert deploy(returned).returncode == 0


def test_shared_value_of_a_remaining_device_stays_admitted(node):
    deploy, _ledger, _deny = node
    both, one = document('phone', 'laptop'), document('phone', retired=['laptop'])
    for value in (both, one):
        value['hysteria']['clients'] = [{'name': row['name'], 'password': 'shared'} for row in value['hysteria']['clients']]
    assert [deploy(value).returncode for value in (both, one, one)] == [0, 0, 0]


def test_revoked_token_cannot_leave_the_deny_list(node):
    deploy, ledger, deny = node
    deny.write_text('# Managed by Ansible\n' + 'a' * 64 + '\n' + 'B' * 64 + '\n')
    deny.chmod(0o600)
    refused(deploy(document('phone'), tokens=['a' * 64]), 'revoked-token-readmitted')
    assert not ledger.exists()
    assert deploy(document('phone'), tokens=['a' * 64, 'b' * 64, 'c' * 64]).returncode == 0


def test_malformed_line_on_the_node_does_not_block_its_repair(node):
    deploy, _ledger, deny = node
    deny.write_text('raw-token -\n' + 'a' * 64 + '\n')
    deny.chmod(0o600)
    refused(deploy(document('phone')), 'revoked-token-readmitted')
    assert deploy(document('phone'), tokens=['a' * 64]).returncode == 0


def test_check_mode_writes_nothing_and_an_unchanged_run_reports_no_change(node):
    deploy, ledger, _deny = node
    assert json.loads(deploy(document('phone'), check=True).stdout) == {'changed': True}
    assert not ledger.exists()
    assert json.loads(deploy(document('phone')).stdout) == {'changed': True}
    assert json.loads(deploy(document('phone')).stdout) == {'changed': False}
    assert ledger.stat().st_mode & 0o777 == 0o600
    assert [path.name for path in ledger.parent.iterdir()] == [ledger.name]


@pytest.mark.parametrize('damage', ['link', 'mode', 'shape', 'syntax'])
def test_damaged_ledger_refuses_instead_of_starting_again(node, damage):
    deploy, ledger, _deny = node
    assert deploy(document('phone')).returncode == 0
    if damage == 'link':
        ledger.rename(ledger.with_name('other'))
        ledger.symlink_to('other')
    elif damage == 'mode':
        ledger.chmod(0o644)
    else:
        ledger.write_text('{"schema": 1}' if damage == 'shape' else '{')
    result = deploy(document('phone'))
    assert result.returncode == 1 and result.stderr.startswith('device-identity-refused:identity-')


def test_site_refuses_the_document_before_the_first_role():
    play = yaml.safe_load((ROOT / 'ansible/playbooks/site.yml').read_text())[0]
    tasks = [task for task in play['pre_tasks'] if task.get('ansible.builtin.import_tasks') == PREFLIGHT]
    assert len(tasks) == 1 and tasks[0]['tags'] == ['always'] and 'when' not in tasks[0]


@pytest.mark.skipif(shutil.which('ansible-playbook') is None, reason='ansible-playbook is required')
def test_ansible_preflight_records_then_refuses(tmp_path):
    playbooks = tmp_path / 'ansible/playbooks'
    playbooks.mkdir(parents=True)
    (tmp_path / 'scripts').symlink_to(ROOT / 'scripts')
    (tmp_path / 'ansible/roles').symlink_to(ROOT / 'ansible/roles')
    (tmp_path / 'ansible.cfg').write_text('[defaults]\n')
    (playbooks / 'tasks').symlink_to(ROOT / 'ansible/playbooks/tasks')
    (playbooks / 'play.yml').write_text(yaml.safe_dump([{
        'hosts': 'localhost', 'connection': 'local', 'gather_facts': False,
        'vars': {'device_identity_ledger_path': str(tmp_path / 'ledger.json'),
                 'subscription': {'revoked_tokens': [], 'revoked_file': str(tmp_path / 'revoked')}},
        'tasks': [{'ansible.builtin.import_tasks': PREFLIGHT}]}]))

    def run(value):
        (tmp_path / 'document.json').write_text(json.dumps(value))
        return subprocess.run(['ansible-playbook', '-i', 'localhost,', str(playbooks / 'play.yml'),
                               '-e', '@' + str(tmp_path / 'document.json')], capture_output=True, text=True,
                              env={**os.environ, 'ANSIBLE_CONFIG': str(tmp_path / 'ansible.cfg'), 'ANSIBLE_LOCAL_TEMP': str(tmp_path / 'tmp')})
    first = run(document('phone', retired=['laptop']))
    assert first.returncode == 0, first.stdout + first.stderr
    assert 'phone' not in (tmp_path / 'ledger.json').read_text()
    broken = run({'xray': {'clients': 7}})
    assert broken.returncode != 0 and 'device-identity-refused:identity-input-invalid' in broken.stdout
    second = run(document('phone', 'laptop'))
    assert second.returncode != 0
    assert 'device-identity-refused:revoked-identity-readmitted' in second.stdout
    assert 'laptop' not in second.stdout + second.stderr
