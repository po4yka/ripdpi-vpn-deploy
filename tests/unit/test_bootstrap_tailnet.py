"""Bootstrap input and transport boundaries; no provider or guest mutation."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/bootstrap-tailnet.py"


@pytest.fixture
def controller(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("bootstrap_tailnet", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def inputs(tmp_path):
    root = tmp_path.resolve()
    key = root / "identity"
    generated = subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
        capture_output=True, timeout=10, check=False,
    )
    assert generated.returncode == 0
    public = key.with_suffix(".pub").read_text().split()
    known_hosts = root / "known_hosts"
    known_hosts.write_text(f"[192.0.2.10]:2222 {public[0]} {public[1]}\n")
    inventory = root / "inventory.ini"
    inventory.write_text(
        "[vpn]\nnode-one ansible_host=192.0.2.10 ansible_user=deploy ansible_port=2222"
        " provider=upcloud env=prod vpn_build_environment='\"prod\"'\n"
        f"[vpn:vars]\nansible_ssh_private_key_file={key}\n"
    )
    config = {
        "schema_version": 3,
        "inventory_path": str(inventory),
        "inventory_section": "vpn",
        "policy_approval": None,
        "environment": "prod",
        "build_environment": "prod",
        "provider": "upcloud",
        "inventory_alias": "node-one",
        "public_address": "192.0.2.10",
        "ssh_port": 2222,
        "host_key_sha256": hashlib.sha256(base64.b64decode(public[1])).hexdigest(),
        "public_sources": ["198.51.100.10"],
        "approved_sources": ["100.64.0.10", "fd7a:115c:a1e0::10"],
        "source_revision": "a" * 40,
        "deployable_digest": "b" * 64,
        "known_hosts": str(known_hosts),
        "cleanup_manifest": None,
        "output": str(root / "handoff.json"),
    }
    path = root / "config.json"
    path.write_text(json.dumps(config))
    path.chmod(0o600)
    return root, inventory, path, config


def load(controller, inputs, monkeypatch, **changes):
    root, inventory, path, config = inputs
    config["inventory_path"] = str(inventory)
    config.update(changes)
    path.write_text(json.dumps(config))
    directory = root / "frozen"
    directory.mkdir(mode=0o700)
    monkeypatch.setattr(controller.deploy, "source_identity", lambda *a, **kw: {
        "DEPLOY_SOURCE_REVISION": "a" * 40, "DEPLOYABLE_SOURCE_DIGEST": "b" * 64,
    })
    return controller.load_inputs({
        "BOOTSTRAP_TARGET": "node-one", "TAILNET_BOOTSTRAP_CONFIG": str(path),
        "PATH": os.environ["PATH"], "HOME": str(root),
    }, directory)


def test_fresh_node_inputs_freeze_public_transport_and_one_host_key(controller, inputs, monkeypatch):
    selected = load(controller, inputs, monkeypatch)
    assert selected.host["transport"] == selected.host["address"] == "192.0.2.10"
    assert selected.host["key"] != str(inputs[0] / "identity")
    command = selected.ssh
    for option in ("ProxyCommand=none", "ControlMaster=no", "IdentityAgent=none",
                   "StrictHostKeyChecking=yes", "HostKeyAlgorithms=ssh-ed25519"):
        assert option in command
    assert "198.51.100.10" not in " ".join(command)
    assert selected.config["approved_sources"] == inputs[3]["approved_sources"]
    assert not Path(selected.config["output"]).exists()


def test_observer_uses_its_own_inventory_section_and_fence(controller, inputs, monkeypatch):
    inventory = inputs[1]
    inventory.write_text(inventory.read_text().replace("[vpn]", "[observability-kuma]"))
    selected = load(controller, inputs, monkeypatch, inventory_section="observability-kuma")
    assert selected.host["name"] == "node-one"
    assert "StrictHostKeyChecking=yes" in selected.ssh
    inventory.write_text(inventory.read_text() + "# changed after selection\n")
    with pytest.raises(controller.deploy.DeployError):
        for fence in selected.fences:
            controller.deploy.verify_input_fence(fence)


@pytest.mark.parametrize("section", ["vpn-observability-control", "all", "", None])
def test_unsupported_inventory_section_refuses(controller, inputs, monkeypatch, section):
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch, inventory_section=section)


@pytest.mark.parametrize("section", ["vpn", "observability-kuma"])
def test_host_in_other_section_refuses(controller, inputs, monkeypatch, section):
    inventory = inputs[1]
    other = "observability-kuma" if section == "vpn" else "vpn"
    inventory.write_text(inventory.read_text().replace("[vpn]", f"[{other}]"))
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch, inventory_section=section)


@contextlib.contextmanager
def refused_as(controller, category):
    """load_inputs hides the specific refusal behind one category; the chained cause names it."""
    with pytest.raises(controller.BootstrapError, match="bootstrap-inputs-refused") as refusal:
        yield
    assert str(refusal.value.__context__) == category


def _egress_inventory(inventory, provider="egress-proxy"):
    inventory.write_text(inventory.read_text().replace("[vpn]", "[egress]").replace("provider=upcloud", f"provider={provider}"))


def test_egress_node_is_admitted_as_production_with_its_router_provider(controller, inputs, monkeypatch):
    _egress_inventory(inputs[1])
    selected = load(controller, inputs, monkeypatch, inventory_section="egress", provider="egress-proxy")
    assert selected.host["name"] == "node-one"
    assert selected.fences[-1] is not None and len(selected.fences) == 4  # no cleanup fence in production
    assert selected.config["observer_firewall"] is None


def test_payload_origin_is_admitted_as_production_on_hetzner(controller, inputs, monkeypatch):
    inputs[1].write_text(inputs[1].read_text().replace("[vpn]", "[payload-origin]").replace("provider=upcloud", "provider=hetzner"))
    selected = load(controller, inputs, monkeypatch, inventory_section="payload-origin", provider="hetzner")
    assert selected.host["name"] == "node-one"
    assert len(selected.fences) == 4  # no cleanup fence in production


@pytest.mark.parametrize(("provider", "changes"), [("upcloud", {}), ("egress-proxy", {}),
                                                   ("hetzner", {"environment": "payload"})])
def test_payload_origin_refuses_other_providers_and_environments(controller, inputs, monkeypatch, provider, changes):
    inputs[1].write_text(inputs[1].read_text().replace("[vpn]", "[payload-origin]").replace("provider=upcloud", f"provider={provider}"))
    with refused_as(controller, "target-invalid"):
        load(controller, inputs, monkeypatch, inventory_section="payload-origin", provider=provider, **changes)


@pytest.mark.parametrize("provider", ["upcloud", "vultr", "scaleway", "hetzner"])
def test_egress_refuses_vpn_providers(controller, inputs, monkeypatch, provider):
    _egress_inventory(inputs[1], provider)
    with refused_as(controller, "target-invalid"):
        load(controller, inputs, monkeypatch, inventory_section="egress", provider=provider)


@pytest.mark.parametrize("section", ["vpn", "observability-kuma"])
def test_vpn_sections_refuse_the_egress_provider(controller, inputs, monkeypatch, section):
    inventory = inputs[1]
    inventory.write_text(inventory.read_text().replace("[vpn]", f"[{section}]").replace("provider=upcloud", "provider=egress-proxy"))
    with refused_as(controller, "target-invalid"):
        load(controller, inputs, monkeypatch, inventory_section=section, provider="egress-proxy")


@pytest.mark.parametrize(("changes", "category"), [
    ({"environment": "ci-staging-abc", "build_environment": "ci-staging-abc"}, "target-invalid"),
    ({"environment": "ci-staging-abc", "cleanup_manifest": "/private/manifest.json"}, "target-invalid"),
    ({"environment": "test"}, "target-invalid"),
    ({"cleanup_manifest": "/private/manifest.json"}, "unexpected-cleanup-manifest"),
    ({"build_environment": "staging"}, "lifecycle-classification-invalid"),
], ids=["ci-staging", "ci-staging-manifest", "non-prod-environment", "prod-manifest", "non-prod-build"])
def test_egress_refuses_disposable_or_manifest_lifecycle(controller, inputs, monkeypatch, changes, category):
    _egress_inventory(inputs[1])
    with refused_as(controller, category):
        load(controller, inputs, monkeypatch, inventory_section="egress", provider="egress-proxy", **changes)


def test_egress_refuses_the_observer_firewall_variable(controller, inputs, monkeypatch):
    inventory = inputs[1]
    _egress_inventory(inventory)
    inventory.write_text(inventory.read_text().replace(" provider=", " observability_kuma_guest_firewall='{}' provider=", 1))
    with refused_as(controller, "observer-firewall-invalid"):
        load(controller, inputs, monkeypatch, inventory_section="egress", provider="egress-proxy")


@pytest.mark.parametrize("variables", ["provider=upcloud", "env=test"])
def test_egress_host_variables_must_pair_with_the_router_provider(controller, inputs, monkeypatch, variables):
    # The config says egress-proxy/prod; the inventory host itself says otherwise.
    inventory = inputs[1]
    _egress_inventory(inventory)
    key = variables.partition("=")[0]
    inventory.write_text(inventory.read_text().replace(f"{key}={'egress-proxy' if key == 'provider' else 'prod'}", variables))
    with refused_as(controller, "egress-pairing-invalid"):
        load(controller, inputs, monkeypatch, inventory_section="egress", provider="egress-proxy")


@pytest.mark.parametrize("selector", ["relative", "symlink", "old-schema"])
def test_inventory_path_and_schema_are_explicit(controller, inputs, monkeypatch, selector):
    changes = {}
    if selector == "relative":
        changes["inventory_path"] = "inventory.ini"
    elif selector == "symlink":
        link = inputs[0] / "inventory-link.ini"
        link.symlink_to(inputs[1])
        changes["inventory_path"] = str(link)
    else:
        changes["schema_version"] = 2
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch, **changes)


@pytest.mark.usefixtures("stub_tofu_backend")
def test_named_permanent_workspace_keeps_identity(controller, inputs, monkeypatch):
    """Consume the real renderer's typed label through the bootstrap parser."""
    spec = importlib.util.spec_from_file_location(
        "inventory_test_helpers", ROOT / "tests/unit/test_render_inventory.py",
    )
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    root, environment = helpers._isolated_inventory_repo(inputs[0] / "renderer")
    tfvars = root / "terraform/providers/upcloud/environments/test.tfvars"
    tfvars.rename(tfvars.with_name("p0-upcloud.tfvars"))
    fixture = json.loads((ROOT / "tests/fixtures/tf-output-sample.json").read_text())
    fixture["server_hostname"]["value"] = "node-one"
    fixture["server_ipv4"]["value"] = "192.0.2.10"
    fixture["service_ipv4"]["value"] = "192.0.2.10"
    fixture_path = inputs[0] / "terraform-output.json"
    fixture_path.write_text(json.dumps(fixture))
    helpers._build_terraform_stub(inputs[0] / "renderer/bin", fixture_path)
    environment.update(
        HOSTS="upcloud:p0-upcloud", ENV="p0-upcloud",
        ANSIBLE_SSH_PRIVATE_KEY_FILE=str(inputs[0] / "identity"),
    )
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=environment, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    rendered = root / "ansible/inventory/generated.ini"
    selected = load(
        controller, (inputs[0], rendered, inputs[2], inputs[3]), monkeypatch,
        environment="p0-upcloud",
    )
    assert selected.config["environment"] == "p0-upcloud"
    assert selected.config["build_environment"] == "prod"
    assert selected.config["cleanup_manifest"] is None


