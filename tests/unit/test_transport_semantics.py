"""One validator owns relationships across every transport input boundary."""
from __future__ import annotations

import base64
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from transport_semantics import awg_errors, cohort_errors, generate_awg_shape, hysteria_errors, transport_errors

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/transport_semantics.py"


def key(value):
    return base64.b64encode(bytes([value]) * 32).decode()


def awg():
    return {"wire_profile": "awg-3.1-ranges-v1", "name": "awg0", "listen_port": 51820, "address_v4": "10.66.66.1/24",
            "address_v6": "fd42:42:42::1/64", "server_private_key": key(1), "jc": 4, "jmin": 40, "jmax": 70,
            "s1": 50, "s2": 100, "h1": '11', "h2": '12', "h3": '13', "h4": '14',
            "peers": [{"name": "device", "public_key": key(2), "preshared_key": key(3),
                       "allowed_ips": {"ipv4": "10.66.66.2/32", "ipv6": "fd42:42:42::2/128"}}]}


@pytest.mark.parametrize("refs", [None, ["device", "device"], ["missing"], [None], [{"secret": "marker"}]])
def test_incoherent_cohort_membership_is_rejected_without_values(refs):
    cohort = {"name": "technical", "port": 443, "flow_mode": "xtls-rprx-vision"}
    if refs is not None:
        cohort["clients"] = refs
    errors = cohort_errors({"clients": [{"name": "device", "short_id": "aabb"}], "cohorts": [cohort]})
    assert errors and "marker" not in json.dumps(errors)


def test_complete_known_cohort_membership_is_accepted():
    assert not cohort_errors({"clients": [{"name": "first", "short_id": "aa"}, {"name": "second", "short_id": "bb"}],
                              "cohorts": [{"name": "technical", "clients": ["second", "first"]}]})


