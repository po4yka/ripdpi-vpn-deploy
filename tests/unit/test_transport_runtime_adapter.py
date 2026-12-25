"""The actual consumer adapter preserves enable/active state and rejects missing authentication."""
import base64
from contextlib import contextmanager, nullcontext
import errno
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / 'ansible/roles/runtime-release/files'
sys.path.insert(0, str(LIBRARY))
import transport_runtime_transaction as core
spec = importlib.util.spec_from_file_location('runtime_acceptance_adapter_test', LIBRARY / 'transport_runtime_accept.py')
accept = importlib.util.module_from_spec(spec)
spec.loader.exec_module(accept)


@pytest.fixture
def consumer_bootstrap(request):
    import yaml
    from jinja2 import DictLoader
    from scripts.template_render import template_environment

    role = ROOT/'ansible/roles/transport-egress'
    defaults = yaml.safe_load((role/'defaults/main.yml').read_text())
    tasks = yaml.safe_load((role/'tasks/runtime-acceptance.yml').read_text())
    command = next(task['ansible.builtin.command'] for task in tasks if 'register' in task)
    environment = template_environment(DictLoader({'bootstrap.py.j2': command['argv'][3]}))
    def lookup(plugin, path, **kwargs):
        source = Path(path).read_text()
        return source + ('\n#' + 'x' * 131072 + '\n' if Path(path).name == 'transport_runtime_validate.py' else '')
    environment.globals['lookup'] = lookup
    watchdog = getattr(request, 'param', {'reality_probe_expected_status': 200})
    status = yaml.safe_load(environment.from_string(defaults['transport_runtime_probe_expected_status']).render(
        watchdog_secrets=watchdog))
    variables = {'role_path': str(role), 'transport_egress_libexec_dir': str(LIBRARY),
        'transport_runtime_candidates': [], 'transport_runtime_frontend_clients': {},
        'transport_runtime_probe_url': 'https://canary.example.test',
        'transport_runtime_probe_expected_status': status, 'transport_runtime_timeout_seconds': 10}
    program = environment.get_template('bootstrap.py.j2').render(**variables)
    expression = environment.compile_expression(command['stdin'].strip()[2:-2])
    envelope = json.loads(expression(**variables))
    return program, envelope


@pytest.mark.parametrize('consumer_bootstrap,expected', [
    ({}, 204), ({'reality_probe_expected_status': 200}, 200),
    ({'reality_probe_expected_status': 204}, 204),
], indirect=['consumer_bootstrap'])
def test_consumer_probe_inherits_configured_canary_status(consumer_bootstrap, expected):
    _program, envelope = consumer_bootstrap
    assert envelope['request']['expected_status'] == expected


@pytest.mark.parametrize('damage', ['none', 'changed-source', 'changed-semantic-source', 'missing-semantic-source', 'extra-source'])
def test_consumer_bootstrap_streams_large_sources_and_checks_pinned_bytes(consumer_bootstrap, damage):
    import subprocess

    program, envelope = consumer_bootstrap
    assert len(program.encode()) < 131072
    assert sum(len(source.encode()) for source in envelope['sources'].values()) > 131072
    assert envelope['request'] == {'candidates': [], 'clients': {}, 'probe_url': 'https://canary.example.test',
        'asset_dir': None, 'expected_status': 200, 'timeout': 10, 'revocation': None}
    envelope['request'] = {'private-marker': 'must-not-be-logged'}
    if damage == 'changed-source': envelope['sources']['transport_runtime_validate'] += '\nraise SystemExit(99)\n'
    elif damage == 'changed-semantic-source': envelope['sources']['transport_semantics'] += '\nraise SystemExit(99)\n'
    elif damage == 'missing-semantic-source': del envelope['sources']['transport_semantics']
    elif damage == 'extra-source': envelope['sources']['untrusted'] = 'raise SystemExit(99)'
    result = subprocess.run([sys.executable, '-Es', '-c', program, '--apply', '--check'],
        input=json.dumps(envelope), text=True, capture_output=True, timeout=10)
    category = ('input-invalid' if os.geteuid() == 0 else 'root-required') if damage == 'none' else 'validation-refused'
    assert result.returncode == 1 and result.stdout == ''
    assert 'transport-runtime-refused:' + category in result.stderr
    assert 'must-not-be-logged' not in result.stderr and 'untrusted' not in result.stderr


@pytest.mark.parametrize('ambient_module', [False, True])
def test_consumer_bootstrap_projects_native_acme_without_ambient_imports(consumer_bootstrap, tmp_path, ambient_module):
    import subprocess

    program, envelope = consumer_bootstrap
    envelope['request'] = {'private-marker': 'must-not-be-logged'}
    if ambient_module:
        (tmp_path / 'transport_semantics.py').write_text("raise RuntimeError('ambient-module-loaded')\n")
    harness = f'''import json, sys
from pathlib import Path
from cryptography import x509
try:
    exec(compile({program!r}, 'consumer-bootstrap', 'exec'))
except SystemExit as error:
    assert error.code == 1
document = {{'acme': {{'domains': ['h2.example.test'], 'email': 'operator@example.test',
    'ca': 'letsencrypt', 'dir': '/var/lib/hysteria/acme', 'type': 'http', 'http': {{'altPort': 80}}}}}}
name = sys.modules['transport_runtime_validate'].project_hysteria_tls(document, Path.cwd(), None, None)
certificate = x509.load_pem_x509_certificate(Path('server.fullchain.pem').read_bytes())
names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
print(json.dumps({{'name': name, 'certificate_names': names, 'native_acme_projected': 'acme' not in document}}))
'''
    result = subprocess.run([sys.executable, '-Es', '-c', harness, '--apply', '--check'],
        input=json.dumps(envelope), text=True, capture_output=True, cwd=tmp_path, timeout=15)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {'name': 'h2.example.test',
        'certificate_names': ['h2.example.test'], 'native_acme_projected': True}
    assert 'must-not-be-logged' not in result.stderr


@pytest.fixture
def tmp_path(private_authority_path):
    return private_authority_path


def state(active='inactive', enabled='disabled', loaded='loaded'):
    return {'LoadState': loaded, 'ActiveState': active, 'UnitFileState': enabled,
            'MainPID': '10' if active == 'active' else '0'}


@pytest.mark.parametrize('active,enabled,after_enable,changed,refused', [
    ('active', 'enabled', 'enabled', False, False),
    ('inactive', 'enabled', 'enabled', True, False),
    ('active', 'disabled', 'enabled', True, False),
    ('active', 'static', 'enabled', True, False),
    ('inactive', 'static', 'static', True, True),
])
def test_controller_requires_persistent_boot_enablement(
        tmp_path, monkeypatch, active, enabled, after_enable, changed, refused):
    directory = tmp_path / 'etc/systemd/system'
    directory.mkdir(parents=True)
    (directory / 'hysteria-server.service').write_text('[Service]\nExecStart=/owned/hysteria\n')
    monkeypatch.setattr(accept, 'Path', lambda path: tmp_path / str(path).lstrip('/'))
    actual = state(active, enabled)
    calls = []

    def run(argv, _timeout):
        calls.append(argv)
        if argv[1] == 'enable':
            actual['UnitFileState'] = after_enable
        elif argv[1] == 'restart':
            actual['ActiveState'] = 'active'
        return b''

    monkeypatch.setattr(accept, 'run', run)
    monkeypatch.setattr(accept, 'fields', lambda _unit: actual.copy())
    adapter = accept.Adapter([], 'http://owned.example/', 204, 10,
                             {'xray': 'probe', 'hysteria': 'probe'})
    if refused:
        with pytest.raises(core.Refusal, match='unit-enable-unconfirmed'):
            adapter.ensure()
        assert not any(argv[1] == 'restart' for argv in calls)
    else:
        result = adapter.ensure()
        assert result is changed
        assert actual['ActiveState'] == 'active'
        assert actual['UnitFileState'] == 'enabled'
        if changed:
            assert ['/usr/bin/systemctl', 'enable', accept.CONTROLLER] in calls
            assert ['/usr/bin/systemctl', 'restart', accept.CONTROLLER] in calls
        else:
            assert not calls
    assert not any(argv[-1] in accept.UNITS for argv in calls)