@pytest.mark.parametrize("build_environment", ["staging", "", "prod\n", "prod\x00"])
def test_named_workspace_cannot_infer_permanent_class(controller, inputs, monkeypatch, build_environment):
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch, build_environment=build_environment)


def test_inventory_build_environment_must_match(controller, inputs, monkeypatch):
    inputs[1].write_text(inputs[1].read_text().replace("'\"prod\"'", "'\"staging\"'"))
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch)


@pytest.mark.parametrize(("document", "accepted"), [
    (b"provisioned_by=cloud-init\nnext_stage=ansible\nbuild_env=prod\n", True),
    (b"build_env=staging\n", False),
    (b"build_env=prod\nbuild_env=prod\n", False),
    (b"next_stage=ansible\n", False),
])
def test_guest_build_marker_has_one_matching_value(controller, monkeypatch, document, accepted):
    probe = controller.module("tailnet_bootstrap_probe")
    paths = []
    def read_marker(path, limit):
        paths.append((path, limit))
        return document
    monkeypatch.setattr(probe, "read", read_marker)
    if accepted:
        probe.validate_build_environment("prod")
    else:
        with pytest.raises(probe.ProbeError, match="build-environment-mismatch"):
            probe.validate_build_environment("prod")
    assert paths == [(Path("/etc/vpn-build-id"), 4096)]