def test_duplicate_client_names_cannot_resolve_an_ambiguous_cohort():
    raw = {"clients": [{"name": "sensitive-marker", "uuid": "first", "short_id": "aa"},
                       {"name": "sensitive-marker", "uuid": "second", "short_id": "bb"}],
           "cohorts": [{"name": "technical", "clients": ["sensitive-marker"]}]}
    assert cohort_errors(raw) == [("xray.clients", "duplicate name")]
    assert "sensitive-marker" not in json.dumps(cohort_errors(raw))
    result = subprocess.run([sys.executable, str(SCRIPT), "--section", "xray"],
                            input=json.dumps({"secrets": {"xray": raw},
                                              "context": {"vpn": {"enable_xray_reality": True}}}),
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 1 and "duplicate name" in result.stderr
    assert "sensitive-marker" not in result.stdout + result.stderr


@pytest.mark.parametrize("field,value", [("jmin", 71), ("h2", 11), ("h4", True), ("jc", -1),
                                         ("s3", 1), ("s4", -1), ("server_private_key", "sensitive-marker")])
def test_awg_parameter_and_key_failures_are_categorical(field, value):
    raw = awg()
    raw[field] = value
    errors = awg_errors({"instances": [raw]})
    assert errors and "sensitive-marker" not in json.dumps(errors)


@pytest.mark.parametrize("name", ["a" * 16, "../private-marker", "bad/name", "", {"private-marker": True}])
def test_effective_interface_name_uses_runtime_grammar(name):
    raw = awg()
    raw["name"] = name
    errors = awg_errors({"instances": [raw]})
    assert errors and "private-marker" not in json.dumps(errors)


@pytest.mark.parametrize("mutation", ["address", "prefix", "public-key", "preshared-key", "key-shape", "key-roles"])
def test_peer_claim_and_key_relationship_failures(mutation):
    raw = awg()
    peer = copy.deepcopy(raw["peers"][0])
    peer.update(name="other", public_key=key(4), preshared_key=key(5), allowed_ips={"ipv4": "10.66.66.3/32", "ipv6": "fd42:42:42::3/128"})
    if mutation == "address":
        peer["allowed_ips"]["ipv4"] = "10.66.66.2/32"
    elif mutation == "prefix":
        peer["allowed_ips"]["ipv4"] = "10.66.66.0/24"
    elif mutation == "key-shape":
        peer["public_key"] = "private-marker"
    elif mutation == "key-roles":
        peer["preshared_key"] = raw["server_private_key"]
    else:
        field = mutation.replace("-", "_")
        peer[field] = raw["peers"][0][field]
    raw["peers"].append(peer)
    errors = awg_errors({"instances": [raw]})
    assert errors and "private-marker" not in json.dumps(errors)


def test_explicit_routed_prefix_is_legal_but_colliding_device_is_not():
    raw = awg()
    raw["peers"][0].update(address_kind="routed", allowed_ips={"ipv4": "10.77.0.0/24"})
    assert not awg_errors({"instances": [raw]})
    raw["peers"].append({"name": "other", "public_key": key(4), "preshared_key": key(5),
                         "address_kind": "routed", "allowed_ips": {"ipv4": "10.77.0.2/32", "ipv6": "fd42:77::2/128"}})
    assert any("conflicting" in message for _, message in awg_errors({"instances": [raw]}))


def test_distinct_multi_instances_accept_the_same_effective_validation():
    first = {**awg(), "name": "awg-first", "listen_port": 51900}
    second = copy.deepcopy(first)
    second.update(name="awg-second", listen_port=51901, server_private_key=key(6), address_v4="10.77.0.1/24", address_v6="fd42:77::1/64")
    second["peers"][0].update(name="other", public_key=key(4), preshared_key=key(5), allowed_ips={"ipv4": "10.77.0.2/32", "ipv6": "fd42:77::2/128"})
    assert not awg_errors({"instances": [first, second]})
    second["peers"][0]["allowed_ips"] = first["peers"][0]["allowed_ips"]
    assert awg_errors({"instances": [first, second]})


@pytest.mark.parametrize("kind", ["404", "file", "string", "private-marker"])
def test_hysteria_accepts_only_owned_proxy_without_echo(kind):
    errors = hysteria_errors({"masquerade_type": kind, "masquerade_url": "https://owned.example"}, "https://owned.example")
    assert errors and "private-marker" not in json.dumps(errors)


@pytest.mark.parametrize("origin", ["http://owned.example", "https://name:private-marker@owned.example", "https://owned.example/path", "https://owned.example/#private-marker", "https://other.example"])
def test_hysteria_origin_and_ownership_are_shared(origin):
    errors = hysteria_errors({"masquerade_type": "proxy", "masquerade_url": origin}, "https://owned.example")
    assert errors and "private-marker" not in json.dumps(errors)


def test_owned_https_origin_has_positive_acceptance():
    assert not hysteria_errors({"masquerade_type": "proxy", "masquerade_url": "https://owned.example:8443"}, "https://owned.example:8443")


def test_disabled_transport_material_is_not_consulted():
    assert not transport_errors({"xray": "private-marker", "hysteria": "private-marker", "amneziawg_secrets": "private-marker"},
                                {"vpn": {"enable_xray_reality": False, "enable_nginx_xhttp": False,
                                         "enable_hysteria": False, "enable_amneziawg": False}})


def test_shared_cli_consumes_stdin_only_and_reports_categorical_fields():
    raw = awg()
    raw["peers"][0]["public_key"] = "sensitive-marker"
    result = subprocess.run([sys.executable, str(SCRIPT), "--section", "awg"],
                            input=json.dumps({"amneziawg_secrets": {"instances": [raw]}}), text=True,
                            capture_output=True, timeout=10)
    assert result.returncode == 1
    assert "amneziawg_secrets.instances.0.peers.0.public_key" in result.stderr
    assert "sensitive-marker" not in result.stdout + result.stderr


def test_early_controller_preflight_precedes_every_mutation_boundary(tmp_path):
    preflight = ROOT / "ansible/playbooks/tasks/transport-input-preflight.yml"
    tasks = yaml.safe_load(preflight.read_text())
    assert tasks[0]['ansible.builtin.import_tasks'] == 'device-runtime-context.yml'
    projection = yaml.safe_load((preflight.parent / 'device-runtime-context.yml').read_text())
    assert all(any(key in task for key in ('ansible.builtin.include_vars', 'ansible.builtin.set_fact',
                                          'ansible.builtin.command')) for task in projection)
    for command in (task for task in projection if 'ansible.builtin.command' in task):
        assert command['delegate_to'] == 'localhost' and command['become'] is False
        assert command['changed_when'] is False and command['check_mode'] is False
    task = next(task for task in tasks if 'ansible.builtin.command' in task)
    assert task["delegate_to"] == "localhost" and task["become"] is False
    assert task["check_mode"] is False and task["no_log"] is True
    assert "always" in task["tags"] and "stdin" in task["ansible.builtin.command"]
    site = yaml.safe_load((ROOT / "ansible/playbooks/site.yml").read_text())[0]
    toggles, inputs = [task for task in site["pre_tasks"] if "ansible.builtin.assert" not in task][:2]
    assert toggles["ansible.builtin.import_tasks"] == "tasks/vpn-toggle-preflight.yml"
    assert inputs["ansible.builtin.import_tasks"] == "tasks/transport-input-preflight.yml"
    rotation = yaml.safe_load((ROOT / "ansible/playbooks/rotate-credentials.yml").read_text())[0]
    assert rotation["pre_tasks"][0]["ansible.builtin.import_tasks"] == "tasks/exact-node.yml"
    assert all(task.get("ansible.builtin.import_tasks") in {"tasks/exact-node.yml", "tasks/vpn-toggle-preflight.yml"}
               or "ansible.builtin.assert" in task
               for task in rotation["pre_tasks"])
    assert not rotation.get("roles")
    assert rotation["tasks"][0]["ansible.builtin.import_tasks"] == "tasks/transport-input-preflight.yml"
    for role in ("xray", "hysteria", "amneziawg"):
        tasks = yaml.safe_load((ROOT / "ansible/roles" / role / "tasks/enable.yml").read_text())
        position = next(index for index, task in enumerate(tasks)
                        if "transport-input-preflight.yml" in task.get("ansible.builtin.import_tasks", ""))
        assert all("ansible.builtin.assert" in task for task in tasks[:position])


@pytest.mark.parametrize("input_kind", ["accepted", "empty-membership", "duplicate-client-name", "odd-short-id", "alias-short-id", "crossed-key", "missing-pair"])
@pytest.mark.parametrize("check_mode", [False, True])
def test_actual_controller_preflight_preserves_before_mutation_and_check_mode(tmp_path, input_kind, check_mode):
    marker = tmp_path / "mutation"
    valid = input_kind in ("accepted", "empty-membership")
    xray = {"clients": [{"name": "device", "uuid": "00000000-0000-4000-8000-000000000001", "short_id": "aa"}],
            "cohorts": [{"name": "technical", "clients": [] if input_kind == "empty-membership" else ["device"]}]}
    if input_kind != "missing-pair":
        sample = yaml.safe_load((ROOT / "tests/fixtures/secrets-sample.yml").read_text())["xray"]
        xray.update({key: sample[key] for key in ("reality_private_key", "reality_public_key")})
    if input_kind == "crossed-key":
        xray["reality_public_key"] = base64.urlsafe_b64encode(bytes(range(32, 64))).decode().rstrip("=")
    if input_kind == "duplicate-client-name":
        xray["clients"].append({"name": "device", "uuid": "00000000-0000-4000-8000-000000000002", "short_id": "bb"})
    if input_kind == "odd-short-id":
        xray["clients"][0]["short_id"] = "abc"
    if input_kind == "alias-short-id":
        xray["clients"].append({"name": "second", "uuid": "00000000-0000-4000-8000-000000000002", "short_id": "AA00"})
        xray["cohorts"].append({"name": "second", "clients": ["second"]})
    play = tmp_path / "preflight.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False, "become": False,
        "vars": {"ansible_python_interpreter": sys.executable, "role_path": str(ROOT / "ansible/roles/xray"),
                 "transport_input_sections": ["xray"], "xray": xray, "vpn": {"enable_xray_reality": True, "enable_hysteria": False, "enable_amneziawg": False}},
        "tasks": [{"ansible.builtin.import_tasks": str(ROOT / "ansible/playbooks/tasks/transport-input-preflight.yml")},
                  {"name": "Confirm retired cohort cannot reopen the implicit listener",
                   "ansible.builtin.assert": {"that": ["not vpn.enable_xray_reality", "xray.cohorts == []"]},
                   "when": input_kind == "empty-membership"},
                  {"name": "Publish mutation marker", "ansible.builtin.copy": {"dest": str(marker), "content": "mutated"}}],
    }]))
    argv = ["ansible-playbook", "-i", "localhost,", str(play)]
    if check_mode:
        argv.append("--check")
    result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    assert (result.returncode == 0) is valid, result.stdout + result.stderr
    assert marker.exists() is (valid and not check_mode)
    if not valid:
        assert "Publish mutation marker" not in result.stdout
    assert "Traceback" not in result.stdout + result.stderr


