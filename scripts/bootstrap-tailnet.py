#!/usr/bin/env python3
"""Establish one restricted Tailnet path through pinned public OpenSSH."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import zlib
from contextlib import suppress
from typing import NamedTuple

import yaml

import fleet_inspection as inspection
import tailnet_management as tailnet
import tofu_state

ROOT = Path(__file__).resolve().parents[1]
_VPN_PROVIDERS = frozenset({"upcloud", "vultr", "scaleway"})
SECTION_PROVIDERS = {"vpn": _VPN_PROVIDERS, "observability-kuma": _VPN_PROVIDERS,
                     "egress": frozenset({"egress-proxy"}), "payload-origin": frozenset({"hetzner"})}
CONFIG_FIELDS = {
    "schema_version", "environment", "build_environment", "provider", "inventory_alias",
    "inventory_path", "inventory_section",
    "public_address", "ssh_port", "host_key_sha256", "public_sources",
    "approved_sources", "source_revision", "deployable_digest", "known_hosts",
    "cleanup_manifest", "output", "policy_approval",
}


def module(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / (name + ".py"))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


deploy = module("deploy-controller")


class BootstrapError(ValueError):
    """Categorical refusal; private input and child output never escape."""


class Inputs(NamedTuple):
    config: dict
    host: dict
    ssh: list
    known_hosts: Path
    environment: dict
    directory: Path
    fences: list
    output_parent_identity: tuple


def _addresses(values, *, tailnet_only=False):
    if tailnet_only:
        return tailnet.validate_sources(values)
    if not isinstance(values, list) or not 1 <= len(values) <= 8:
        raise BootstrapError("public-sources-invalid")
    result = []
    for value in values:
        try:
            address = ipaddress.ip_address(value)
        except (ValueError, TypeError):
            raise BootstrapError("public-sources-invalid") from None
        if (not isinstance(value, str) or value != str(address) or address.is_unspecified
                or address.is_multicast or address.is_loopback or address.is_link_local
                or address in (tailnet.TAILNET_V4 if address.version == 4 else tailnet.TAILNET_V6)
                or value in result):
            raise BootstrapError("public-sources-invalid")
        result.append(value)
    return result


def _output_path(value):
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise BootstrapError("output-path-invalid")
    path = Path(value)
    if any(part in (".", "..") for part in path.parts) or os.path.lexists(path):
        raise BootstrapError("output-path-unavailable")
    # Freeze the physical parent; the publisher reopens and compares its inode.
    parent = path.parent.resolve(strict=True)
    for directory in (parent, *parent.parents):
        info = directory.lstat()
        sticky_root = info.st_uid == 0 and info.st_mode & stat.S_ISVTX
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.geteuid())
                or (info.st_mode & 0o022 and not sticky_root)):
            raise BootstrapError("output-parent-unsafe")
    info = parent.stat()
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise BootstrapError("output-parent-unsafe")
    return parent / path.name


def _pin(config, host, directory, environment):
    original = Path(config["known_hosts"])
    raw, fence = deploy.read_fenced_input(original)
    source = deploy.private_file(directory / "known-hosts-source", raw)
    lookup = host["alias"] if host["port"] == 22 else f"[{host['alias']}]:{host['port']}"
    found = inspection.bounded_command(
        ["ssh-keygen", "-F", lookup, "-f", str(source)], environment=environment,
    ).decode().splitlines()
    keys = set()
    for line in found:
        if line.startswith("#"):
            continue
        fields = line.split()
        if len(fields) >= 3 and fields[1] == "ssh-ed25519":
            keys.add(fields[2])
    if len(keys) != 1:
        raise BootstrapError("single-host-key-required")
    key = next(iter(keys))
    try:
        digest = hashlib.sha256(base64.b64decode(key, validate=True)).hexdigest()
    except ValueError:
        raise BootstrapError("host-key-invalid") from None
    if digest != config["host_key_sha256"]:
        raise BootstrapError("host-key-mismatch")
    return deploy.private_file(directory / "known-hosts", f"{lookup} ssh-ed25519 {key}\n".encode()), fence


def _cleanup_fences(config, host):
    path = config["cleanup_manifest"]
    if not config["environment"].startswith("ci-staging-"):
        if path is not None:
            raise BootstrapError("unexpected-cleanup-manifest")
        return []
    if not isinstance(path, str) or not Path(path).is_absolute():
        raise BootstrapError("cleanup-manifest-required")
    if config["provider"] == "scaleway":
        raise BootstrapError("disposable-provider-unsupported")
    guard = module("staging-cleanup-guard" if config["provider"] == "upcloud" else "vultr-staging-cleanup-guard")
    try:
        manifest = guard.load_manifest(
            Path(path), expected_provider=config["provider"],
            expected_environment=config["environment"],
        ) if config["provider"] == "upcloud" else guard.load_manifest(
            Path(path), expected_environment=config["environment"],
        )
        raw_manifest, manifest_fence = deploy.read_fenced_input(path, private=True, exact_mode=0o600)
        if json.loads(raw_manifest) != manifest:
            raise BootstrapError("cleanup-manifest-changed")
        raw = tofu_state.pull(manifest["provider"], manifest["environment"])
        if raw is None:
            raise BootstrapError("cleanup-target-mismatch")
        state = inspection.decode_json(raw)
        if (hashlib.sha256(raw).hexdigest() != manifest["state"]["sha256"]
                or manifest["hostname"] != host["name"]
                or state["outputs"]["server_ipv4"]["value"] != host["address"]):
            raise BootstrapError("cleanup-target-mismatch")
        if config["provider"] == "upcloud":
            identity = guard._extract_state_identity(state, host["name"])
            if identity != (manifest["server_uuid"], manifest["root_storage_uuid"]):
                raise BootstrapError("cleanup-target-mismatch")
        else:
            if guard._extract_identity(state, host["name"]) != manifest["resources"]:
                raise BootstrapError("cleanup-target-mismatch")
        return [manifest_fence]
    except (guard.GuardError, tofu_state.StateError, KeyError, TypeError, ValueError):
        raise BootstrapError("cleanup-ownership-refused") from None


def load_inputs(environment, directory):
    """Validate and freeze every local capability before the first remote call."""
    try:
        target = environment.get("BOOTSTRAP_TARGET", "")
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", target)
                or target in {"all", "vpn", "ungrouped"}):
            raise BootstrapError("exact-node-required")
        if environment.get("ANSIBLE_DEBUG", "false").lower() not in {"false", "0", "no", "off"}:
            raise BootstrapError("debug-forbidden")
        raw, config_fence = deploy.read_fenced_input(
            environment["TAILNET_BOOTSTRAP_CONFIG"], private=True, exact_mode=0o600,
        )
        config = inspection.decode_json(raw)
        if set(config) != CONFIG_FIELDS or type(config["schema_version"]) is not int or config["schema_version"] != 3:
            raise BootstrapError("config-invalid")
        if (not isinstance(config["inventory_path"], str)
                or not Path(config["inventory_path"]).is_absolute()
                or config["inventory_section"] not in SECTION_PROVIDERS):
            raise BootstrapError("inventory-selector-invalid")
        if (config["inventory_alias"] != target
                or config["provider"] not in SECTION_PROVIDERS[config["inventory_section"]]
                or not isinstance(config["environment"], str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", config["environment"])
                # The egress node and payload origin are production only; they have no disposable cleanup authority.
                or (config["inventory_section"] in {"egress", "payload-origin"} and config["environment"] != "prod")):
            raise BootstrapError("target-invalid")
        build_environment = config["build_environment"]
        if (not isinstance(build_environment, str) or not 1 <= len(build_environment) <= 128
                or any(char in build_environment for char in "\r\n\x00")
                or config["environment"] == "staging"
                or (not config["environment"].startswith("ci-staging-") and build_environment != "prod")):
            raise BootstrapError("lifecycle-classification-invalid")
        for name, length in (("source_revision", 40), ("deployable_digest", 64), ("host_key_sha256", 64)):
            if not isinstance(config[name], str) or not re.fullmatch(r"[0-9a-f]{" + str(length) + "}", config[name]):
                raise BootstrapError("binding-invalid")
        approval = config['policy_approval']
        if approval is not None and (not isinstance(approval, dict)
                or set(approval) != {'schema_version', 'decision', 'plan_sha256'}
                or type(approval['schema_version']) is not int or approval['schema_version'] != 1
                or approval['decision'] != 'approve-managed-legacy-v1'
                or not isinstance(approval['plan_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', approval['plan_sha256'])):
            raise BootstrapError('policy-approval-invalid')
        _addresses(config["public_sources"])
        _addresses(config["approved_sources"], tailnet_only=True)
        _addresses([config["public_address"]])
        if not isinstance(config["known_hosts"], str) or not Path(config["known_hosts"]).is_absolute():
            raise BootstrapError("known-hosts-invalid")
        config["output"] = str(_output_path(config["output"]))
        child = deploy.execution_environment(ROOT, directory)
        # Read only the declared base variables from the caller, not ambient
        # provider capabilities, Git routing, Ansible plugins, tags, or auth keys.
        for name in ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE"):
            if name in environment:
                child[name] = environment[name]
        identity = deploy.source_identity(ROOT, child, require_clean=True)
        if (identity["DEPLOY_SOURCE_REVISION"] != config["source_revision"]
                or identity["DEPLOYABLE_SOURCE_DIGEST"] != config["deployable_digest"]):
            raise BootstrapError("source-mismatch")
        deploy.validate_discovery_paths(ROOT)
        inventory, inventory_fence = deploy.read_fenced_input(config["inventory_path"])
        frozen = deploy.private_file(directory / "inventory-source", inventory)
        host = inspection.select_hosts(frozen, [target], primary_section=config["inventory_section"],
                                       include_variables=True)[0]
        variables = host.pop("variables")
        if (not config["environment"].startswith("ci-staging-")
                and host["name"].startswith("vpn-ci-staging-")):
            raise BootstrapError("lifecycle-classification-invalid")
        if (type(config["ssh_port"]) is not int or host["port"] != config["ssh_port"]
                or host["address"] != config["public_address"]
                or variables.get("provider") != config["provider"]
                or variables.get("env") != config["environment"]
                or json.loads(variables.get("vpn_build_environment", "")) != build_environment):
            raise BootstrapError("inventory-target-mismatch")
        # Observer-only guest firewall additions; absent keeps the plain foundation.
        observer = variables.get("observability_kuma_guest_firewall")
        if observer is not None:
            if config["inventory_section"] != "observability-kuma" or not isinstance(observer, str):
                raise BootstrapError("observer-firewall-invalid")
            observer = tailnet.validate_observer_firewall(
                tailnet._bounded_json(observer, reason="observer-firewall-invalid", limit=4096))
        config["observer_firewall"] = observer
        host["transport"] = host["address"]
        key, key_fence = deploy.read_fenced_input(host["key"], private=True, exact_mode=0o600)
        host["key"] = str(deploy.private_file(directory / "identity", key))
        known_hosts, pin_fence = _pin(config, host, directory, child)
        ssh = inspection.ssh_command(host, known_hosts)
        ssh[1:1] = ["-o", "HostKeyAlgorithms=ssh-ed25519"]
        fences = [config_fence, inventory_fence, key_fence, pin_fence, *_cleanup_fences(config, host)]
        parent = Path(config["output"]).parent.stat()
        return Inputs(config, host, ssh, known_hosts, child, directory, fences, (parent.st_dev, parent.st_ino))
    except (KeyError, TypeError, ValueError, OSError, inspection.InspectionError,
            deploy.DeployError, tailnet.Refusal):
        raise BootstrapError("bootstrap-inputs-refused") from None


def _binding(inputs):
    fields = {"inventory_alias", "public_address", "ssh_port", "public_sources", "approved_sources",
              "host_key_sha256", "source_revision", "deployable_digest"}
    return tailnet.validate_binding({key: inputs.config[key] for key in fields})


def _remote(inputs, host, command, payload=b"", *, timeout=45, output_limit=32768):
    from bootstrap_readiness import CommandTimeout, SshTransportError, run_command
    argv = inspection.ssh_command(host, inputs.known_hosts)
    argv[1:1] = ["-o", "HostKeyAlgorithms=ssh-ed25519"]
    marker = "__VPN_REMOTE_STATUS_" + os.urandom(16).hex() + "__="
    argv[-1] = (
        "( " + command + "\n)\n"
        "status=$?\n"
        "printf '\\n" + marker + "%s\\n' \"$status\"\n"
        "exit 0"
    )
    try:
        status, raw = run_command(argv, timeout=timeout, environment=inputs.environment,
                                  capture=True, input_data=payload, output_limit=output_limit+1024)
    except CommandTimeout:
        raise SshTransportError("bootstrap remote session timeout") from None
    if status:
        raise SshTransportError("bootstrap remote transport failure")
    lines = raw.splitlines()
    prefix = marker.encode()
    if not lines or not lines[-1].startswith(prefix):
        raise SshTransportError("bootstrap remote status unavailable")
    try:
        remote_status = int(lines[-1][len(prefix):].decode("ascii"))
    except (UnicodeError, ValueError):
        raise BootstrapError("bootstrap-remote-refused") from None
    raw = b"\n".join(lines[:-1])
    if remote_status or len(raw) > output_limit:
        raise BootstrapError("bootstrap-remote-refused")
    result = json.loads(raw, object_pairs_hook=deploy.unique_object)
    if not isinstance(result, dict) or result.get("status") == "error":
        raise BootstrapError("bootstrap-remote-refused")
    return result




def _python_payload(source):
    if len(source) > 262144:
        raise BootstrapError('bootstrap-source-payload-oversized')
    token = base64.b64encode(zlib.compress(source, 9))
    return b'import base64,zlib;exec(zlib.decompress(base64.b64decode('+repr(token).encode()+b')))\n'

def _source_bytes(inputs, path):
    _require_source(inputs)
    content, fence = deploy.read_fenced_input(path)
    deploy.verify_input_fence(fence)
    _require_source(inputs)
    return content

def _probe(inputs, host, *, preinstall=False):
    _require_source(inputs)
    source = _source_bytes(inputs, ROOT / "scripts/tailnet_bootstrap_probe.py")
    parser = b"fragment_parser = None\n"
    if preinstall:
        # Reuse the canonical fragment grammar without installing guest code
        # or duplicating its validator in the read-only preflight.
        helper = _source_bytes(inputs, ROOT / "scripts/tailnet-network-guest.py")
        parser = (b"shared = {'__name__': 'tailnet_preflight_fragment'}\nexec(" + repr(helper).encode()
                  + b", shared)\nfragment_parser = shared['canonical_fragment']\n")
    request = json.dumps([_binding(inputs), host["user"], host["transport"]]).encode()
    package_version = None
    if preinstall:
        try:
            defaults = yaml.safe_load((ROOT / "ansible/roles/tailnet-management/defaults/main.yml").read_text())
            package_version = defaults["tailnet_management_package_version"]
        except (OSError, yaml.YAMLError, KeyError, TypeError):
            raise BootstrapError("bootstrap-package-pin-invalid") from None
        if not isinstance(package_version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", package_version):
            raise BootstrapError("bootstrap-package-pin-invalid")
    invocation = (b"\n" + parser + b"validate_build_environment(" + repr(inputs.config["build_environment"]).encode()
                  + b")\nprint(json.dumps(probe(*json.loads(" + repr(request).encode()
                  + b"),fragment_parser=fragment_parser,policy_approval=" + repr(inputs.config["policy_approval"]).encode() + b",candidate_fragment=" + repr(tailnet.canonical_sources_fragment(inputs.config["approved_sources"]).encode()).encode() + b",preinstall=" + str(preinstall).encode()
                  + b",package_version=" + repr(package_version).encode() + b")))\n")
    _require_source(inputs)
    context = _remote(inputs, host, "sudo -n /usr/bin/python3 -I -B -S -", _python_payload(source + invocation))
    _require_source(inputs)
    expected = {"user", "host", "addr", "laddr", "lport"}
    sources = inputs.config["public_sources"] if host["transport"] == host["address"] else inputs.config["approved_sources"]
    if (set(context) != expected or context["user"] != host["user"] or context["host"] != context["addr"]
            or context["addr"] not in sources or context["laddr"] != host["transport"]
            or context["lport"] != host["port"]):
        raise BootstrapError("bootstrap-socket-proof-invalid")
    return context



def inspect_policy(inputs):
    """Return only a source-bound read-only policy witness over pinned SSH."""
    _verify_inputs(inputs)
    _require_source(inputs)
    source = _source_bytes(inputs, ROOT/'scripts/tailnet_bootstrap_probe.py')
    binding = _binding(inputs)
    fragment = tailnet.canonical_sources_fragment(inputs.config['approved_sources']).encode()
    payload = source + ("\nvalidate_build_environment("+repr(inputs.config['build_environment'])+
        ")\nprobe("+repr(binding)+','+repr(inputs.host['user'])+','+repr(inputs.host['transport'])+
        ",fragment_parser=None)\nprint(json.dumps(inspect_legacy_policy("+repr(binding)+','+repr(fragment)+")))\n").encode()
    plan = _remote(inputs, inputs.host, 'sudo -n /usr/bin/python3 -I -B -S -', payload, output_limit=tailnet.RECOVERY_STATE_MAX_BYTES)
    digest = plan.get('plan_sha256')
    planner = module('tailnet_bootstrap_probe')
    if (plan.get('schema_version') != 1 or plan.get('binding_sha256') != hashlib.sha256(json.dumps(binding, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            or digest != planner.review_digest(plan)):
        raise BootstrapError('policy-plan-invalid')
    _verify_inputs(inputs)
    _require_source(inputs)
    return plan

def _installed(inputs):
    names = ["tailnet_management.py", "tailnet_firewall.py", "tailnet_bootstrap_probe.py", "tailnet-network-guest.py", "sshd_contexts.py",
             "tailnet-configure.py", "tailnet-check.py", "tailnet-recover.py", "tailnet-firewall-recover.py"]
    manifest = {"/usr/local/lib/vpn-tailnet/" + name: hashlib.sha256((ROOT / "scripts" / name).read_bytes()).hexdigest() for name in names}
    for name in ("vpn-tailnet-firewall-recover.service", "vpn-tailnet-recover.service", "vpn-tailnet-recover.timer"):
        manifest["/etc/systemd/system/" + name] = hashlib.sha256((ROOT / "ansible/roles/tailnet-management/templates" / (name + ".j2")).read_bytes()).hexdigest()
    source = _source_bytes(inputs, ROOT/'scripts/tailnet_bootstrap_probe.py')
    invocation = ('\nprint(json.dumps(inspect_installed_bundle('+repr(manifest)+')))\n').encode()
    return _remote(inputs, inputs.host, "sudo -n /usr/bin/python3 -I -B -S -", _python_payload(source+invocation))["status"]



def _require_source(inputs):
    identity = deploy.source_identity(ROOT, inputs.environment, require_clean=True)
    if (identity["DEPLOY_SOURCE_REVISION"] != inputs.config["source_revision"]
            or identity["DEPLOYABLE_SOURCE_DIGEST"] != inputs.config["deployable_digest"]):
        raise BootstrapError("bootstrap-source-changed")


def _install(inputs):
    from bootstrap_readiness import run_command
    _require_source(inputs)
    # Extra vars also override localhost during delegation. Scope connection
    # settings to this one-node group so local validation stays local.
    install_ssh = list(inputs.ssh)
    # Match SSH recovery's bounded connection setup, without replaying commands.
    install_ssh[install_ssh.index('ConnectionAttempts=1')] = 'ConnectionAttempts=3'
    # About 60 fresh logins made this playbook most of a bootstrap. Its tasks
    # share one run-owned master, closed before any strict call below can prove
    # a fresh login. Control sockets need a short /tmp path (104 bytes on macOS).
    with tempfile.TemporaryDirectory(prefix="vb-ssh-", dir="/tmp") as control:
        shared = deploy.multiplexed(install_ssh, Path(control).resolve())
        status, output = _run_installer(inputs, shared, run_command)
    if status:
        # Ansible receives only public bootstrap inputs and keeps sensitive
        # status tasks under no_log. Preserve its failure context on stderr
        # without changing the controller's structured stdout contract.
        import sys
        sys.stderr.buffer.write(output)
        sys.stderr.buffer.flush()
    # This strict status call is the first fresh login after the master closed.
    if status or _installed(inputs) != "ready":
        raise BootstrapError("bootstrap-installation-failed")


def _run_installer(inputs, shared, run_command):
    transport = deploy.transport_variables(inputs.host, shared)
    if any(any(char in str(value) for char in "\r\n\x00") for value in transport.values()):
        raise BootstrapError("bootstrap-transport-invalid")
    inventory = "[vpn]\n" + inputs.host["name"] + "\n\n[vpn:vars]\n"
    inventory += "".join(f"{name}={value}\n" for name, value in transport.items())
    path = deploy.private_file(inputs.directory / "bootstrap-inventory.ini", inventory.encode())
    variables = {"bootstrap_inventory_alias": inputs.host["name"], "bootstrap_public_preflight": True,
                 "tailnet_management": {"approved_sources": inputs.config["approved_sources"]}}
    extra = deploy.private_file(inputs.directory / "bootstrap-variables.json", json.dumps(variables).encode())
    command = ["ansible-playbook", "-i", str(path), str(ROOT / "ansible/playbooks/bootstrap-tailnet.yml"),
               "--limit", inputs.host["name"], "--extra-vars", "@" + str(extra)]
    timeout = 900
    if inputs.config['policy_approval'] is not None:
        import time
        plan = inspect_policy(inputs)
        if plan['plan_sha256'] != inputs.config['policy_approval']['plan_sha256']:
            raise BootstrapError('policy-plan-changed')
        if plan['console_lease'] is not None:
            timeout = min(timeout, int(plan['console_lease']['request']['expires_at']-time.time()-360))
            if timeout < 30:
                raise BootstrapError('console-install-budget-insufficient')
    # Preserve both child streams in the bounded stdout capture. The fixed
    # shell forwards argv as separate arguments; it never evaluates path data.
    command = ["/bin/sh", "-c", 'exec "$@" 2>&1', "bootstrap-installer", *command]
    try:
        return run_command(command, timeout=timeout, environment=inputs.environment,
                           cwd=inputs.directory, capture=True, output_limit=1_048_576)
    finally:
        deploy.close_master(shared)


def _rpc(inputs, action, **values):
    import shlex
    loader = "import sys,runpy;sys.path.insert(0,'/usr/local/lib/vpn-tailnet');runpy.run_path('/usr/local/lib/vpn-tailnet/tailnet-configure.py',run_name='__main__')"
    command = "sudo -n /usr/bin/python3 -I -B -c " + shlex.quote(loader)
    payload = json.dumps({"action": action, **values}, sort_keys=True).encode()
    return _remote(inputs, inputs.host, command, payload, timeout=120 if action == "enroll" else 60)


def _capability(inputs, result):
    from uuid import UUID
    if (set(result) != {"status", "changed", "nonce", "generation", "binding_sha256", "lease", "node"}
            or result["status"] not in {"pending", "configured"}
            or result["changed"] is not (result["status"] == "pending")
            or result["generation"] != tailnet.RECOVERY_GENERATION
            or not re.fullmatch(r"[0-9a-f]{32}", result["nonce"])
            or result["binding_sha256"] != hashlib.sha256(tailnet._canonical_bytes(_binding(inputs))).hexdigest()):
        raise BootstrapError("bootstrap-capability-invalid")
    node, lease = result["node"], result["lease"]
    if (set(node) != {"id", "hostname", "ipv4", "ipv6"}
            or not re.fullmatch(r"[A-Za-z0-9:_-]{1,128}", node["id"])
            or node["hostname"] != "vpn-enroll-" + result["nonce"]
            or set(lease) != {"boot_id", "started_ms", "deadline_ms"}
            or str(UUID(lease["boot_id"])) != lease["boot_id"]
            or type(lease["started_ms"]) is not int or lease["started_ms"] < 0
            or type(lease["deadline_ms"]) is not int
            or lease["deadline_ms"] - lease["started_ms"] != tailnet.LEASE_SECONDS * 1000):
        raise BootstrapError("bootstrap-capability-invalid")
    tailnet.validate_sources([node["ipv4"], node["ipv6"]])
    if ipaddress.ip_address(node["ipv4"]).version != 4 or ipaddress.ip_address(node["ipv6"]).version != 6:
        raise BootstrapError("bootstrap-capability-invalid")
    return result


def _sftp(inputs, host):
    from bootstrap_readiness import CommandTimeout, SshTransportError, run_command
    command = inspection.sftp_command(host, inputs.known_hosts)
    command[1:1] = ["-o", "HostKeyAlgorithms=ssh-ed25519"]
    try:
        status, _ = run_command(
            command, timeout=20, environment=inputs.environment, input_data=b"pwd\nquit\n",
        )
    except CommandTimeout:
        raise SshTransportError("bootstrap SFTP session timeout") from None
    if status:
        raise BootstrapError("bootstrap-sftp-failed")


def _proofs(inputs, capability):
    from bootstrap_readiness import ReadinessError
    public = _probe(inputs, inputs.host)
    _sftp(inputs, inputs.host)
    for family in ("ipv4", "ipv6"):
        host = {**inputs.host, "transport": capability["node"][family]}
        try:
            context = _probe(inputs, host)
            _sftp(inputs, host)
        except (BootstrapError, ReadinessError):
            continue
        contexts = [public, context]
        tailnet._validate_external_contexts(_binding(inputs), capability["node"], contexts)
        return contexts
    raise BootstrapError("bootstrap-management-proof-failed")


def _publish(inputs, capability, contexts, parent_identity):
    import secrets
    path = Path(inputs.config["output"])
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    temporary = ".bootstrap-" + secrets.token_hex(16)
    created = False
    try:
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) != parent_identity or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise BootstrapError("bootstrap-output-parent-changed")
        output = {"schema_version": 1, "status": "configured", "binding": _binding(inputs),
                  "confirmation": capability, "contexts": contexts}
        payload = tailnet._canonical_bytes(output)
        handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        created = True
        try:
            os.fchmod(handle, 0o600)
            tailnet._write_all(handle, payload)
            os.fsync(handle)
        finally:
            os.close(handle)
        os.link(temporary, path.name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        os.unlink(temporary, dir_fd=fd)
        created = False
        os.fsync(fd)
    finally:
        if created:
            os.unlink(temporary, dir_fd=fd)
            os.fsync(fd)
        os.close(fd)


def _verify_inputs(inputs):
    """Recheck frozen inputs; staging also rechecks cleanup authority and expiry now."""
    for fence in inputs.fences:
        deploy.verify_input_fence(fence)
    _cleanup_fences(inputs.config, inputs.host)


def run(inputs, auth_key, *, pending_hook=None):
    from bootstrap_readiness import wait_for_bootstrap
    from sshd_bundle_source import bundle_manifest
    if auth_key is not None:
        tailnet._validate_auth_key(auth_key)
    parent_identity = inputs.output_parent_identity
    binding = _binding(inputs)
    _verify_inputs(inputs)
    wait_for_bootstrap(inputs.ssh[:-1], environment=inputs.environment)
    generation, _manifest = bundle_manifest()
    deploy.require_recovery_foundation(inputs.ssh, generation, inputs.environment)
    _require_source(inputs)
    installed = _installed(inputs)
    existing = _rpc(inputs, "status", binding=binding) if installed == "ready" else {"status": "idle"}
    if existing["status"] == "configured":
        configured = _capability(inputs, existing)
        contexts = _proofs(inputs, configured)
        _verify_inputs(inputs)
        _require_source(inputs)
        _publish(inputs, configured, contexts, parent_identity)
        return {"status": "configured", "changed": False, "vpn_acceptance": "not-performed"}
    if existing["status"] != "idle":
        raise BootstrapError("bootstrap-transaction-pending")
    if auth_key is None:
        raise BootstrapError("bootstrap-enrollment-key-required")
    _probe(inputs, inputs.host, preinstall=True)
    _verify_inputs(inputs)
    if installed != "ready":
        _install(inputs)
    _verify_inputs(inputs)
    _require_source(inputs)
    deploy.require_recovery_foundation(inputs.ssh, generation, inputs.environment)
    # The guest arms before all access writes. If an enroll reply is lost,
    # status may reconcile it; otherwise autonomous recovery retains authority.
    pending = None
    try:
        try:
            pending = _capability(inputs, _rpc(inputs, "enroll", binding=binding, auth_key=auth_key, policy_approval=inputs.config["policy_approval"],
                                                 observer_firewall=inputs.config.get("observer_firewall")))
        except BootstrapError:
            pending = _capability(inputs, _rpc(inputs, "status", binding=binding))
        if pending_hook is not None:
            pending_hook()
        contexts = _proofs(inputs, pending)
        _verify_inputs(inputs)
        _require_source(inputs)
        try:
            configured = _capability(inputs, _rpc(inputs, "confirm", capability=pending, contexts=contexts))
        except BootstrapError:
            configured = _capability(inputs, _rpc(inputs, "status", binding=binding))
        if configured["status"] != "configured" or configured["nonce"] != pending["nonce"]:
            raise BootstrapError("bootstrap-confirmation-uncertain")
    except (Exception, KeyboardInterrupt, SystemExit):
        if pending is not None:
            # The durable timer remains authoritative when this best-effort
            # reconciliation cannot observe or roll back pending state.
            with suppress(Exception):
                state = _rpc(inputs, "status", binding=binding)
                if state.get("status") == "pending":
                    _rpc(inputs, "rollback", capability=pending)
        raise
    # Publication failure cannot turn a confirmed transaction into a logout.
    _publish(inputs, configured, contexts, parent_identity)
    return {"status": "configured", "changed": True, "vpn_acceptance": "not-performed"}


def main():
    import sys
    from bootstrap_readiness import cancellation, ReadinessError
    try:
        with cancellation(), tempfile.TemporaryDirectory(prefix="vpn-tailnet-bootstrap-") as temporary:
            inputs = load_inputs(dict(os.environ), Path(temporary).resolve())
            result = run(inputs, os.environ.get("TAILSCALE_AUTH_KEY"))
        print(json.dumps(result, sort_keys=True))
        return 0
    except (BootstrapError, tailnet.Refusal, ReadinessError, inspection.InspectionError,
            deploy.DeployError, OSError, ValueError, TypeError, KeyError):
        print(json.dumps({"status": "error", "reason": "bootstrap-failed", "action": "inspect-transaction-before-retrying"}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