def test_installer_real_ansible_preserves_local_delegation(controller, inputs, monkeypatch):
    """Exercise Ansible variable precedence, not package or guest acceptance."""
    selected = load(controller, inputs, monkeypatch)
    key = selected.directory / "identity with spaces"
    key.write_bytes(Path(selected.host["key"]).read_bytes())
    key.chmod(0o600)
    host = {**selected.host, "key": str(key)}
    ssh = controller.inspection.ssh_command(host, selected.known_hosts)
    ssh[1:1] = ["-o", "HostKeyAlgorithms=ssh-ed25519"]
    project = inputs[0] / "project"
    playbooks = project / "ansible/playbooks"
    playbooks.mkdir(parents=True)
    (project / "ansible/ansible.cfg").write_text("[defaults]\n")
    expected_ssh = ['ConnectionAttempts=3' if value == 'ConnectionAttempts=1' else value for value in ssh]
    transport = controller.deploy.transport_variables(host, expected_ssh)
    # Only the three multiplexing options differ (plus the shared master's keepalive); the socket path is random.
    strict_arguments = transport.pop("ansible_ssh_args")
    option = "-o ControlPath=none -o ControlMaster=no -o ControlPersist=no"
    assert strict_arguments.count(option) == 1
    before, after = strict_arguments.split(option)
    replaced = ("ansible_ssh_args[before | length:ansible_ssh_args | length - after | length] is "
                + "match('^-o ControlPath=/[^ ]*/vb-ssh-[^ /]+/%C -o ControlMaster=auto -o ControlPersist=300"
                + " -o ServerAliveInterval=15 -o ServerAliveCountMax=20$')")
    play = [{"hosts": "vpn", "gather_facts": False,
             "vars": {"expected_transport": transport, "before": before, "after": after},
             "tasks": [
                 {"name": "Keep every pinned connection value on the selected node",
                  "ansible.builtin.assert": {"that": [
                      "hostvars[inventory_hostname][item.key] | string == item.value | string"]},
                  "loop": "{{ expected_transport | dict2items }}"},
                 {"name": "Change only the multiplexing options of the strict command",
                  "ansible.builtin.assert": {"that": [
                      "ansible_ssh_args.startswith(before)", "ansible_ssh_args.endswith(after)", replaced]}},
                 {"name": "Run the real source validator on the controller",
                  "ansible.builtin.command": {
                      "argv": [sys.executable, str(ROOT / "scripts/tailnet-validate-sources.py")],
                      "stdin": "{{ tailnet_management.approved_sources | to_json }}"},
                  "delegate_to": "localhost", "become": False, "changed_when": False}]}]
    (playbooks / "bootstrap-tailnet.yml").write_text(json.dumps(play))
    bin_dir = inputs[0] / "bin"
    bin_dir.mkdir()
    executable = bin_dir / "ansible-playbook"
    # Match the existing real-Ansible deploy tests: accidental SSH/sudo must
    # fail before any network or privilege operation, rather than be mocked OK.
    executable.write_text(f"""#!{sys.executable}
import runpy
from ansible.plugins.connection.ssh import Connection
from ansible.plugins.become.sudo import BecomeModule
def forbidden(*args, **kwargs):
    raise AssertionError('local delegation attempted SSH or sudo')
Connection._run = forbidden
BecomeModule.build_become_command = forbidden
runpy.run_module('ansible.cli.playbook', run_name='__main__')
""")
    executable.chmod(0o700)
    environment = controller.deploy.execution_environment(project, selected.directory)
    environment.update(PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
                       HOME=str(inputs[0]), LANG="en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8",
                       LC_ALL="en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8")
    selected = selected._replace(host=host, ssh=ssh, environment=environment)
    monkeypatch.setattr(controller, "ROOT", project)
    monkeypatch.setattr(controller, "_installed", lambda *_: "ready")

    controller._install(selected)
    assert 'ConnectionAttempts=1' in selected.ssh


def test_installer_failure_preserves_child_diagnostics_without_enrollment_key(
    controller, inputs, monkeypatch, capfd,
):
    """Exercise real process output at the failed installer boundary."""
    credential = "tskey-auth-fixture_never_log"
    monkeypatch.setenv("TAILSCALE_AUTH_KEY", credential)
    selected = load(controller, inputs, monkeypatch)
    project = inputs[0] / "installer-project"
    (project / "ansible/playbooks").mkdir(parents=True)
    bin_dir = inputs[0] / "installer-bin"
    bin_dir.mkdir()
    executable = bin_dir / "ansible-playbook"
    executable.write_text(f"""#!{sys.executable}
import os
import sys
assert 'TAILSCALE_AUTH_KEY' not in os.environ
print('fixture-copy-failure', flush=True)
print('fixture-copy-context', file=sys.stderr, flush=True)
raise SystemExit(2)
""")
    executable.chmod(0o700)
    environment = {**selected.environment,
                   "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}
    selected = selected._replace(environment=environment)
    monkeypatch.setattr(controller, "ROOT", project)

    with pytest.raises(controller.BootstrapError, match="bootstrap-installation-failed"):
        controller._install(selected)

    output = capfd.readouterr()
    assert output.out == ""
    assert "fixture-copy-failure" in output.err
    assert "fixture-copy-context" in output.err
    assert credential not in output.out + output.err


@pytest.mark.parametrize("changes", [
    {"inventory_alias": "other"}, {"public_address": "192.0.2.11"},
    {"ssh_port": True}, {"source_revision": "c" * 40},
    {"host_key_sha256": "0" * 64}, {"public_sources": ["0.0.0.0/0"]},
    {"approved_sources": ["100.64.0.10/32"]}, {"extra": "unknown"},
    {"environment": "ci-staging-test", "cleanup_manifest": None}, {"provider": "vultr"},
])
def test_invalid_inputs_refuse_before_guest_commands(controller, inputs, monkeypatch, changes):
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch, **changes)
    assert not (inputs[0] / "handoff.json").exists()


@pytest.mark.parametrize("variables", [" provider=upcloud env=ci-staging-test", " provider=vultr env=prod", ""])
def test_config_must_match_inventory_provider_and_environment(controller, inputs, monkeypatch, variables):
    inventory = inputs[1]
    inventory.write_text(inventory.read_text().replace(" provider=upcloud env=prod", variables))
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch)
    assert not (inputs[0] / "handoff.json").exists()


def test_existing_output_is_not_overwritten(controller, inputs, monkeypatch):
    output = inputs[0] / "handoff.json"
    output.write_text("user-owned")
    output.chmod(0o600)
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch)
    assert output.read_text() == "user-owned"