@pytest.mark.parametrize("prefix", [1, True, ["sensitive-marker"], {"sensitive-marker": True}])
def test_peer_cidr_types_refuse_before_native_render(prefix):
    raw = awg()
    raw["peers"][0]["allowed_ips"]["ipv4"] = prefix
    errors = awg_errors({"instances": [raw]})
    assert errors and "sensitive-marker" not in json.dumps(errors)


def test_duplicate_cohort_names_remain_rejected_by_every_semantic_consumer():
    raw = {"clients": [{"name": "device", "short_id": "aabb"}], "cohorts": [
        {"name": "same", "clients": ["device"]}, {"name": "same", "clients": ["device"]}]}
    assert ("xray.cohorts", "duplicate name") in cohort_errors(raw)


def test_native_provisioning_is_version_pinned_and_precedes_selected_tests():
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    steps = workflow["jobs"]["native-runtime"]["steps"]
    build = next(index for index, task in enumerate(steps) if task.get("run") == "make native-transport-semantics-build")
    run = next(index for index, task in enumerate(steps)
               if task.get("name") == "Execute native tests with UID and GID capabilities")
    assert "make $NATIVE_GOALS" in steps[run]["run"]
    assert build < run
    script = (ROOT / "scripts/build-native-transport-semantics.sh").read_text()
    assert "f0488797bd269a238af3fdeedb07560c27c806984980c6ea2bd7d73963723274" in script
    assert "sha256sum -c -" in script and "GOTOOLCHAIN=local" in script
    assert (script.index('git -C "$destination" rev-parse HEAD')
            < script.index('python3 "$corrected_build" prepare')
            < script.index('python3 "$corrected_build" test-checksums')
            < script.index('make -B -C "${native_root}/amneziawg-go-')
            < script.index('python3 "$corrected_build" publish'))
    for field in ("amneziawg_go_commit", "amneziawg_tools_commit"):
        assert yaml.safe_load((ROOT / "secrets/prod.secrets.example.yaml").read_text())[field] in steps[run]["run"]