@pytest.mark.parametrize('controller_active', [True, False])
@pytest.mark.parametrize('controller_enablement', ['disabled', 'static'])
def test_restore_preserves_boot_authority_and_exact_frontend_activity(monkeypatch, controller_active, controller_enablement):
    wanted = {accept.CONTROLLER: state('active' if controller_active else 'inactive', controller_enablement),
              accept.UNITS[0]: state('active', 'enabled'), accept.UNITS[1]: state()}
    actual = {unit: state(enabled='enabled') for unit in wanted}
    calls = []
    def run(argv, _timeout):
        calls.append(argv)
        if argv[1] != 'daemon-reload':
            action, unit = argv[1:]
            if action in {'enable', 'disable'}:
                actual[unit]['UnitFileState'] = (controller_enablement if unit == accept.CONTROLLER and action == 'disable' else action + 'd')
            elif action in {'start', 'stop'}:
                actual[unit]['ActiveState'] = 'active' if action == 'start' else 'inactive'
        return b''
    monkeypatch.setattr(accept, 'run', run)
    monkeypatch.setattr(accept, 'fields', lambda unit, **_options: actual[unit])
    adapter = accept.Adapter([], 'http://owned.example/', 204, 10, {'xray':'probe', 'hysteria':'probe'})
    def generation_ready(_deadline):
        for unit in accept.UNITS:
            actual[unit]['ActiveState'] = wanted[unit]['ActiveState']
    monkeypatch.setattr(adapter, 'generation_ready', generation_ready)
    adapter.restore(wanted)
    if controller_active:
        assert not any(argv[1] in {'start', 'stop'} and argv[2] in accept.UNITS for argv in calls)
    assert actual[accept.CONTROLLER]['UnitFileState'] == controller_enablement
    assert actual[accept.CONTROLLER]['ActiveState'] == wanted[accept.CONTROLLER]['ActiveState']
    assert actual[accept.UNITS[0]]['ActiveState'] == 'active'
    assert actual[accept.UNITS[1]]['ActiveState'] == 'inactive'
    assert ['/usr/bin/systemctl', 'disable', accept.CONTROLLER] in calls


def test_xray_missing_probe_credentials_refuse_before_native_execution(monkeypatch):
    document = {'inbounds': [{'protocol':'vless', 'port':10085, 'tag':'vless-xhttp',
                 'settings':{'clients':[{'email':'recipient-xhttp','id':'synthetic'}]},
                 'streamSettings':{'network':'xhttp','xhttpSettings':{'path':'/owned'}}}]}
    candidates = [{'path':'/etc/systemd/system/xray.service', 'data':base64.b64encode(
        b'Environment=XRAY_LOCATION_ASSET=/owned/assets\nExecStart=/owned/xray run -config /etc/xray/config.json').decode()},
        {'path':'/etc/xray/config.json', 'data':base64.b64encode(json.dumps(document).encode()).decode()}]
    monkeypatch.setattr(accept, 'run', lambda *_args, **_kwargs: pytest.fail('native command before credential admission'))
    adapter = accept.Adapter(candidates, 'http://owned.example/', 204, 10, {'xray':'probe', 'hysteria':'probe'})
    with pytest.raises(RuntimeError, match='frontend-credentials-empty'):
        adapter.validate()


@pytest.mark.parametrize('directory', ['/etc/hysteria', '/etc/hysteria/profile'])
@pytest.mark.parametrize('credential', ['selected', 'missing', 'duplicate', 'relative', 'unselected'])
def test_ech_admission_uses_exact_staged_unit_credential(monkeypatch, directory, credential):
    import transport_runtime_validate as native
    import yaml
    config = directory + '/config.yaml'
    key = directory + '/ech.key'
    source = {'selected': key, 'missing': None, 'duplicate': key,
              'relative': 'ech.key', 'unselected': '/etc/foreign/ech.key'}[credential]
    unit = 'ExecStart=/owned/hysteria server -c ' + config + '\n'
    if source is not None:
        unit += 'LoadCredential=hysteria-ech:' + source + '\n'
        if credential == 'duplicate':
            unit += 'LoadCredential=hysteria-ech:' + source + '\n'
    document = {'tls': {'cert': directory + '/cert.pem', 'key': directory + '/tls.key'},
                'ech': {'keyPath': '/run/credentials/hysteria-server.service/hysteria-ech'}}
    monkeypatch.setattr(accept, 'gateway_units', lambda: ['ripdpi-transport-direct.service'])
    contents = {'/etc/systemd/system/ripdpi-transport-direct.service':
                    b'ExecStart=/selected/xray run -config %d/config.json\n',
                '/etc/systemd/system/hysteria-server.service': unit.encode(),
                config: yaml.safe_dump(document).encode(), key: b'selected-private-authority',
                directory + '/cert.pem': b'certificate', directory + '/tls.key': b'tls-key'}
    candidates = [{'path': path, 'data': base64.b64encode(raw).decode()} for path, raw in contents.items()]
    observed = []
    monkeypatch.setattr(native, 'validate_hysteria', lambda *args, **kwargs: observed.append((args, kwargs)))
    adapter = accept.Adapter(candidates, 'http://owned.example/', 204, 10,
                             {'xray': 'probe', 'hysteria': 'probe', 'hysteria_sni': 'private.example'})
    if credential == 'selected':
        adapter.validate()
        assert len(observed) == 1
        assert observed[0][0][4] == unit
        assert observed[0][1]['tls_server_name'] == 'private.example'
        assert observed[0][1]['ech_key'] == contents[key]
        assert observed[0][1]['gateway_binary'] == '/selected/xray'
    else:
        reason = 'candidate-incomplete' if credential == 'unselected' else 'unit-credential-invalid'
        with pytest.raises(accept.Refusal, match=reason):
            adapter.validate()
        assert not observed


def test_full_retirement_cannot_report_readiness_with_running_process(monkeypatch):
    adapter = accept.Adapter([], 'http://owned.example/', 204, 10, {'xray':'probe', 'hysteria':'probe'})
    monkeypatch.setattr(adapter, 'frontends', lambda: [])
    monkeypatch.setattr(accept, 'fields', lambda _unit, **_options: state('active'))
    with pytest.raises(accept.Refusal, match='retirement-unconfirmed'):
        adapter.ready()


def test_failed_restore_is_not_reported_complete(monkeypatch):
    wanted = {unit:state() for unit in (accept.CONTROLLER,*accept.UNITS)}
    monkeypatch.setattr(accept, 'run', lambda *_args: b'')
    monkeypatch.setattr(accept, 'fields', lambda _unit, **_options: state(enabled='enabled'))
    adapter = accept.Adapter([], 'http://owned.example/', 204, 10, {'xray':'probe', 'hysteria':'probe'})
    with pytest.raises(accept.Refusal, match='unit-restoration-unconfirmed'):
        adapter.restore(wanted)


def parameters(name, *, timeout=10, expected=204):
    return {'probe_url': 'https://' + name + '.example/canary', 'expected_status': expected,
            'timeout': timeout, 'clients': {'xray': name, 'hysteria': name + '-h'}, 'asset_dir': None}


@pytest.fixture
def parameter_area(tmp_path, monkeypatch):
    import os
    root = tmp_path.resolve()
    root.chmod(0o755)
    state_root = root / 'state'
    actual = state_root / 'parameters.json'
    monkeypatch.setattr(accept, 'STATE', state_root)
    monkeypatch.setattr(accept, 'PARAMETERS', actual)
    return root, state_root, actual, os.getuid(), os.getgid()