@pytest.mark.parametrize("field", ["ANSIBLE_LIMIT", "TAILNET_BOOTSTRAP_CONFIG", "TAILSCALE_AUTH_KEY"])
def test_make_never_expands_bootstrap_input(controller, tmp_path, field):
    marker = tmp_path / "expanded"
    result = subprocess.run(
        ["make", "bootstrap-tailnet", f"{field}=$(shell touch {marker})"],
        cwd=ROOT, env={"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]},
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode != 0
    assert not marker.exists()


def capability(controller, selected, *, status="pending"):
    nonce = "d" * 32
    return {"status": status, "changed": status == "pending", "nonce": nonce,
            "generation": controller.tailnet.RECOVERY_GENERATION,
            "binding_sha256": hashlib.sha256(controller.tailnet._canonical_bytes(controller._binding(selected))).hexdigest(),
            "lease": {"boot_id": "12345678-1234-4234-9234-123456789abc", "started_ms": 1000, "deadline_ms": 301000},
            "node": {"id": "node-id", "hostname": "vpn-enroll-" + nonce,
                     "ipv4": "100.64.1.9", "ipv6": "fd7a:115c:a1e0::9"}}


def execution_fixture(controller, inputs, monkeypatch):
    import bootstrap_readiness
    selected = load(controller, inputs, monkeypatch)
    pending = capability(controller, selected)
    contexts = [
        {"user": "deploy", "host": source, "addr": source, "laddr": address, "lport": 2222}
        for source, address in (("198.51.100.10", "192.0.2.10"), ("100.64.0.10", "100.64.1.9"))
    ]
    monkeypatch.setattr(bootstrap_readiness, "wait_for_bootstrap", lambda *a, **kw: None)
    monkeypatch.setattr(controller.deploy, "require_recovery_foundation", lambda *a, **kw: None)
    monkeypatch.setattr(controller, "_installed", lambda *a: "ready")
    monkeypatch.setattr(controller, "_probe", lambda *a, **kw: contexts[0])
    monkeypatch.setattr(controller, "_proofs", lambda *a: contexts)
    return selected, pending, contexts


def test_bootstrap_publishes_only_after_external_commit(controller, inputs, monkeypatch):
    selected, pending, contexts = execution_fixture(controller, inputs, monkeypatch)
    actions = []
    def rpc(_inputs, action, **values):
        actions.append(action)
        if action == "status": return {"status": "idle"}
        if action == "enroll":
            assert values["auth_key"] == "tskey-auth-fixture_key"
            return pending
        assert action == "confirm" and values["contexts"] == contexts
        assert not Path(selected.config["output"]).exists()
        return capability(controller, selected, status="configured")
    monkeypatch.setattr(controller, "_rpc", rpc)
    result = controller.run(selected, "tskey-auth-fixture_key")
    assert result["status"] == "configured" and result["vpn_acceptance"] == "not-performed"
    assert actions == ["status", "enroll", "confirm"]
    output = Path(selected.config["output"])
    assert output.stat().st_mode & 0o777 == 0o600
    assert json.loads(output.read_text())["contexts"] == contexts
    assert "tskey-auth" not in output.read_text()


def test_lost_confirm_reply_reconciles_without_logout(controller, inputs, monkeypatch):
    selected, pending, _ = execution_fixture(controller, inputs, monkeypatch)
    actions = []
    def rpc(_inputs, action, **values):
        actions.append(action)
        if action == "status":
            return {"status": "idle"} if len(actions) == 1 else capability(controller, selected, status="configured")
        if action == "enroll": return pending
        if action == "confirm": raise controller.BootstrapError("lost-reply")
        raise AssertionError("confirmed identity must not be rolled back")
    monkeypatch.setattr(controller, "_rpc", rpc)
    assert controller.run(selected, "tskey-auth-fixture_key")["status"] == "configured"
    assert actions == ["status", "enroll", "confirm", "status"]


def test_failed_path_proof_requests_rollback_and_publishes_nothing(controller, inputs, monkeypatch):
    selected, pending, _ = execution_fixture(controller, inputs, monkeypatch)
    actions = []
    def rpc(_inputs, action, **values):
        actions.append(action)
        if action == "status": return {"status": "idle"} if len(actions) == 1 else pending
        if action == "enroll": return pending
        assert action == "rollback" and values["capability"] == pending
        return {"status": "rolled_back"}
    monkeypatch.setattr(controller, "_rpc", rpc)
    def fail(*args): raise controller.BootstrapError("path-failed")
    monkeypatch.setattr(controller, "_proofs", fail)
    with pytest.raises(controller.BootstrapError, match="path-failed"):
        controller.run(selected, "tskey-auth-fixture_key")
    assert actions == ["status", "enroll", "status", "rollback"]
    assert not Path(selected.config["output"]).exists()


def test_handoff_publication_never_replaces_another_file(controller, inputs, monkeypatch):
    selected, _, contexts = execution_fixture(controller, inputs, monkeypatch)
    output = Path(selected.config["output"])
    output.write_text("another writer")
    with pytest.raises(FileExistsError):
        controller._publish(selected, capability(controller, selected, status="configured"), contexts, selected.output_parent_identity)
    assert output.read_text() == "another writer"
    assert not list(output.parent.glob(".bootstrap-*"))


def test_probe_decodes_kernel_ipv4_and_ipv6_words(controller):
    probe = controller.module("tailnet_bootstrap_probe")
    assert probe.decode_endpoint("0100007F:0016") == ("127.0.0.1", 22)
    assert probe.decode_endpoint("00000000000000000000000001000000:0016") == ("::1", 22)


@pytest.mark.parametrize("reply_kind,flags,reply_sequence,error", [(3, 0, 1, False), (2, 0, 1, True), (3, 0x10, 1, True), (3, 0, 2, True)])
def test_empty_netfilter_dump_requires_complete_kernel_reply(controller, monkeypatch, reply_kind, flags, reply_sequence, error):
    import struct
    probe = controller.module("tailnet_bootstrap_probe")
    requests = []
    class Channel:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def settimeout(self, value): assert value == 3
        def bind(self, address): assert address == (0, 0)
        def getsockname(self): return 1234, 0
        def sendto(self, payload, address): requests.append(payload)
        def recvmsg(self, limit):
            return struct.pack("=IHHII", 20, reply_kind, flags, reply_sequence, 1234) + bytes(4), [], 0, (0, 0)
    monkeypatch.setattr(probe.os, "urandom", lambda n: bytes([1, 0, 0, 0]))
    monkeypatch.setattr(probe.socket, "AF_NETLINK", 16, raising=False)
    monkeypatch.setattr(probe.socket, "socket", lambda *args: Channel())
    if error:
        with pytest.raises(probe.ProbeError): probe.nftables_empty()
    else:
        assert probe.nftables_empty() is True
    assert struct.unpack_from("=IHHII", requests[0])[1:3] == (0xA01, 0x301)


@pytest.mark.parametrize("extra", [None, {"table": {"family": "ip", "name": "foreign"}},
    {"chain": {"family": "ip", "table": "filter", "name": "INPUT"}}])
def test_preinstall_inert_baseline_uses_the_complete_ruleset(controller, monkeypatch, extra):
    import tailnet_bootstrap_probe as probe
    entries = [{"table": {"family": family, "name": name, "handle": number}}
               for number, (family, name) in enumerate(
                   [(family, name) for family in ("ip", "ip6") for name in ("filter", "nat")], 1)]
    if extra:
        entries.append(extra)
    monkeypatch.setattr(probe, "nftables_empty", lambda: False)
    calls = []
    def command(argv):
        calls.append(argv)
        return json.dumps({"nftables": [{"metainfo": {"version": "fixture"}}, *entries]}).encode()
    monkeypatch.setattr(probe, "command", command)
    assert probe.empty_firewall_baseline() is (extra is None)
    assert calls == [["nft", "-j", "list", "ruleset"]]


def test_preinstall_truly_empty_kernel_needs_no_nft_binary(controller, monkeypatch):
    import tailnet_bootstrap_probe as probe
    monkeypatch.setattr(probe, "nftables_empty", lambda: True)
    monkeypatch.setattr(probe, "command", lambda _: pytest.fail("unexpected subprocess"))
    assert probe.empty_firewall_baseline() is True


@pytest.mark.parametrize("consumer", ["probe", "adapter"])
@pytest.mark.parametrize("fault", [None, "enabled", "edited", "duplicate", "status", "substate",
                                      "missing-template", "unsafe-config", "other-active", "command-failed",
                                      "replacement-unit", "drop-in", "transient", "reload", "unit-owner",
                                      "modified-helper", "diversion", "unsafe-helper"])
def test_packaged_disabled_ufw_oneshot_keeps_foreign_firewall_guards(
    controller, monkeypatch, tmp_path, consumer, fault,
):
    import tailnet_bootstrap_probe as probe
    import tailnet_firewall as firewall

    content = b"ENABLED=no\n"
    if fault == "enabled":
        content = b"ENABLED=yes\n"
    elif fault == "duplicate":
        content += b"ENABLED=no\n"
    packaged_content = content
    if fault == "edited":
        content += b"# local change\n"
    calls = []
    unit = tmp_path / "usr/lib/systemd/system/ufw.service"
    unit.parent.mkdir(parents=True)
    unit.write_bytes(b"[Service]\nType=oneshot\nExecStart=/lib/ufw/ufw-init start quiet\n")
    (tmp_path / "lib").symlink_to("usr/lib", target_is_directory=True)
    helper = tmp_path / "usr/lib/ufw/ufw-init"
    helper.parent.mkdir()
    helper.write_bytes(b"#!/bin/sh\nexit 0\n")
    template = tmp_path / "usr/share/ufw/ufw.conf"
    template.parent.mkdir(parents=True)
    template.write_bytes(packaged_content)
    if fault == "replacement-unit":
        replacement = tmp_path / "etc/systemd/system/ufw.service"
        replacement.parent.mkdir(parents=True)
        replacement.write_bytes(unit.read_bytes())

    def read(path, *_):
        if path == tmp_path / "etc/ufw/ufw.conf":
            if fault == "unsafe-config":
                raise probe.ProbeError("unsafe-input")
            return content
        if path == helper and fault == "unsafe-helper":
            raise probe.ProbeError("unsafe-input")
        return path.read_bytes()

    def command(argv):
        calls.append(argv)
        if argv[0] == "systemctl":
            if "--value" not in argv:
                properties = {"ActiveState": "active", "SubState": "exited",
                              "FragmentPath": "/usr/lib/systemd/system/ufw.service",
                              "DropInPaths": "", "Transient": "no", "NeedDaemonReload": "no"}
                changes = {"substate": ("SubState", "running"), "transient": ("Transient", "yes"),
                           "reload": ("NeedDaemonReload", "yes"),
                           "replacement-unit": ("FragmentPath", "/etc/systemd/system/ufw.service"),
                           "drop-in": ("DropInPaths", "/etc/systemd/system/ufw.service.d/local.conf")}
                if fault in changes:
                    name, value = changes[fault]
                    properties[name] = value
                return "".join(f"{name}={value}\n" for name, value in properties.items()).encode()
            active = argv[2] == "ufw.service" or (fault == "other-active" and argv[2] == "firewalld.service")
            return b"active\n" if active else b"inactive\n"
        if argv[0] == "dpkg-query":
            if fault == "command-failed":
                raise probe.ProbeError("probe-command-failed")
            assert argv == ["dpkg-query", "-L", "ufw"]
            paths = b"/lib/ufw/ufw-init\n"
            if fault != "unit-owner":
                paths += b"/lib/systemd/system/ufw.service\n"
            if fault != "missing-template":
                paths += b"/usr/share/ufw/ufw.conf\n"
            return paths
        if argv[0] == "dpkg-divert":
            return b"local diversion of /lib/ufw/ufw-init\n" if fault == "diversion" else b""
        if argv[0] == "dpkg":
            return b"??5?????? /lib/ufw/ufw-init\n" if fault == "modified-helper" else b""
        assert argv == ["ufw", "status"]
        return b"Status: active\n" if fault == "status" else b"Status: inactive\n"

    monkeypatch.setattr(probe, "read", read)
    if consumer == "probe":
        operation = lambda: probe.validate_firewall_services(root=tmp_path, runner=command)
        error = probe.ProbeError
    else:
        operation = firewall.Firewall(root=tmp_path, command=command)._preflight
        error = firewall.domain.Refusal
    if fault:
        with pytest.raises(error, match="foreign-firewall"):
            operation()
    else:
        assert operation() is None
        assert ["ufw", "status"] in calls


@pytest.mark.parametrize("address,expected", [
    ("192.0.2.10", "192.0.2.10"),
    ("fd7a:115c:a1e0::10", "fd7a:115c:a1e0::10"),
    ("::ffff:192.0.2.10", "192.0.2.10"),
])
def test_proc_socket_identity_normalizes_dual_stack_ipv4(controller, address, expected):
    import ipaddress
    import struct
    import tailnet_bootstrap_probe as probe
    packed = ipaddress.ip_address(address).packed
    rendered = "".join(f"{struct.unpack('=I', packed[offset:offset + 4])[0]:08X}" for offset in range(0, len(packed), 4))
    assert probe.decode_endpoint(rendered + ":08AE") == (expected, 2222)


@pytest.mark.parametrize("fault", [None, "foreign-table", "foreign-chain", "runtime-rule", "fragment", "service"])
def test_owned_preinstall_rejects_runtime_drift_before_installation(controller, monkeypatch, fault):
    import tailnet_bootstrap_probe as probe
    binding = {"ssh_port": 22}
    main = (b"#!/usr/sbin/nft -f\n# Managed by Ansible role `firewall`.\n"
            b'table inet filter {\ninclude "/etc/nftables.d/vpn-tailnet-ssh-sets.nft"\n'
            b'chain input { type filter hook input priority 0; policy drop;\n'
            b'iifname "tailscale0" tcp dport 22 ip saddr @vpn_tailnet_ssh_v4 accept\n'
            b'iifname "tailscale0" tcp dport 22 ip6 saddr @vpn_tailnet_ssh_v6 accept\n'
            b'iifname "tailscale0" tcp dport 22 drop\n}\n}\n')
    fragment = controller.tailnet.canonical_sources_fragment(["100.64.0.10"]).encode()
    if fault == "fragment":
        fragment += b'include "/foreign.nft"\n'
    monkeypatch.setattr(probe, "read", lambda path, *args: main if str(path).endswith('nftables.conf') else fragment)
    canonical = [{"table": {"family": "inet", "name": "filter"}}]
    extra = {
        "foreign-table": {"table": {"family": "inet", "name": "foreign"}},
        "foreign-chain": {"chain": {"family": "inet", "table": "filter", "name": "foreign"}},
        "runtime-rule": {"rule": {"family": "inet", "table": "filter", "chain": "input", "expr": [{"accept": None}]}},
    }.get(fault)
    calls = []
    def command(argv, **kwargs):
        calls.append((argv, kwargs))
        if argv[0] == "systemctl":
            return b"ActiveState=failed\nUnitFileState=enabled\n" if fault == "service" else b"ActiveState=active\nUnitFileState=enabled\n"
        if argv[0] == "nft":
            return json.dumps({"nftables": canonical + ([extra] if extra else [])}).encode()
        assert argv[0] == "unshare" and "--net" in argv
        assert fragment in kwargs["input_data"] and b"include" not in kwargs["input_data"]
        return json.dumps({"nftables": canonical}).encode()
    monkeypatch.setattr(probe, "command", command)
    parser = controller.module("tailnet-network-guest").canonical_fragment
    if fault:
        with pytest.raises(probe.ProbeError):
            probe.validate_owned_firewall(binding, fragment_parser=parser)
    else:
        probe.validate_owned_firewall(binding, fragment_parser=parser)
        assert [argv[0] for argv, _ in calls] == ["systemctl", "nft", "unshare"]
    assert all(argv[0] in {"systemctl", "nft", "unshare"} for argv, _ in calls)


def test_preinstall_payload_loads_shared_parser_without_guest_install(controller, inputs, monkeypatch):
    import ast
    import sys
    selected = load(controller, inputs, monkeypatch)
    def remote(_inputs, _host, _command, payload):
        import zlib
        wrapper = ast.parse(payload)
        token = ast.literal_eval(wrapper.body[1].value.args[0].args[0].args[0])
        assert len(payload) < 65536
        payload = zlib.decompress(base64.b64decode(token))
        assert b"package_version='1.104.4'" in payload
        program = ast.parse(payload)
        # Inspect the source payload without invoking the remote host probe.
        program.body.pop()
        marker_check = program.body.pop()
        assert isinstance(marker_check, ast.Expr)
        assert marker_check.value.func.id == "validate_build_environment"
        assert ast.literal_eval(marker_check.value.args[0]) == "prod"
        prefix = ast.unparse(program).encode()
        fragment = controller.tailnet.canonical_sources_fragment(["100.64.0.10"]).encode()
        result = subprocess.run([sys.executable, "-I", "-B", "-S", "-"],
            input=prefix + b"\nassert fragment_parser(" + repr(fragment).encode() + b")\n",
            capture_output=True, timeout=10, check=False)
        assert result.returncode == 0, result.stderr.decode()
        return {"user": "deploy", "host": "198.51.100.10", "addr": "198.51.100.10", "laddr": "192.0.2.10", "lport": 2222}
    monkeypatch.setattr(controller, "_remote", remote)
    assert controller._probe(selected, selected.host, preinstall=True)["lport"] == 2222


@pytest.mark.parametrize(("change", "allowed"), [
    ({}, True),
    ({"owner": "other: /usr/bin/tailscale"}, False),
    ({"version": "1.101.0"}, False),
    ({"daemon": "active"}, False),
    ({"identity": True}, False),
    ({"executable": "/usr/local/bin/tailscale"}, False),
    ({"package_version": None}, False),
])
def test_preinstall_resumes_only_pinned_identity_free_package(controller, monkeypatch, change, allowed):
    import stat
    from types import SimpleNamespace
    import tailnet_bootstrap_probe as probe

    values = {"owner": "tailscale: /usr/bin/tailscale", "version": "1.102.3",
              "daemon": "inactive", "identity": False,
              "executable": "/usr/bin/tailscale", "package_version": "1.102.3"}
    values.update(change)
    calls = []
    def command(argv):
        calls.append(argv)
        if argv[:2] == ["dpkg-query", "-S"]:
            return values["owner"].encode()
        if argv[:2] == ["dpkg-query", "-W"]:
            return values["version"].encode()
        assert argv[0] == "systemctl"
        return values["daemon"].encode()
    monkeypatch.setattr(probe, "command", command)
    monkeypatch.setattr(probe.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1, stdout=b"", stderr=b""))
    monkeypatch.setattr(probe.Path, "lstat", lambda *_: SimpleNamespace(st_mode=stat.S_IFREG | 0o755, st_uid=0))
    monkeypatch.setattr(probe.os.path, "lexists", lambda *_: values["identity"])
    operation = lambda: probe.preflight_tailnet_command(probe.Path(values["executable"]), values["package_version"])
    if allowed:
        operation()
        assert len(calls) == 3
    else:
        with pytest.raises(probe.ProbeError):
            operation()


@pytest.mark.parametrize(("state", "change", "allowed"), [
    ("NeedsLogin", {}, True), ("Running", {}, False),
    ("NeedsLogin", {"owner": "other: /usr/bin/tailscale"}, False),
    ("NeedsLogin", {"version": "1.101.0"}, False),
    ("NeedsLogin", {"executable": "/usr/local/bin/tailscale"}, False),
])
def test_preinstall_existing_daemon_requires_needs_login_package(controller, monkeypatch, state, change, allowed):
    import stat
    from types import SimpleNamespace
    import tailnet_bootstrap_probe as probe

    values = {"owner": "tailscale: /usr/bin/tailscale", "version": "1.102.3",
              "executable": "/usr/bin/tailscale", **change}
    calls = []
    def command(argv):
        calls.append(argv)
        assert argv[0] == "dpkg-query", "a NeedsLogin daemon must not be inspected as inactive"
        return (values["owner"] if argv[1] == "-S" else values["version"]).encode()
    monkeypatch.setattr(probe.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=json.dumps({"BackendState": state}).encode(), stderr=b""))
    monkeypatch.setattr(probe.Path, "lstat", lambda *_: SimpleNamespace(st_mode=stat.S_IFREG | 0o755, st_uid=0))
    monkeypatch.setattr(probe, "command", command)
    operation = lambda: probe.preflight_tailnet_command(probe.Path(values["executable"]), "1.102.3")
    if allowed:
        operation()
        assert len(calls) == 2
    else:
        with pytest.raises(probe.ProbeError):
            operation()