@pytest.mark.parametrize('parameter', ['i1', 'i2', 'i3', 'i4', 'i5'])
def test_default_i_parameters_refuse_before_effective_normalization(parameter):
    from awg_device_binding import BindingError, resolve_binding
    from test_awg_device_binding import document
    from transport_semantics import effective_awg_instances
    doc = document()
    context = {'amneziawg': {parameter: '<b 0x01>'}}
    with pytest.raises(ValueError):
        effective_awg_instances(doc['amneziawg_secrets'], context.get('amneziawg'), context.get('amneziawg_cohort'))
    with pytest.raises(BindingError, match='invalid-awg-contract'):
        resolve_binding(doc, context, 'device0', 'upcloud:fixture', 'awg0')


@pytest.mark.parametrize('parameter', ['i1', 'i2', 'i3', 'i4', 'i5'])
def test_cohort_signature_requires_reviewed_source_and_is_not_dropped(parameter):
    from awg_device_binding import BindingError, resolve_binding
    from test_awg_device_binding import document
    from transport_semantics import RANGE_SOURCE, RANGE_TOOLS
    doc = document()
    context = {'amneziawg_cohort': {parameter: '<b 0x01>'}}
    with pytest.raises(BindingError, match='invalid-awg-contract'):
        resolve_binding(doc, context, 'device0', 'upcloud:fixture', 'awg0')
    doc.update(amneziawg_go_commit=RANGE_SOURCE, amneziawg_tools_commit=RANGE_TOOLS)
    assert resolve_binding(doc, context, 'device0', 'upcloud:fixture', 'awg0').instance[parameter] == '<b 0x01>'


@pytest.mark.parametrize('parameter', ['s3', 's4'])
def test_role_default_nonzero_arm64_unsupported_parameters_refuse(parameter):
    assert awg_errors({'instances': [awg()]}, {parameter: 1})


def test_unknown_cohort_fields_are_not_silently_discarded():
    from transport_semantics import effective_awg_instances
    with pytest.raises(ValueError, match='unsupported-awg-policy'):
        effective_awg_instances({'instances': [awg()]}, cohort={'unknown_wire_field': 1})