@pytest.mark.parametrize('baseline,interrupted', [
    ('static', False), ('static', True), ('absent', False), ('enabled', False),
])
def test_controller_publication_restores_boot_links_with_exact_unit_authority(
        parameter_area, monkeypatch, baseline, interrupted):
    root, state_root, _parameters_path, uid, gid = parameter_area
    directory = root / 'units'
    directory.mkdir(mode=0o755)
    controller = directory / accept.CONTROLLER
    link = directory / 'multi-user.target.wants' / accept.CONTROLLER
    link.parent.mkdir(mode=0o755)
    legacy = b'[Service]\nExecStart=/owned/controller\n'
    desired = legacy + b'\n[Install]\nWantedBy=multi-user.target\n'
    if baseline != 'absent':
        controller.write_bytes(legacy)
        controller.chmod(0o644)
    frontend = directory / accept.UNITS[0]
    frontend.write_text('ExecStart=/owned/xray run -config /owned/config.json\n')
    frontend.chmod(0o644)
    original_path = Path
    monkeypatch.setattr(accept, 'Path', lambda raw:
        directory if str(raw) == '/etc/systemd/system' else original_path(raw))
    monkeypatch.setattr(accept, 'read_parameters', lambda: parameters('boot'))
    monkeypatch.setattr(accept.os.path, 'samefile', lambda *_args: True)
    running = {unit: baseline != 'absent' and unit != accept.UNITS[1]
               for unit in (accept.CONTROLLER, *accept.UNITS)}

    def fields(unit, **_options):
        path = directory / unit
        if not path.exists():
            return state(enabled='', loaded='not-found')
        enabled = ('enabled' if link.is_symlink() else
                   'disabled' if b'[Install]' in path.read_bytes() else 'static')
        return state('active' if running[unit] else 'inactive',
                     enabled if unit == accept.CONTROLLER else 'disabled')

    def run(argv, _timeout):
        if argv[0] != '/usr/bin/systemctl' or argv[1] == 'daemon-reload':
            return b''
        action, unit = argv[1:]
        if action == 'enable' and unit == accept.CONTROLLER:
            if b'[Install]' in controller.read_bytes() and not link.is_symlink():
                link.symlink_to(controller)
        elif action == 'disable' and unit == accept.CONTROLLER:
            link.unlink(missing_ok=True)
        elif action in {'stop', 'start', 'restart'}:
            running[unit] = action != 'stop'
            if unit == accept.CONTROLLER and action != 'stop':
                running[accept.UNITS[0]] = True
        return b''

    reject = False

    def probe(*_args, **_options):
        nonlocal reject
        if reject:
            reject = False
            raise RuntimeError('owned-canary-refused')

    monkeypatch.setattr(accept, 'fields', fields)
    monkeypatch.setattr(accept, 'run', run)
    monkeypatch.setattr(accept, 'probe', probe)
    owner = accept.Adapter([], 'https://boot.example/canary', 204, 10,
                           {'xray': 'boot', 'hysteria': 'boot-h'})
    fixture_path = root / 'retained-config'
    fixture_path.write_bytes(b'accepted')
    fixture_path.chmod(0o600)
    with core.Transaction(state_root, uid=uid) as tx:
        if baseline != 'absent':
            tx.record('accepted.json', {'schema': 1,
                'nodes': {str(fixture_path): core.node(fixture_path, uid)},
                'previous': None, 'units': owner.inspect()})
        before = tx.accepted()
    plan = [{'path': str(controller), 'data': base64.b64encode(desired).decode(),
             'mode': 0o644, 'gid': gid}]
    if baseline == 'enabled':
        controller.write_bytes(desired)
        with core.Transaction(state_root, uid=uid) as tx:
            assert tx.apply(plan, owner)['published']
            before = tx.accepted()
            assert before['units'][accept.CONTROLLER]['UnitFileState'] == 'enabled'
            assert not tx.apply(plan, owner)['published']
            assert tx.accepted() == before
        plan = [{**plan[0], 'data': base64.b64encode(desired + b'# candidate\n').decode()}]
    retained = (controller.read_bytes(), controller.stat().st_ino) if controller.exists() else None
    if interrupted:
        def checkpoint(stage):
            if stage == 'adopted':
                raise SystemExit(99)
        with core.Transaction(state_root, uid=uid) as tx:
            with pytest.raises(SystemExit):
                tx.apply(plan, owner, checkpoint=checkpoint)
        with core.Transaction(state_root, uid=uid) as tx:
            assert tx.recover(owner, restore_only=True)['status'] == 'restored-awaiting-outer-owner'
        assert (state_root / 'pending.json').exists()
        assert not link.is_symlink()
        with core.Transaction(state_root, uid=uid) as tx:
            assert tx.recover(owner)
    else:
        reject = True
        with core.Transaction(state_root, uid=uid) as tx:
            with pytest.raises(core.Refusal, match='candidate-refused'):
                tx.apply(plan, owner)
    with core.Transaction(state_root, uid=uid) as tx:
        assert tx.accepted() == before
    assert ((controller.read_bytes(), controller.stat().st_ino)
            if controller.exists() else None) == retained
    assert link.is_symlink() is (baseline == 'enabled')
    assert not os.path.lexists(link) if baseline != 'enabled' else link.resolve() == controller
    for name in ('pending.json', 'preparation.json', 'compensating.json'):
        assert not (state_root / name).exists()
    if before:
        assert owner.inspect()[accept.CONTROLLER] == before['units'][accept.CONTROLLER]


def test_actual_parameters_precede_bootstrap_intent_and_missing_authority_refuses(parameter_area):
    _root, state_root, actual, uid, _gid = parameter_area
    initial, desired = parameters('context-a'), parameters('context-b')
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('parameters.json', initial)
    assert accept.read_parameters(uid=uid) == initial
    actual.write_text(json.dumps(desired))
    actual.chmod(0o600)
    assert accept.read_parameters(uid=uid) == desired
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('accepted.json', {'schema': 1, 'nodes': {str(actual): core.node(actual, uid)},
                                   'previous': None, 'units': {}})
    actual.unlink()
    with pytest.raises(accept.Refusal, match='accepted-parameters-absent'):
        accept.read_parameters(uid=uid)
    assert not actual.exists()


def test_unsafe_published_parameters_never_fall_back_to_bootstrap(parameter_area):
    _root, state_root, actual, uid, _gid = parameter_area
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('parameters.json', parameters('context-a'))
    actual.write_text(json.dumps(parameters('context-b')))
    actual.chmod(0o644)
    with pytest.raises(accept.Refusal, match='unsafe-record'):
        accept.read_parameters(uid=uid)


def parameter_adapter(parameter_area, monkeypatch, desired, captured, *, reject=None):
    import copy
    root, _state_root, _actual, uid, _gid = parameter_area
    units_directory = root / 'units'
    units_directory.mkdir(exist_ok=True)
    (units_directory / accept.UNITS[0]).write_text(
        'Environment=XRAY_LOCATION_ASSET=/owned/assets\nExecStart=/owned/xray run -config /owned/config.json\n')
    original_path = Path
    monkeypatch.setattr(accept, 'Path', lambda raw: units_directory if str(raw) == '/etc/systemd/system' else original_path(raw))
    read_parameters = accept.read_parameters
    monkeypatch.setattr(accept, 'read_parameters', lambda **_kwargs: read_parameters(uid=uid))
    actual = {accept.CONTROLLER: state(), accept.UNITS[0]: state(),
              accept.UNITS[1]: state(enabled='', loaded='not-found')}
    monkeypatch.setattr(accept, 'fields', lambda unit, **_options: actual[unit])
    monkeypatch.setattr(accept, 'run', lambda *_args, **_kwargs: b'')
    monkeypatch.setattr(accept.os.path, 'samefile', lambda *_args: True)
    def probe(_binary, _config, **opts):
        captured.append({key: opts[key] for key in ('url', 'expected', 'client_name')})
        if opts['client_name'] == reject:
            raise RuntimeError('candidate-probe-refused')
    monkeypatch.setattr(accept, 'probe', probe)
    def stop():
        for unit in (accept.CONTROLLER, accept.UNITS[0]):
            actual[unit] = state()
    def start():
        for unit in (accept.CONTROLLER, accept.UNITS[0]):
            actual[unit] = state('active', 'enabled')
    def restore(units):
        if units is None:
            stop()
        else:
            actual.update(copy.deepcopy(units))
    adapter = accept.Adapter([], desired['probe_url'], desired['expected_status'], desired['timeout'], desired['clients'])
    monkeypatch.setattr(adapter, 'stop', stop)
    monkeypatch.setattr(adapter, 'start', start)
    monkeypatch.setattr(adapter, 'restore', restore)
    return adapter


def parameter_plan(value, gid):
    candidate = accept.parameter_candidate(value)
    candidate['gid'] = gid
    return [candidate]


def test_context_b_publication_and_compensation_probe_restored_context_a(parameter_area, monkeypatch):
    _root, state_root, actual, uid, gid = parameter_area
    initial, desired = parameters('context-a'), parameters('context-b', timeout=12, expected=202)
    captured = []
    owner = parameter_adapter(parameter_area, monkeypatch, desired, captured)
    with core.Transaction(state_root, uid=uid) as tx:
        tx.apply(parameter_plan(initial, gid), owner)
    original_receipt = (state_root / 'accepted.json').read_bytes()
    original_inode = actual.stat().st_ino
    with core.Transaction(state_root, uid=uid) as tx:
        assert tx.apply(parameter_plan(desired, gid), owner)['published']
    with core.Transaction(state_root, uid=uid) as tx:
        tx.compensate_latest(owner)
    assert captured == [
        {'url': initial['probe_url'], 'expected': 204, 'client_name': 'context-a'},
        {'url': desired['probe_url'], 'expected': 202, 'client_name': 'context-b'},
        {'url': initial['probe_url'], 'expected': 204, 'client_name': 'context-a'}]
    assert actual.stat().st_ino == original_inode
    assert json.loads(actual.read_bytes()) == initial
    assert (state_root / 'accepted.json').read_bytes() == original_receipt
    assert owner.url == desired['probe_url'] and owner.clients == desired['clients']