@pytest.mark.parametrize(("present", "allowed"), [
    (set(), True), ({"/var/lib/tailscale/tailscaled.state"}, False),
    ({"/usr/bin/tailscale", "/var/lib/tailscale/tailscaled.state"}, True),
])
def test_preinstall_refuses_leftover_identity_without_command(controller, monkeypatch, present, allowed):
    import tailnet_bootstrap_probe as probe

    checked = []
    monkeypatch.setattr(probe.os.path, "lexists", lambda path: str(path) in present)
    monkeypatch.setattr(probe, "preflight_tailnet_command", lambda executable, _version: checked.append(str(executable)))
    if allowed:
        probe.preflight_tailnet_commands("1.102.3")
        assert checked == sorted(present - {"/var/lib/tailscale/tailscaled.state"})
    else:
        with pytest.raises(probe.ProbeError):
            probe.preflight_tailnet_commands("1.102.3")


def test_cleanup_authority_is_rechecked_before_each_host_write(controller, inputs, monkeypatch):
    selected, pending, _ = execution_fixture(controller, inputs, monkeypatch)
    monkeypatch.setattr(controller, "_installed", lambda *_: "absent")
    events = []
    def cleanup(config, host):
        events.append("cleanup")
        if events.count("install"):
            raise controller.BootstrapError("cleanup-ownership-refused")
        return []
    monkeypatch.setattr(controller, "_cleanup_fences", cleanup)
    monkeypatch.setattr(controller, "_install", lambda *_: events.append("install"))
    monkeypatch.setattr(controller, "_rpc", lambda _inputs, action, **_values: (
        events.append(action), {"status": "idle"} if action == "status" else pending)[1])
    with pytest.raises(controller.BootstrapError, match="cleanup-ownership-refused"):
        controller.run(selected, "tskey-auth-fixture_key")
    # An expired manifest after installation stops the run before enrollment.
    assert events == ["cleanup", "cleanup", "install", "cleanup"]