def test_explicit_empty_membership_represents_retired_cohort():
    assert not cohort_errors({'clients': [{'name': 'device', 'short_id': 'aa'}],
                              'cohorts': [{'name': 'retired', 'clients': []}]})


@pytest.mark.parametrize('case', ['valid', 'both', 'fallback', 'wrong-first', 'duplicate', 'ip', 'email', 'ca'])
def test_managed_public_tls_has_one_bounded_authority(case):
    from transport_semantics import xhttp_errors
    frontend = {'server_name': 'site.example.test', 'acme': {
        'email': 'operator@example.test', 'domains': ['site.example.test', 'www.example.test']}}
    if case == 'both':
        frontend['key_pem'] = 'private-marker'
    elif case == 'fallback':
        frontend['fallback_enabled'] = True
    elif case == 'wrong-first':
        frontend['acme']['domains'].reverse()
    elif case == 'duplicate':
        frontend['acme']['domains'] *= 2
    elif case == 'ip':
        frontend['acme']['domains'].append('192.0.2.1')
    elif case == 'email':
        frontend['acme']['email'] = 'private-marker'
    elif case == 'ca':
        frontend['acme']['ca'] = 'private-marker'
    errors = xhttp_errors({'xray': {'xhttp_path': '/4b8e2c1d'}, 'nginx_xhttp': frontend}, {})
    assert bool(errors) is (case != 'valid')
    assert 'private-marker' not in json.dumps(errors)


@pytest.mark.parametrize('realm', [False, True])
def test_native_acme_cannot_supply_realm_pem_authority(realm):
    document = {'hysteria': {'acme': {'domains': ['site.example.test'], 'email': 'operator@example.test'}}}
    errors = transport_errors(document, {'vpn': {'enable_hysteria_realm': realm}}, sections=[])
    assert errors == ([('hysteria.acme', 'Realm requires supplied PEM authority; native ACME cannot supply it')]
                      if realm else [])


@pytest.mark.parametrize('nginx_enabled,hysteria_enabled', [(False, False), (False, True), (True, False), (True, True)])
def test_native_acme_listener_conflict_requires_both_active_transports(nginx_enabled, hysteria_enabled):
    document = {
        'hysteria': {'server_name': 'h2.example.test', 'masquerade_url': 'https://site.example.test', 'acme': {
            'domains': ['h2.example.test'], 'email': 'operator@example.test'}},
        'nginx_xhttp': {'server_name': 'site.example.test', 'acme': {
            'domains': ['site.example.test'], 'email': 'operator@example.test'}},
    }
    errors = transport_errors(document, {'vpn': {
        'enable_nginx_xhttp': nginx_enabled, 'enable_hysteria': hysteria_enabled}}, sections=['hysteria'])
    conflict = ('hysteria.acme', 'native HTTP-01 requires its own public TCP/80 listener')
    assert (conflict in errors) is (nginx_enabled and hysteria_enabled)


GENERATED_SHAPE = {"listen_port": 23817, "jc": 5, "jmin": 31, "jmax": 118, "s1": 37, "s2": 121}


def test_generated_awg_shapes_are_bounded_admitted_and_distinct():
    shapes = [generate_awg_shape() for _ in range(200)]
    for shape in shapes:
        assert list(shape) == ["listen_port", "jc", "jmin", "jmax", "s1", "s2"]
        assert 20000 <= shape["listen_port"] <= 32767
        assert 3 <= shape["jc"] <= 8 and 20 <= shape["jmin"] <= 80
        assert shape["jmin"] + 20 <= shape["jmax"] <= shape["jmin"] + 200
        assert 15 <= shape["s1"] <= 150 and 15 <= shape["s2"] <= 150
        assert 148 + shape["s1"] != 92 + shape["s2"]
        assert not awg_errors({"instances": [{**awg(), **shape}]}, production=True)
    assert len({tuple(shape.values()) for shape in shapes}) >= 199


def test_generator_draws_again_after_equal_sizes_and_after_the_published_set(monkeypatch):
    offsets = iter([0, 0, 0, 44, 100, 20, 1, 10, 35, 85, 0, 0, 0, 0, 0, 0])
    monkeypatch.setattr("transport_semantics.secrets.randbelow", lambda _bound: next(offsets))
    assert generate_awg_shape() == {"listen_port": 20000, "jc": 3, "jmin": 20, "jmax": 40, "s1": 15, "s2": 15}
    assert next(offsets, None) is None