def test_failed_context_b_probe_recovers_with_context_a_not_candidate_options(parameter_area, monkeypatch):
    _root, state_root, actual, uid, gid = parameter_area
    initial, desired = parameters('context-a'), parameters('context-b', expected=202)
    captured = []
    owner = parameter_adapter(parameter_area, monkeypatch, desired, captured, reject='context-b')
    with core.Transaction(state_root, uid=uid) as tx:
        tx.apply(parameter_plan(initial, gid), owner)
    before = (state_root / 'accepted.json').read_bytes()
    inode = actual.stat().st_ino
    with core.Transaction(state_root, uid=uid) as tx:
        with pytest.raises(accept.Refusal, match='candidate-refused'):
            tx.apply(parameter_plan(desired, gid), owner)
    assert [value['client_name'] for value in captured] == ['context-a', 'context-b', 'context-a']
    assert actual.stat().st_ino == inode
    assert json.loads(actual.read_bytes()) == initial
    assert (state_root / 'accepted.json').read_bytes() == before
    assert not (state_root / 'pending.json').exists()


def test_linked_parameter_backup_requires_exact_durable_claim(parameter_area, monkeypatch):
    import os
    _root, state_root, actual, uid, gid = parameter_area
    initial, desired = parameters('context-a'), parameters('context-b')
    captured = []
    owner = parameter_adapter(parameter_area, monkeypatch, desired, captured)
    with core.Transaction(state_root, uid=uid) as tx:
        tx.apply(parameter_plan(initial, gid), owner)
    def interrupted(stage):
        if stage == 'materialized-0':
            raise SystemExit(99)
    with core.Transaction(state_root, uid=uid) as tx:
        with pytest.raises(SystemExit):
            tx.apply(parameter_plan(desired, gid), owner, checkpoint=interrupted)
    assert actual.stat().st_nlink == 2
    assert accept.read_parameters() == initial
    with core.Transaction(state_root, uid=uid) as tx:
        assert tx.recover(owner)
    foreign = state_root / 'foreign-backup'
    os.link(actual, foreign)
    with pytest.raises(accept.Refusal, match='unclaimed-parameters-link'):
        accept.read_parameters()
    assert foreign.exists() and actual.stat().st_nlink == 2


def test_only_reserved_parameters_are_selectable_inside_state(parameter_area):
    _root, state_root, _actual, uid, gid = parameter_area
    with core.Transaction(state_root, uid=uid) as tx:
        tx.validate(parameter_plan(parameters('context-a'), gid))
        for name in ('accepted.json', 'pending.json', 'last.json', 'outer.json', 'arbitrary.json'):
            candidate = parameter_plan(parameters('context-a'), gid)[0]
            candidate['path'] = str(state_root / name)
            with pytest.raises(accept.Refusal, match='candidate-invalid'):
                tx.validate([candidate])


def outer_module(parameter_area, monkeypatch):
    _root, state_root, _actual, uid, _gid = parameter_area
    spec = importlib.util.spec_from_file_location('runtime_outer_adapter_test', LIBRARY / 'transport_runtime_outer.py')
    outer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(outer)
    monkeypatch.setattr(outer, 'STATE', state_root)
    monkeypatch.setattr(outer.os, 'geteuid', lambda: 0)
    monkeypatch.setattr(outer, 'Transaction', lambda path, **kwargs: core.Transaction(path, uid=uid, **kwargs))
    monkeypatch.setattr(outer, 'read_private', lambda path, _uid: core.read_private(path, uid))
    owner = accept.Adapter([], 'http://owned.example/', 204, 10, {'xray': 'probe', 'hysteria': 'probe'})
    monkeypatch.setattr(outer, 'adapter', lambda: owner)
    return outer


def receipt(units=None, nodes=None):
    return {'schema': 1, 'nodes': {} if nodes is None else nodes, 'previous': None,
            'units': units or {unit: state() for unit in (accept.CONTROLLER, *accept.UNITS)}}


@pytest.mark.parametrize('baseline', ["foreign", {'schema': 1},
    receipt(units={unit: {**state(), 'MainPID': 0} for unit in (accept.CONTROLLER, *accept.UNITS)}),
    receipt(nodes={'relative-authority': None})])
def test_outer_finish_preserves_malformed_embedded_receipt(parameter_area, monkeypatch, baseline):
    _root, state_root, _actual, uid, _gid = parameter_area
    outer = outer_module(parameter_area, monkeypatch)
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('accepted.json', receipt())
        tx.record('outer.json', {'schema': 1, 'receipt': baseline, 'consumer_receipt': baseline})
    before = (state_root / 'outer.json').read_bytes()
    monkeypatch.setattr(sys, 'argv', ['outer', 'finish'])
    with pytest.raises(accept.Refusal):
        outer.main()
    assert (state_root / 'outer.json').read_bytes() == before


def test_outer_finish_preserves_typed_unknown_baseline_without_known_transition(parameter_area, monkeypatch):
    _root, state_root, _actual, uid, _gid = parameter_area
    outer = outer_module(parameter_area, monkeypatch)
    baseline = receipt()
    baseline['units'][accept.CONTROLLER] = state('active', 'enabled')
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('accepted.json', receipt())
        tx.record('outer.json', {'schema': 1, 'receipt': baseline, 'consumer_receipt': baseline})
    before = (state_root / 'outer.json').read_bytes()
    monkeypatch.setattr(sys, 'argv', ['outer', 'finish'])
    with pytest.raises(accept.Refusal, match='outer-authority-unconfirmed'):
        outer.main()
    assert (state_root / 'outer.json').read_bytes() == before


def test_outer_finish_accepts_only_exact_current_or_typed_known_transition(parameter_area, monkeypatch):
    root, state_root, _actual, uid, _gid = parameter_area
    outer = outer_module(parameter_area, monkeypatch)
    baseline = receipt()
    absent = str(root / 'retired-owned-node')
    current = receipt(nodes={absent: None})
    transition = {'schema': 1, 'before_receipt': baseline, 'after_receipt': current,
                  'before_backups': None,
                  'units': baseline['units'],
                  'entries': [{'path': absent, 'before': None, 'after': None, 'deferred': False, 'storage': None}]}
    monkeypatch.setattr(sys, 'argv', ['outer', 'finish'])
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('accepted.json', baseline)
        tx.record('outer.json', {'schema': 1, 'receipt': baseline, 'consumer_receipt': baseline})
    outer.main()
    assert not (state_root / 'outer.json').exists()
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('accepted.json', current)
        tx.record('outer.json', {'schema': 1, 'receipt': baseline, 'consumer_receipt': current})
        tx.storage(absent, create=True)
        transition['entries'][0]['storage'] = core.storage_claim(absent)
        tx.record('last.json', transition)
    outer.main()
    assert not (state_root / 'outer.json').exists()


@pytest.mark.parametrize('mutation', [
    lambda claim: claim['identity'].__setitem__(0, True),
    lambda claim: claim['identity'].__setitem__(1, -1),
    lambda claim: claim['identity'].__setitem__(3, 2**32),
    lambda claim: claim['identity'].__setitem__(4, '0600'),
    lambda claim: claim.__setitem__('sha256', 'unverified'),
])
def test_embedded_node_claims_have_bounded_scalar_types(parameter_area, mutation):
    root, state_root, _actual, uid, gid = parameter_area
    claim = {'identity': [1, 1, uid, gid, 0o600], 'sha256': 'a' * 64}
    mutation(claim)
    with pytest.raises(accept.Refusal, match='node-claim-invalid'):
        core.validate_receipt(receipt(nodes={str(root / 'owned'): claim}), root=state_root, uid=uid)


@pytest.fixture
def directory_descriptors(monkeypatch):
    acquired = []
    original = core.TrustedDirectory
    @contextmanager
    def observe(path, owner):
        with original(path, owner) as fd:
            acquired.append(fd)
            yield fd
    monkeypatch.setattr(core, 'TrustedDirectory', observe)
    return acquired


def assert_descriptors_closed(acquired):
    assert acquired
    for fd in acquired:
        with pytest.raises(OSError) as error:
            os.fstat(fd)
        assert error.value.errno == errno.EBADF


def test_failed_transaction_entry_closes_acquired_directory_descriptors(parameter_area, directory_descriptors):
    _root, state_root, _actual, uid, _gid = parameter_area
    state_root.mkdir(mode=0o755)
    state_root.chmod(0o755)
    with pytest.raises(accept.Refusal, match='unsafe-state-directory'):
        with core.Transaction(state_root, uid=uid):
            pytest.fail('unsafe entry was admitted')
    assert_descriptors_closed(directory_descriptors)


@pytest.mark.parametrize('check', [False, True])
@pytest.mark.parametrize('failure', [None, RuntimeError, KeyboardInterrupt])
def test_transaction_retains_descriptors_until_scope_exit(parameter_area, directory_descriptors, check, failure):
    root, state_root, _actual, uid, _gid = parameter_area
    with pytest.raises(failure) if failure else nullcontext():
        with core.Transaction(state_root, uid=uid, check=check) as tx:
            fd = tx.parent(root)
            assert tx.parent(root) == fd
            if check:
                tx.parent(root / 'missing')
                assert not state_root.exists()
            for retained in directory_descriptors:
                os.fstat(retained)
            if failure:
                raise failure('scope-exit')
    assert_descriptors_closed(directory_descriptors)