def test_input_change_during_install_refuses_before_enrollment(controller, inputs, monkeypatch):
    selected, pending, _ = execution_fixture(controller, inputs, monkeypatch)
    monkeypatch.setattr(controller, "_installed", lambda *_: "absent")
    monkeypatch.setattr(controller, "_install", lambda *_: inputs[2].write_text("changed during installation"))
    actions = []
    def rpc(_inputs, action, **_values):
        actions.append(action)
        return pending
    monkeypatch.setattr(controller, "_rpc", rpc)
    with pytest.raises(controller.deploy.DeployError):
        controller.run(selected, "tskey-auth-fixture_key")
    assert actions == []
    assert not Path(selected.config["output"]).exists()


def test_preinstall_refusal_never_installs_or_enrolls(controller, inputs, monkeypatch):
    selected, _, _ = execution_fixture(controller, inputs, monkeypatch)
    monkeypatch.setattr(controller, "_installed", lambda *_: "absent")
    def refuse(*args, **kwargs):
        assert kwargs["preinstall"] is True
        raise controller.BootstrapError("bootstrap-remote-refused")
    monkeypatch.setattr(controller, "_probe", refuse)
    monkeypatch.setattr(controller, "_install", lambda *_: pytest.fail("installation after failed preflight"))
    monkeypatch.setattr(controller, "_rpc", lambda *a, **kw: pytest.fail("enrollment after failed preflight"))
    with pytest.raises(controller.BootstrapError, match="bootstrap-remote-refused"):
        controller.run(selected, "tskey-auth-fixture_key")
    assert not Path(selected.config["output"]).exists()