def test_generator_cli_prints_one_yaml_mapping():
    result = subprocess.run([sys.executable, str(SCRIPT), "--generate-awg-shape"], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0 and not result.stderr
    shape = yaml.safe_load(result.stdout)
    assert not awg_errors({"instances": [{**awg(), **shape}]}, production=True)


@pytest.mark.parametrize(("change", "refused"), [
    ({}, ["amneziawg_secrets.instances.0.listen_port", "amneziawg_secrets.instances.0"]),
    ({"listen_port": 23817}, ["amneziawg_secrets.instances.0"]),
    ({"jc": 5, "jmin": 31, "jmax": 118, "s1": 37, "s2": 121}, ["amneziawg_secrets.instances.0.listen_port"]),
    ({"listen_port": 23817, "s2": 101}, ["amneziawg_secrets.instances.0"]),
    ({"listen_port": 23817, "jc": 5, "jmin": 31, "jmax": 118}, ["amneziawg_secrets.instances.0"]),
    ({"listen_port": 23817, "jmax": 71, "s2": 101}, []),
    (GENERATED_SHAPE, []),
], ids=["published-port-and-set", "published-set", "published-port", "published-junk", "published-padding",
        "junk-and-padding-differ", "generated"])
def test_production_refuses_the_published_port_and_value_set(change, refused):
    raw = {**awg(), **change}
    assert not awg_errors({"instances": [raw]})
    assert not transport_errors({"amneziawg_secrets": {"instances": [raw]}}, {"env": "staging"})
    errors = transport_errors({"amneziawg_secrets": {"instances": [raw]}}, {"env": "prod"})
    assert [path for path, _ in errors] == refused
    named = {"env": "p2-workspace", "build_environment": "prod"}
    assert transport_errors({"amneziawg_secrets": {"instances": [raw]}}, named) == errors
    assert all("then redeliver every device configuration" in message for _, message in errors)


def test_production_refuses_the_implicit_fallback_but_admits_a_cohort_set():
    raw = {key: value for key, value in awg().items() if key not in ("jc", "jmin", "jmax", "s1", "s2")}
    raw["listen_port"] = 23817
    document = {"instances": [raw]}
    assert not awg_errors(document)
    assert [path for path, _ in awg_errors(document, production=True)] == ["amneziawg_secrets.instances.0"]
    cohort = {"jc": 4, "jmin": 10, "jmax": 50, "s1": 0, "s2": 0}
    assert not awg_errors(document, None, cohort, production=True)


@pytest.mark.parametrize(("env", "accepted"), [("prod", False), ("staging", True), (None, True)])
def test_actual_controller_preflight_applies_production_awg_rules(tmp_path, env, accepted):
    marker = tmp_path / "mutation"
    variables = {"ansible_python_interpreter": sys.executable, "role_path": str(ROOT / "ansible/roles/amneziawg"),
                 "transport_input_sections": ["awg"], "amneziawg_secrets": {"instances": [awg()]},
                 "vpn": {"enable_xray_reality": False, "enable_hysteria": False, "enable_amneziawg": True}}
    if env:
        variables["env"] = env
    play = tmp_path / "preflight.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False, "become": False, "vars": variables,
        "tasks": [{"ansible.builtin.import_tasks": str(ROOT / "ansible/playbooks/tasks/transport-input-preflight.yml")},
                  {"name": "Publish mutation marker", "ansible.builtin.copy": {"dest": str(marker), "content": "mutated"}}],
    }]))
    result = subprocess.run(["ansible-playbook", "-i", "localhost,", str(play)], capture_output=True, text=True, timeout=30)
    assert (result.returncode == 0) is accepted, result.stdout + result.stderr
    assert marker.exists() is accepted


def test_preflight_requires_both_reality_keys_only_for_enabled_reality():
    document = {"xray": {"clients": []}}
    context = {"vpn": {"enable_xray_reality": True}, "require_reality_pair": True}
    errors = transport_errors(document, context, sections=["xray"])
    assert [path for path, _ in errors] == ["xray.reality_private_key"]
    context["vpn"]["enable_xray_reality"] = False
    assert not transport_errors(document, context, sections=["xray"])