def test_failed_lock_acquisition_closes_all_directory_descriptors(parameter_area, directory_descriptors, monkeypatch):
    _root, state_root, _actual, uid, _gid = parameter_area
    def busy(_fd, _flags):
        raise BlockingIOError('publisher-busy')
    monkeypatch.setattr(core.fcntl, 'flock', busy)
    with pytest.raises(BlockingIOError, match='publisher-busy'):
        with core.Transaction(state_root, uid=uid):
            pytest.fail('busy publisher lock was acquired')
    assert_descriptors_closed(directory_descriptors)


@pytest.mark.parametrize('operation', ['refresh', 'rollback'])
def test_external_acceptance_operation_preserves_open_outer_owner(parameter_area, monkeypatch, operation):
    import io
    import transport_runtime_validate as validation
    _root, state_root, _actual, uid, _gid = parameter_area
    current = parameters('context-a')
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('parameters.json', current)
        tx.record('outer.json', {'schema': 1, 'receipt': None, 'consumer_receipt': None})
    before = {p.name: p.read_bytes() for p in state_root.glob('*.json')}
    if operation == 'refresh':
        module = accept
        monkeypatch.setattr(sys, 'argv', ['accept', '--refresh-assets'])
        request = {'install_dir':str(_root/'assets'), 'candidate_dir':str(_root/'candidate'),
                   'desired':{'geoip.dat':'a'*64, 'geosite.dat':'b'*64}}
        monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(request).encode())))
    else:
        spec = importlib.util.spec_from_file_location('runtime_rollback_owner_test', LIBRARY/'transport_runtime_rollback.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        monkeypatch.setattr(module, 'STATE', state_root)
        monkeypatch.setattr(sys, 'argv', ['rollback', 'config'])
        monkeypatch.setattr(module, 'read_parameters', lambda: current)
    monkeypatch.setattr(module.os, 'geteuid', lambda: 0)
    monkeypatch.setattr(module, 'Transaction', lambda path, **kwargs: core.Transaction(path, uid=uid, **kwargs))
    monkeypatch.setattr(accept, 'read_parameters', lambda: current)
    monkeypatch.setattr(validation, 'recover_validation', lambda _tx: pytest.fail('lease recovery crossed open outer owner'))
    with pytest.raises(core.Refusal, match='outer-transaction-active'):
        module.main()
    assert {p.name:p.read_bytes() for p in state_root.glob('*.json')} == before


@pytest.mark.parametrize('phase', ['activating', 'deactivating', 'auto-restart'])
def test_transient_owned_candidate_can_be_quiesced_but_never_journaled_as_accepted(monkeypatch, phase):
    raw = ('LoadState=loaded\nActiveState=' + phase + '\nUnitFileState=enabled\nMainPID=42\n').encode()
    monkeypatch.setattr(accept, 'run', lambda *_args, **_kwargs: raw)
    assert accept.fields(accept.UNITS[0], quiescing=True)['ActiveState'] == phase
    with pytest.raises(accept.Refusal, match='unit-state-loaded-' + phase):
        accept.fields(accept.UNITS[0])


@pytest.mark.parametrize('refused', [False, True])
def test_outer_recovery_without_inner_journal_still_requires_restored_native_boundary(parameter_area, monkeypatch, refused):
    _root, state_root, _actual, uid, _gid = parameter_area
    outer = outer_module(parameter_area, monkeypatch)
    baseline = receipt()
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('accepted.json', baseline)
        tx.record('outer.json', {'schema':1,'receipt':baseline,'consumer_receipt':None})
    calls = []
    owner = outer.adapter()
    monkeypatch.setattr(owner, 'restore', lambda units: calls.append(('restore',units)))
    def confirm(*, canary):
        calls.append(('confirm',canary))
        if refused: raise RuntimeError('model-native-readiness-refused')
    monkeypatch.setattr(owner, 'confirm', confirm)
    monkeypatch.setattr(outer, 'read_parameters', lambda: parameters('context-a'))
    monkeypatch.setattr(sys, 'argv', ['outer','recover'])
    if refused:
        with pytest.raises(RuntimeError, match='model-native-readiness-refused'): outer.main()
        assert (state_root/'outer.json').exists()
    else:
        outer.main()
        assert not (state_root/'outer.json').exists()
    assert calls == [('restore',baseline['units']),('confirm',False)]
    assert json.loads((state_root/'accepted.json').read_bytes()) == baseline


@pytest.mark.parametrize('raw,expected', [
    ('v26.10.31', ('v26.10.31-archive', 'v26.10.31')),
    ('v26.10.31-archive', ('v26.10.31-archive', 'v26.10.31')),
    ('v26.10.31-source-' + 'a' * 40, ('v26.10.31-source-' + 'a' * 40, 'v26.10.31')),
])
def test_operator_rollback_selects_exact_mode_bound_identity(raw, expected):
    from transport_runtime_rollback import release_versions
    assert release_versions(raw) == expected


@pytest.mark.parametrize('raw', [None, '../v26.10.31', 'v26.10.31-source-short', 'v26.10.31-other'])
def test_operator_rollback_rejects_ambiguous_identity(raw):
    from transport_runtime_rollback import release_versions
    with pytest.raises(accept.Refusal, match='rollback-version-invalid'):
        release_versions(raw)


def xray_config(*clients, short_ids=('aa01',), password=None):
    inbound = {'settings': {'clients': [{'id': client, 'flow': 'xtls-rprx-vision'} for client in clients]},
               'streamSettings': {'realitySettings': {'shortIds': list(short_ids)}}}
    trojan = [{'settings': {'clients': [{'password': password}]}}] if password else []
    return json.dumps({'inbounds': [inbound, *trojan, {'tag': 'api', 'settings': {}}], 'outbounds': []}).encode()


@pytest.mark.parametrize('previous', [
    xray_config('kept', 'removed'),
    xray_config('kept', short_ids=('aa01', 'bb02')),
    xray_config('kept', password='removed-password'),
], ids=['client-id', 'short-id', 'password'])
def test_config_rollback_refuses_a_previous_config_that_readmits_a_removed_credential(previous):
    from transport_runtime_rollback import refuse_readmission
    with pytest.raises(accept.Refusal, match='rollback-readmits-client'):
        refuse_readmission(previous, xray_config('kept'))


def test_config_rollback_admits_a_previous_config_with_no_extra_credential():
    from transport_runtime_rollback import refuse_readmission
    refuse_readmission(xray_config('kept'), xray_config('kept', 'added', short_ids=('aa01', 'cc03')))
    refuse_readmission(xray_config('kept'), xray_config('kept'))


def test_config_rollback_compares_uuids_without_case_and_covers_other_inbound_secrets():
    from transport_runtime_rollback import admitted_identities, refuse_readmission
    upper, lower = '0F9D2C3A-1B4E-4C5D-8E6F-7A8B9C0D1E2F', '0f9d2c3a-1b4e-4c5d-8e6f-7a8b9c0d1e2f'
    refuse_readmission(xray_config(upper), xray_config(lower))
    other = json.dumps({'inbounds': [{'settings': {'password': 'single', 'accounts': [{'user': 'name', 'pass': 'secret'}],
                                                    'users': [{'auth': 'token'}]}}]}).encode()
    assert admitted_identities(other) == {'single', 'secret', 'token'}


class RecordingTransaction:
    def __init__(self):
        self.receipts = []

    def refuse_revocation_rollback(self, receipt):
        self.receipts.append(receipt)


def _rollback_files(tmp_path, previous, current):
    unit, config = tmp_path / 'xray.service', tmp_path / 'config.json'
    unit.write_text('[Service]\n')
    config.write_bytes(current)
    (tmp_path / 'config.json.prev').write_bytes(previous)
    return unit, config, {'nodes': {str(tmp_path / 'config.json.prev'): {'identity': [0]}}}


def test_config_rollback_plan_checks_revocation_and_readmission_before_it_selects_the_previous_config(tmp_path, monkeypatch):
    import transport_runtime_rollback as rollback
    monkeypatch.setattr(rollback, 'restore_points', lambda candidates: candidates)
    unit, config, receipt = _rollback_files(tmp_path, xray_config('kept'), xray_config('kept', 'added'))
    tx = RecordingTransaction()
    candidates = rollback.config_candidates(tx, receipt, unit, config, 0)
    assert tx.receipts == [receipt]
    assert base64.b64decode(candidates[1]['data']) == xray_config('kept') and candidates[1]['path'] == str(config)

    unit, config, receipt = _rollback_files(tmp_path, xray_config('kept', 'removed'), xray_config('kept'))
    with pytest.raises(accept.Refusal, match='rollback-readmits-client'):
        rollback.config_candidates(RecordingTransaction(), receipt, unit, config, 0)
    assert config.read_bytes() == xray_config('kept')

    class Fenced(RecordingTransaction):
        def refuse_revocation_rollback(self, receipt):
            raise accept.Refusal('revocation-rollback-forbidden')

    unit, config, receipt = _rollback_files(tmp_path, xray_config('kept'), xray_config('kept'))
    with pytest.raises(accept.Refusal, match='revocation-rollback-forbidden'):
        rollback.config_candidates(Fenced(), receipt, unit, config, 0)


def test_rollback_command_prints_the_refusal_category_only():
    result = subprocess.run([sys.executable, str(LIBRARY / 'transport_runtime_rollback.py'), 'config'],
                            capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (1, '', 'transport-rollback-refused: root-required\n')


@pytest.mark.parametrize('previous', [b'not json', b'[]', b'{"inbounds": [7]}'])
def test_config_rollback_refuses_an_unreadable_previous_config(previous):
    from transport_runtime_rollback import refuse_readmission
    with pytest.raises(accept.Refusal, match='rollback-config-invalid'):
        refuse_readmission(previous, xray_config('kept'))


def make_directories(path):
    created = [directory for directory in (path, *path.parents) if not directory.exists()]
    path.mkdir(parents=True)
    for directory in created:
        directory.chmod(0o755)


def retained_release(base, version, name, mode, data):
    import hashlib
    release = base / 'releases' / version
    make_directories(release)
    artifact = release / name
    artifact.write_bytes(data)
    artifact.chmod(mode)
    digest = hashlib.sha256(data).hexdigest()
    byte_receipt = release / '.runtime-release.json'
    byte_receipt.write_text(json.dumps({'schema_version':1,'version':version,
        'arch_key':'arm64','arch_slug':'arm64-v8a','binary_name':name,
        'artifact_sha256':digest,'binary_sha256':digest}))
    byte_receipt.chmod(0o644)
    return release


def test_operator_release_digest_is_verified_before_selection(parameter_area):
    from transport_runtime_rollback import verified_release
    root, state, _actual, uid, _gid = parameter_area
    version = 'v26.10.31-source-' + 'a' * 40
    release = retained_release(root, version, 'xray', 0o755, b'exact-private-byte-ownership-contract')
    binary = release / 'xray'
    with core.Transaction(state, uid=uid) as tx:
        assert verified_release(tx, root, version, 'xray', 0o755) == release
        binary.write_bytes(b'changed-binary')
        with pytest.raises(core.Refusal, match='rollback-release-changed'):
            verified_release(tx, root, version, 'xray', 0o755)


SELECTED_RELEASE, RETAINED_RELEASE = 'v26.5.3-archive', 'v26.10.31-archive'


def unit_text(release, assets, config):
    return ('[Service]\nEnvironment=XRAY_LOCATION_ASSET=' + str(assets) + '\nEnvironment=XRAY_RUNTIME_BINARY='
            + str(release / 'xray') + '\nExecStart=' + str(release / 'xray') + ' run -config ' + str(config) + '\n')


def runtime_tree(root, *, bundled=True):
    """An /opt/xray analogue with the newer release selected and the older one retained."""
    selected = retained_release(root, SELECTED_RELEASE, 'xray', 0o755, b'selected-xray')
    retained = retained_release(root, RETAINED_RELEASE, 'xray', 0o755, b'retained-xray')
    (root / 'current').symlink_to(selected)
    assets = root / 'assets/geoip'
    selected_assets = retained_release(assets, 'v26.5.3', 'geoip.dat', 0o644, b'selected-geoip')
    retained_release(assets, 'v26.10.31', 'geoip.dat', 0o644, b'retained-geoip')
    (assets / 'current').symlink_to(selected_assets)
    config = root / 'etc/config.json'
    make_directories(config.parent)
    config.write_bytes(b'{"log": {}}')
    unit = root / 'units/xray.service'
    make_directories(unit.parent)
    unit.write_text(unit_text(selected, selected_assets if bundled else root / 'unmanaged-assets', config))
    return unit, config, selected, retained, assets


def tree_snapshot(root):
    def entry(path):
        status = path.lstat()
        content = path.readlink() if path.is_symlink() else path.read_bytes() if path.is_file() else None
        return (status.st_ino, status.st_mode, status.st_uid, status.st_gid, status.st_nlink, content)
    return {path: entry(path) for path in root.rglob('*')}


@pytest.mark.parametrize('bundled', [True, False])
def test_operator_runtime_rollback_retargets_unit_text_and_exact_link_set(parameter_area, bundled):
    import base64
    from transport_runtime_rollback import runtime_candidates
    root, state, _actual, uid, gid = parameter_area
    unit, config, selected, retained, assets = runtime_tree(root, bundled=bundled)
    with core.Transaction(state, uid=uid) as tx:
        before = tree_snapshot(root)
        plan = runtime_candidates(tx, 'v26.10.31', unit, config, gid, gateway_paths=[], root=root)
        assert tree_snapshot(root) == before
    files = [item for item in plan if 'data' in item]
    assert [(item['path'], item['gid'], item['mode']) for item in files] == [
        (str(unit), 0, 0o644), (str(config), gid, 0o640)]
    rolled_back_assets = assets / 'releases/v26.10.31' if bundled else root / 'unmanaged-assets'
    assert base64.b64decode(files[0]['data']).decode() == unit_text(retained, rolled_back_assets, config)
    assert str(selected) not in base64.b64decode(files[0]['data']).decode()
    assert base64.b64decode(files[1]['data']) == b'{"log": {}}'
    links = [{'path': str(root / 'current'), 'target': str(retained)},
             {'path': str(root / 'previous'), 'target': str(selected)},
             {'path': '/usr/local/bin/xray', 'target': str(root / 'current/xray')}]
    if bundled:
        links = [{'path': str(assets / 'current'), 'target': str(assets / 'releases/v26.10.31')},
                 {'path': str(assets / 'previous'), 'target': str(assets / 'releases/v26.5.3')},
                 {'path': str(root / 'bundled-assets/geoip.dat'), 'target': str(assets / 'current/geoip.dat')}] + links
    assert [item for item in plan if 'target' in item] == links
    assert len({item['path'] for item in plan}) == len(plan)


def test_operator_runtime_rollback_refuses_the_selected_release(parameter_area):
    from transport_runtime_rollback import runtime_candidates
    root, state, _actual, uid, gid = parameter_area
    unit, config, _selected, _retained, _assets = runtime_tree(root)
    with core.Transaction(state, uid=uid) as tx:
        with pytest.raises(core.Refusal, match='rollback-no-change'):
            runtime_candidates(tx, 'v26.5.3', unit, config, gid, gateway_paths=[], root=root)


@pytest.mark.parametrize('damage,category', [
    ('xray-binary', 'rollback-release-changed'),
    ('geoip-binary', 'rollback-release-changed'),
    ('xray-receipt', 'rollback-release-unowned'),
])
def test_operator_runtime_rollback_plans_nothing_from_an_unverified_release(parameter_area, damage, category):
    from transport_runtime_rollback import runtime_candidates
    root, state, _actual, uid, gid = parameter_area
    unit, config, _selected, retained, assets = runtime_tree(root)
    if damage == 'xray-binary':
        (retained / 'xray').write_bytes(b'tampered-xray')
    elif damage == 'geoip-binary':
        (assets / 'releases/v26.10.31/geoip.dat').write_bytes(b'tampered-geoip')
    else:
        (retained / '.runtime-release.json').unlink()
    with core.Transaction(state, uid=uid) as tx:
        before = tree_snapshot(root)
        with pytest.raises(core.Refusal, match=category):
            runtime_candidates(tx, 'v26.10.31', unit, config, gid, gateway_paths=[], root=root)
        assert tree_snapshot(root) == before


@pytest.mark.parametrize('count', [1, 2])
def test_operator_runtime_rollback_plans_every_generation_gateway(parameter_area, count):
    from transport_runtime_rollback import runtime_candidates
    root, state, _actual, uid, gid = parameter_area
    unit, config, selected, retained, _assets = runtime_tree(root)
    gateways = [unit.parent / name for name in
                ['ripdpi-transport-direct.service', 'ripdpi-transport-warp.service'][:count]]
    for gateway in gateways:
        gateway.write_text('[Service]\nExecStart=' + str(selected / 'xray') + ' run -config %d/config.json\n')
    with core.Transaction(state, uid=uid) as tx:
        before = tree_snapshot(root)
        plan = runtime_candidates(tx, 'v26.10.31', unit, config, gid, gateway_paths=gateways, root=root)
        assert tree_snapshot(root) == before
    assert [item['path'] for item in plan if item['path'].endswith('.service')] == [str(unit), *map(str, gateways)]
    for item in plan[1:1 + count]:
        assert base64.b64decode(item['data']).decode() == ('[Service]\nExecStart=' + str(retained / 'xray')
                                                        + ' run -config %d/config.json\n')


def test_gateway_runtime_disagreement_refuses_before_publication(parameter_area):
    from transport_runtime_rollback import runtime_candidates
    root, state, _actual, uid, gid = parameter_area
    unit, config, _selected, retained, _assets = runtime_tree(root)
    gateway = unit.parent / 'ripdpi-transport-direct.service'
    gateway.write_text('ExecStart=' + str(retained / 'xray') + ' run -config %d/config.json\n')
    with core.Transaction(state, uid=uid) as tx:
        before = tree_snapshot(root)
        with pytest.raises(core.Refusal, match='rollback-gateway-runtime-mismatch'):
            runtime_candidates(tx, 'v26.10.31', unit, config, gid, gateway_paths=[gateway], root=root)
        assert tree_snapshot(root) == before


@pytest.mark.parametrize('bad', ['none', 'inactive', 'wrong-executable'])
def test_rollback_requires_each_gateway_loaded_executable(tmp_path, monkeypatch, bad):
    import transport_runtime_rollback as rollback
    monkeypatch.setattr(rollback, 'UNIT_ROOT', tmp_path)
    monkeypatch.setattr(sys.modules[rollback.Adapter.__module__], 'read_parameters', lambda: parameters('owned'))
    monkeypatch.setattr(rollback.Adapter, 'frontends', lambda self: ['xray.service'])
    monkeypatch.setattr(rollback.Adapter, 'running', lambda self, _deadline: [])
    units = ['ripdpi-transport-direct.service', 'ripdpi-transport-warp.service']
    monkeypatch.setattr(rollback, 'gateway_units', lambda: units)
    for unit in units:
        (tmp_path / unit).write_text('ExecStart=/owned/xray run -config %d/config.json\n')
    monkeypatch.setattr(rollback, 'fields', lambda unit: state('inactive' if bad == 'inactive' and unit == units[1] else 'active'))
    proofs = []
    def samefile(proc, binary):
        proofs.append((proc, binary))
        return not (bad == 'wrong-executable' and len(proofs) == 2)
    monkeypatch.setattr(rollback.os.path, 'samefile', samefile)
    adapter = rollback.RollbackAdapter([], 'https://owned.example/', 204, 10, {'xray':'probe', 'hysteria':'probe'})
    if bad == 'none':
        adapter.ready()
        assert proofs == [('/proc/10/exe', '/owned/xray')] * 2
    else:
        with pytest.raises(core.Refusal, match='gateway-runtime-mismatch'):
            adapter.ready()


@pytest.mark.parametrize('source', ['/etc/egress/direct.json', 'relative.json', '/etc/../secret', None])
def test_rollback_validates_gateway_with_target_binary(monkeypatch, source):
    import transport_runtime_rollback as rollback
    monkeypatch.setattr(rollback.Adapter, 'validate', lambda self: None)
    monkeypatch.setattr(rollback, 'gateway_units', lambda: ['ripdpi-transport-direct.service'])
    text = 'ExecStart=/retained/xray run -config %d/config.json\n'
    if source is not None:
        text += 'LoadCredential=config.json:' + source + '\n'
    candidates = [{'path': '/etc/systemd/system/ripdpi-transport-direct.service',
                   'data': base64.b64encode(text.encode()).decode()}]
    calls = []
    monkeypatch.setattr(rollback, 'run', lambda argv, timeout: calls.append(argv))
    adapter = rollback.RollbackAdapter(candidates, 'https://owned.example/', 204, 10, {'xray':'probe', 'hysteria':'probe'})
    if source == '/etc/egress/direct.json':
        adapter.validate()
        assert calls == [['/retained/xray', 'run', '-test', '-config', source]]
    else:
        with pytest.raises(core.Refusal, match='gateway-credential-invalid'):
            adapter.validate()
        assert calls == []


def test_absent_parent_retirement_is_verified_without_manufacturing_storage(parameter_area):
    root, state_root, _actual, uid, _gid = parameter_area
    path = root / 'missing-frontend' / 'config.yaml'
    plan = [{'path':str(path), 'absent':True}, {'path':str(root / 'existing-parent-unit'), 'absent':True}]
    with core.Transaction(state_root, uid=uid) as tx:
        assert accept.omit_absent_subtrees(plan, tx) == plan[1:]
    assert not path.parent.exists()
    assert not (root / '.ripdpi-transport-runtime').exists()


def test_retirement_never_omits_a_dangling_symlink_parent(parameter_area):
    root, state_root, _actual, uid, _gid = parameter_area
    parent = root / 'foreign-parent'
    parent.symlink_to(root / 'missing-target', target_is_directory=True)
    plan = [{'path':str(parent / 'config.yaml'),'absent':True}]
    with core.Transaction(state_root, uid=uid) as tx:
        assert accept.omit_absent_subtrees(plan, tx) == plan
        with pytest.raises(OSError):
            tx.validate(plan)
    assert parent.is_symlink()


@pytest.mark.parametrize('path,extra', [
    ('/missing-frontend/config.yaml', {'unexpected':True}),
    ('/missing-frontend/config.yaml', {'deferred':True}),
    ('/missing-frontend/../foreign/config.yaml', {}),
    ('/missing-frontend/.ripdpi-transport-runtime/private', {}),
])
def test_absent_subtree_cannot_hide_invalid_candidate_authority(parameter_area, path, extra):
    _root, state_root, _actual, uid, _gid = parameter_area
    with core.Transaction(state_root, uid=uid) as tx:
        with pytest.raises(core.Refusal):
            accept.omit_absent_subtrees([{'path':path,'absent':True,**extra}], tx)


@pytest.mark.parametrize('sni', ['*.example', 'untrusted/path', 'bad..example', '', None, 'x' * 64 + '.example'])
def test_invalid_protected_hysteria_name_refused(sni):
    value = parameters('owned')
    value['clients']['hysteria_sni'] = sni
    with pytest.raises(accept.Refusal, match='probe-client-invalid'):
        accept.validate_parameters(value)


def test_readiness_uses_accepted_name_instead_of_new_candidate(tmp_path, monkeypatch):
    directory = tmp_path / 'etc/systemd/system'
    directory.mkdir(parents=True)
    (directory / 'hysteria-server.service').write_text('ExecStart=/owned/hysteria server -c /owned/config.yaml\n')
    live = parameters('live')
    live['clients']['hysteria_sni'] = 'accepted.example'
    monkeypatch.setattr(accept, 'Path', lambda path: tmp_path / str(path).lstrip('/'))
    monkeypatch.setattr(accept, 'fields', lambda unit: state('active', 'enabled'))
    monkeypatch.setattr(accept, 'read_parameters', lambda: accept.validate_parameters(live))
    monkeypatch.setattr(os.path, 'samefile', lambda *args: True)
    observed = []
    monkeypatch.setattr(accept, 'probe', lambda *args, **kwargs: observed.append(kwargs))
    adapter = accept.Adapter([], 'https://candidate.example', 204, 10,
                             {'xray': 'other', 'hysteria': 'other', 'hysteria_sni': 'candidate.example'})
    monkeypatch.setattr(adapter, 'generation_ready', lambda deadline: None)
    adapter.ready()
    assert [(row['client_name'], row['tls_server_name']) for row in observed] == [('live-h', 'accepted.example')]


@pytest.fixture
def frontend(tmp_path, monkeypatch):
    directory = tmp_path / 'etc/systemd/system'
    directory.mkdir(parents=True)
    (directory / 'hysteria-server.service').write_text('ExecStart=/owned/hysteria server -c /owned/config.yaml\n')
    monkeypatch.setattr(accept, 'Path', lambda path: tmp_path / str(path).lstrip('/'))
    monkeypatch.setattr(accept, 'fields', lambda unit: state('active', 'enabled'))
    monkeypatch.setattr(accept, 'read_parameters', lambda: parameters('live'))
    monkeypatch.setattr(os.path, 'samefile', lambda *_args: True)
    adapter = accept.Adapter([], 'https://candidate.example', 204, 10, {'xray': 'probe', 'hysteria': 'probe'})
    monkeypatch.setattr(adapter, 'generation_ready', lambda _deadline: None)
    return adapter


def silent(category='authenticated-traffic-refused'):
    def probe(*_args, **_kwargs):
        raise accept.ProbeRefused(category)
    return probe


def test_restored_generation_needs_no_canary_but_a_candidate_does(frontend, monkeypatch, capsys):
    monkeypatch.setattr(accept, 'probe', silent())
    with pytest.raises(accept.ProbeRefused, match='authenticated-traffic-refused'):
        frontend.ready()
    assert capsys.readouterr().err == ''
    frontend.ready_restored()
    assert capsys.readouterr().err == 'transport-runtime-warning:canary-unverified\n'


@pytest.mark.parametrize('fault', ['process', 'binary', 'generation', 'credential'])
def test_restored_generation_still_needs_local_evidence(frontend, monkeypatch, fault):
    monkeypatch.setattr(accept, 'probe', silent('frontend-credentials-empty' if fault == 'credential'
                                                else 'authenticated-traffic-refused'))
    if fault == 'process':
        monkeypatch.setattr(accept, 'fields', lambda unit: state('inactive', 'enabled'))
    elif fault == 'binary':
        monkeypatch.setattr(os.path, 'samefile', lambda *_args: False)
    elif fault == 'generation':
        def refuse(_deadline):
            raise accept.Refusal('generation-readiness-refused')
        monkeypatch.setattr(frontend, 'generation_ready', refuse)
    with pytest.raises(RuntimeError):
        frontend.ready_restored()


def two_frontends(frontend, monkeypatch, outcomes):
    names = ['xray.service', 'hysteria-server.service']
    limits = {}
    monkeypatch.setattr(frontend, 'frontends', lambda: names)
    monkeypatch.setattr(frontend, 'running', lambda _deadline: [(name, '', None, '') for name in names])
    def traffic(item, _parameters, deadline):
        limits[item[0]] = deadline - accept.time.monotonic()
        if outcomes[item[0]]:
            raise accept.ProbeRefused(outcomes[item[0]])
    monkeypatch.setattr(frontend, 'traffic', traffic)
    return limits


@pytest.mark.parametrize('second,completes', [(None, True), ('authenticated-traffic-refused', True), ('client-exited', False)])
def test_silent_canary_does_not_hide_a_fault_of_the_next_frontend(frontend, monkeypatch, second, completes):
    limits = two_frontends(frontend, monkeypatch, {'xray.service': 'authenticated-traffic-refused', 'hysteria-server.service': second})
    if completes:
        frontend.ready_restored()
    else:
        with pytest.raises(accept.ProbeRefused, match='client-exited'):
            frontend.ready_restored()
    assert list(limits) == ['xray.service', 'hysteria-server.service']
    assert limits['xray.service'] < 6 and limits['hysteria-server.service'] > 4


def test_failed_frontend_leaves_time_for_the_next_canary_path(frontend, monkeypatch):
    limits = two_frontends(frontend, monkeypatch, {'xray.service': 'authenticated-traffic-refused', 'hysteria-server.service': None})
    monkeypatch.setattr(accept, 'canary_answers', lambda *_args: False)
    frontend.admit_canary('https://next.example/', 200)
    assert all(3 < limit < 4 for limit in limits.values()) and len(limits) == 2


@pytest.mark.parametrize('direct,routed,refused', [(True, False, False), (False, True, False), (False, False, True)])
def test_stop_is_refused_only_when_no_path_reaches_the_next_canary(frontend, monkeypatch, direct, routed, refused):
    seen = []
    monkeypatch.setattr(accept, 'canary_answers', lambda url, expected, _timeout: seen.append((url, expected)) or direct)
    def probe(*_args, url, expected, **_kwargs):
        seen.append((url, expected))
        if not routed:
            raise accept.ProbeRefused('authenticated-traffic-refused')
    monkeypatch.setattr(accept, 'probe', probe)
    if refused:
        with pytest.raises(accept.Refusal, match='canary-unreachable'):
            frontend.admit_canary('https://next.example/', 200)
    else:
        frontend.admit_canary('https://next.example/', 200)
    assert set(seen) == {('https://next.example/', 200)}


@pytest.mark.parametrize('idle', ['no-parameters', 'no-frontend', 'stopped'])
def test_canary_check_never_blocks_a_repair_of_a_stopped_transport(frontend, monkeypatch, idle):
    monkeypatch.setattr(accept, 'canary_answers', lambda *_args: pytest.fail('nothing serves users'))
    if idle == 'no-parameters':
        monkeypatch.setattr(accept, 'read_parameters', lambda: None)
    elif idle == 'no-frontend':
        monkeypatch.setattr(frontend, 'frontends', list)
    else:
        monkeypatch.setattr(accept, 'fields', lambda unit: state('inactive', 'enabled'))
    frontend.admit_canary('https://next.example/', 200)


@pytest.mark.parametrize('case', ['admitted', 'open-outer', 'malformed'])
def test_outer_canary_action_changes_no_state(parameter_area, monkeypatch, capsys, case):
    import io
    _root, state_root, _actual, uid, _gid = parameter_area
    outer = outer_module(parameter_area, monkeypatch)
    with core.Transaction(state_root, uid=uid) as tx:
        tx.record('accepted.json', receipt())
        if case == 'open-outer':
            tx.record('outer.json', {'schema': 1, 'receipt': receipt(), 'consumer_receipt': None})
    before = {path.name: path.read_bytes() for path in state_root.glob('*.json')}
    calls = []
    monkeypatch.setattr(outer.adapter(), 'admit_canary', lambda *args: calls.append(args))
    monkeypatch.setattr(outer, 'read_parameters', lambda: parameters('context-a'))
    monkeypatch.setattr(sys, 'argv', ['outer', 'canary'])
    request = {'probe_url': 'https://next.example/', 'expected_status': 200}
    if case == 'malformed':
        request.pop('expected_status')
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(request).encode())))
    if case == 'malformed':
        with pytest.raises(core.Refusal, match='canary-invalid'):
            outer.main()
    else:
        outer.main()
        assert json.loads(capsys.readouterr().out) == {'admitted': True}
    assert calls == ([('https://next.example/', 200)] if case == 'admitted' else [])
    assert {path.name: path.read_bytes() for path in state_root.glob('*.json')} == before