@pytest.mark.parametrize("already_configured", [False, True])
def test_source_change_during_proofs_refuses_commit_and_handoff(controller, inputs, monkeypatch, already_configured):
    selected, pending, contexts = execution_fixture(controller, inputs, monkeypatch)
    actions = []
    def proofs(*_):
        monkeypatch.setattr(controller.deploy, "source_identity", lambda *a, **kw: {
            "DEPLOY_SOURCE_REVISION": "c" * 40, "DEPLOYABLE_SOURCE_DIGEST": "b" * 64,
        })
        return contexts
    def rpc(_inputs, action, **_values):
        actions.append(action)
        if action == "status":
            if already_configured:
                return capability(controller, selected, status="configured")
            return {"status": "idle"} if len(actions) == 1 else pending
        if action == "enroll": return pending
        if action == "rollback": return {"status": "rolled_back"}
        return capability(controller, selected, status="configured")
    monkeypatch.setattr(controller, "_proofs", proofs)
    monkeypatch.setattr(controller, "_rpc", rpc)
    with pytest.raises(controller.BootstrapError, match="bootstrap-source-changed"):
        controller.run(selected, "tskey-auth-fixture_key")
    assert "confirm" not in actions
    assert ("rollback" in actions) is (not already_configured)
    assert not Path(selected.config["output"]).exists()


@pytest.mark.parametrize('limit,accepted', [(32768, False), (1_048_576, True)])
def test_inspect_has_an_explicit_large_output_boundary(controller, inputs, monkeypatch, limit, accepted):
    import bootstrap_readiness
    selected = load(controller, inputs, monkeypatch)
    def command(argv, **kwargs):
        import re
        marker = re.search('__VPN_REMOTE_STATUS_[0-9a-f]+__=', argv[-1])[0]
        assert kwargs['output_limit'] == limit+1024
        return 0, json.dumps({'policy': 'x'*40000}).encode()+b'\n'+marker.encode()+b'0\n'
    monkeypatch.setattr(bootstrap_readiness, 'run_command', command)
    operation = lambda: controller._remote(selected, selected.host, 'read-only', output_limit=limit)
    if accepted:
        assert len(operation()['policy']) == 40000
    else:
        with pytest.raises(controller.BootstrapError):
            operation()


def test_source_payload_roundtrips_and_respects_stdin_budget(controller):
    import ast
    import zlib
    source = b'# source-only payload\n'+b'x=1\n'*20000
    payload = controller._python_payload(source)
    assert len(payload) < 65536
    token = ast.literal_eval(ast.parse(payload).body[1].value.args[0].args[0].args[0])
    assert zlib.decompress(base64.b64decode(token)) == source



def test_permanent_scaleway_is_distinct_from_disposable_cleanup(controller, inputs, monkeypatch):
    inputs[1].write_text(inputs[1].read_text().replace('provider=upcloud env=prod', 'provider=scaleway env=p1-scaleway'))
    selected = load(controller, inputs, monkeypatch, provider='scaleway', environment='p1-scaleway')
    assert selected.config['provider'] == 'scaleway'
    assert selected.config['cleanup_manifest'] is None


def test_console_renderer_publishes_only_bound_public_capability(controller, inputs, monkeypatch):
    import ast
    import shlex
    import stat
    import time
    import zlib
    selected = load(controller, inputs, monkeypatch)
    renderer = controller.module('render-console-bootstrap')
    monkeypatch.setattr(renderer, 'bootstrap_module', lambda: controller)
    monkeypatch.setattr(controller, 'load_inputs', lambda *_: selected)
    root, _, bootstrap_path, _ = inputs
    output = root/'console-command'
    request = root/'console-request.json'
    request.write_text(json.dumps({'schema_version': 1, 'bootstrap_config': str(bootstrap_path),
        'hostname': selected.host['name'], 'root_filesystem_uuid': '00000000-0000-0000-0000-000000000001',
        'expires_at': int(time.time())+600, 'output': str(output)}))
    request.chmod(0o600)
    result = renderer.render({'CONSOLE_BOOTSTRAP_CONFIG': str(request)})
    assert result == {'status': 'rendered', 'execution': 'not-performed', 'network_changes': 'not-performed'}
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    expression = ast.parse(shlex.split(output.read_text())[-1]).body[-1].value.args[0].args[0].args[0]
    token = ast.literal_eval(expression)
    package = zlib.decompress(base64.b64decode(token))
    tree = ast.parse(package)
    bound = ast.literal_eval(tree.body[-1].value.args[0])
    assert bound['public_sources'] == selected.config['public_sources']
    assert bound['host_key_sha256'] == selected.config['host_key_sha256']
    assert bound['source_revision'] == selected.config['source_revision']
    assert len(bound['nonce']) == 32
    assert Path(selected.host['key']).read_bytes() not in package
    assert len(output.read_bytes()) < 65536


OBSERVER_INGRESS = {"address": "100.64.1.9", "sources": ["100.64.0.10", "100.64.0.11"]}
TELEGRAM = {"mode": "telegram", "resolvers": ["203.0.113.53", "198.51.100.53"],
            "telegram_network": "149.154.160.0/20"}


def observer_inventory(inputs, value):
    inventory = inputs[1]
    encoded = json.dumps(value, separators=(",", ":"))
    inventory.write_text(inventory.read_text().replace("[vpn]", "[observability-kuma]").replace(
        "vpn_build_environment", f"observability_kuma_guest_firewall='{encoded}' vpn_build_environment"))


def test_observer_guest_firewall_input_is_admitted_from_inventory(controller, inputs, monkeypatch):
    value = {"ingress": OBSERVER_INGRESS, "notification": TELEGRAM}
    observer_inventory(inputs, value)
    selected = load(controller, inputs, monkeypatch, inventory_section="observability-kuma")
    assert selected.config["observer_firewall"] == value


def test_enroll_sends_observer_guest_firewall(controller, inputs, monkeypatch):
    selected, pending, contexts = execution_fixture(controller, inputs, monkeypatch)
    assert selected.config["observer_firewall"] is None
    value = {"ingress": OBSERVER_INGRESS, "notification": TELEGRAM}
    selected.config["observer_firewall"] = value
    sent = {}
    def rpc(_inputs, action, **values):
        sent[action] = values
        if action == "status": return {"status": "idle"}
        if action == "enroll": return pending
        return capability(controller, selected, status="configured")
    monkeypatch.setattr(controller, "_rpc", rpc)
    controller.run(selected, "tskey-auth-fixture_key")
    assert sent["enroll"]["observer_firewall"] == value