@pytest.mark.parametrize('name', ['rollback-config.yml', 'rollback-xray.yml'])
def test_refused_operator_rollback_reports_its_category(name):
    root = Path(__file__).resolve().parents[2]
    command, report = yaml.safe_load((root / 'ansible/playbooks' / name).read_text())[0]['tasks'][:2]
    assert command['failed_when'] is False and command['no_log'] is True
    assert report['when'] == command['register'] + '.rc != 0' and 'runtime-warning' in report['ansible.builtin.fail']['msg']


def test_begin_asks_for_the_canary_before_it_records_or_stops_anything():
    root = Path(__file__).resolve().parents[2]
    tasks = yaml.safe_load((root / 'ansible/roles/transport-egress/tasks/begin.yml').read_text())[0]['block']
    assert tasks[0]['ansible.builtin.command']['argv'][-1] == 'canary'
    assert 'ansible.builtin.fail' in tasks[1]
    assert 'vpn_device_revocation | default(none) is none' in tasks[0]['when']


def test_operator_rollback_asks_for_the_canary_before_the_transaction_stops_anything(monkeypatch):
    import transport_runtime_rollback as rollback
    asked = []
    monkeypatch.setattr(rollback.Adapter, 'validate', lambda self: None)
    monkeypatch.setattr(rollback, 'gateway_units', list)
    monkeypatch.setattr(rollback.Adapter, 'admit_canary', lambda self, *args: asked.append(args))
    rollback.RollbackAdapter([], 'https://canary.example', 204, 10, {}).validate()
    assert asked == [('https://canary.example', 204)]