def test_vpn_section_refuses_observer_guest_firewall(controller, inputs, monkeypatch):
    observer_inventory(inputs, {"ingress": OBSERVER_INGRESS, "notification": {"mode": "none"}})
    inputs[1].write_text(inputs[1].read_text().replace("[observability-kuma]", "[vpn]"))
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch)


@pytest.mark.parametrize("notification", [
    {"mode": "telegram", "resolvers": [], "telegram_network": "149.154.160.0/20"},
    {"mode": "telegram", "resolvers": ["0.0.0.0"], "telegram_network": "149.154.160.0/20"},
    {"mode": "telegram", "resolvers": ["2001:db8::53"], "telegram_network": "149.154.160.0/20"},
    {"mode": "telegram", "resolvers": ["203.0.113.53"], "telegram_network": "0.0.0.0/0"},
    {"mode": "telegram", "resolvers": ["203.0.113.53"], "telegram_network": "149.0.0.0/8"},
    {"mode": "telegram", "resolvers": ["169.254.169.254"], "telegram_network": "149.154.160.0/20"},
    {"mode": "telegram", "resolvers": ["127.0.0.53"], "telegram_network": "149.154.160.0/20"},
    {"mode": "telegram", "resolvers": ["203.0.113.53"], "telegram_network": ""},
    {"mode": "telegram", "resolvers": ["203.0.113.53"], "telegram_network": "149.154.160.1/20"},
    {"mode": "telegram", "resolvers": ["203.0.113.53"]},
    {"mode": "telegram"},
    {"mode": "email"},
])
def test_observer_guest_firewall_refuses_invalid_telegram_inputs(controller, inputs, monkeypatch, notification):
    observer_inventory(inputs, {"ingress": OBSERVER_INGRESS, "notification": notification})
    with pytest.raises(controller.BootstrapError):
        load(controller, inputs, monkeypatch, inventory_section="observability-kuma")


FOUNDATION_BINDING = {
    "inventory_alias": "node-one", "public_address": "192.0.2.10", "ssh_port": 2222,
    "public_sources": ["198.51.100.10"], "approved_sources": ["100.64.0.10"],
    "host_key_sha256": "c" * 64, "source_revision": "a" * 40, "deployable_digest": "b" * 64,
}


def _chain(ruleset, name):
    return ruleset.split(f"  chain {name} {{", 1)[1].split("\n  chain ", 1)[0]


def test_foundation_renders_observer_telegram_egress_only_in_telegram_mode(controller):
    import tailnet_firewall as firewall

    plain = firewall.foundation(FOUNDATION_BINDING).decode()
    none = firewall.foundation(
        FOUNDATION_BINDING, {"ingress": OBSERVER_INGRESS, "notification": {"mode": "none"}}).decode()
    telegram = firewall.foundation(
        FOUNDATION_BINDING, {"ingress": OBSERVER_INGRESS, "notification": TELEGRAM}).decode()
    ingress = ('    iifname "tailscale0" ip daddr 100.64.1.9 ip saddr { 100.64.0.10, 100.64.0.11 }'
               ' tcp dport 9444 accept')
    one_line = "  chain forward { type filter hook forward priority 0; policy drop; }"
    assert "9444" not in plain and "docker0" not in plain and one_line in plain
    assert ingress in _chain(none, "input").splitlines() and one_line in none and "docker0" not in none
    assert ingress in _chain(telegram, "input").splitlines()
    assert _chain(telegram, "forward").splitlines() == [
        " type filter hook forward priority 0; policy drop;",
        '    iifname "docker0" oifname != "docker0" ip daddr { 203.0.113.53, 198.51.100.53 }'
        + ' meta l4proto { tcp, udp } th dport 53 accept',
        "    # shortcut: pinned Telegram API network, widen if api.telegram.org moves.",
        '    iifname "docker0" oifname != "docker0" ip daddr 149.154.160.0/20 tcp dport 443 accept',
        '    oifname "docker0" ct state established,related accept',
        "  }",
    ]
    assert plain.replace(one_line, "") == none.replace(ingress + "\n", "").replace(one_line, "")


@pytest.mark.parametrize("observer", [
    {"ingress": OBSERVER_INGRESS, "notification": {"mode": "telegram", "resolvers": ["0.0.0.0"],
                                                   "telegram_network": "149.154.160.0/20"}},
    {"ingress": OBSERVER_INGRESS, "notification": {**TELEGRAM, "telegram_network": "0.0.0.0/0"}},
    {"ingress": {"address": "192.0.2.10", "sources": ["100.64.0.10"]}, "notification": {"mode": "none"}},
    {"ingress": {**OBSERVER_INGRESS, "sources": []}, "notification": {"mode": "none"}},
    {"ingress": OBSERVER_INGRESS},
])
def test_foundation_refuses_invalid_observer_firewall(controller, observer):
    import tailnet_firewall as firewall
    import tailnet_management as domain

    with pytest.raises(domain.Refusal, match="observer-firewall-invalid"):
        firewall.foundation(FOUNDATION_BINDING, observer)


@pytest.mark.parametrize("status", [0, 2, "interrupted"])
def test_installer_master_is_closed_before_the_first_strict_login(controller, inputs, monkeypatch, status):
    import bootstrap_readiness
    selected = load(controller, inputs, monkeypatch)
    events = []

    def installer(command, **kwargs):
        inventory = Path(command[command.index("-i") + 1]).read_text()
        arguments = next(line for line in inventory.splitlines() if line.startswith("ansible_ssh_args="))
        socket = Path(next(word for word in arguments.split() if word.startswith("ControlPath=")).split("=", 1)[1])
        assert socket.name == "%C" and socket.parent.stat().st_mode & 0o777 == 0o700
        events.append(("playbook", socket.parent))
        if status == "interrupted":
            raise TimeoutError("fixture")
        return status, b""

    def close(command):
        assert "ControlMaster=auto" in command and command[-2] == selected.host["transport"]
        events.append(("close", Path(next(word for word in command if word.startswith("ControlPath="))
                                     .split("=", 1)[1]).parent))

    def installed(current):
        assert {"ControlPath=none", "ControlMaster=no", "ControlPersist=no"} <= set(current.ssh)
        events.append(("strict", events[0][1].exists()))
        return "ready"

    monkeypatch.setattr(bootstrap_readiness, "run_command", installer)
    monkeypatch.setattr(controller.deploy, "close_master", close)
    monkeypatch.setattr(controller, "_installed", installed)
    if status:
        with pytest.raises(TimeoutError if status == "interrupted" else controller.BootstrapError):
            controller._install(selected)
    else:
        controller._install(selected)
    directory = events[0][1]
    assert events[:2] == [("playbook", directory), ("close", directory)]
    # A failed playbook stops before the status call; a passed one proves a fresh login after the socket is gone.
    assert events[2:] == ([] if status else [("strict", False)])
    assert not directory.exists()