@pytest.mark.parametrize('unchanged', [False, True])
def test_asset_refresh_asks_for_the_canary_only_before_a_real_change(parameter_area, monkeypatch, unchanged):
    import io
    import transport_runtime_validate as validation
    root, _state_root, _actual, uid, _gid = parameter_area
    calls = []

    class Recorded(core.Transaction):
        def unchanged(self, candidates, *, pending=False):
            return unchanged

        def recover(self, adapter):
            return False

        def apply(self, candidates, adapter, *, check=False):
            calls.append('apply')
            return {'status': 'accepted', 'changed': not unchanged}

    request = {'install_dir': str(root / 'assets'), 'candidate_dir': str(root / 'candidate'),
               'desired': {'geoip.dat': 'a' * 64, 'geosite.dat': 'b' * 64}}
    monkeypatch.setattr(sys, 'argv', ['accept', '--refresh-assets'])
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(request).encode())))
    monkeypatch.setattr(accept.os, 'geteuid', lambda: 0)
    monkeypatch.setattr(accept, 'Transaction', lambda path, **kwargs: Recorded(path, uid=uid, **kwargs))
    monkeypatch.setattr(accept, 'read_parameters', lambda: parameters('context-a'))
    monkeypatch.setattr(accept, 'restore_points', lambda candidates: candidates)
    monkeypatch.setattr(accept, 'omit_absent_subtrees', lambda candidates, _tx: candidates)
    monkeypatch.setattr(validation, 'recover_validation', lambda _tx: None)
    monkeypatch.setattr(accept.Adapter, 'admit_canary', lambda self, *args: calls.append(args))
    accept.main()
    assert calls == ([] if unchanged else [('https://context-a.example/canary', 204)]) + ['apply']
