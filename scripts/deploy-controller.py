#!/usr/bin/env python3
"""Inventory-bound readiness, convergence and source parity for Make deploys."""

import ast
from contextlib import ExitStack, contextmanager, nullcontext, suppress
from contextvars import ContextVar
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import stat
import statistics
import subprocess
import sys
import tempfile
import unicodedata

import yaml

import deployment_silence
import fleet_inspection
from opslib.safe_io import create_private, unique_object
from public_site_inputs import SiteInputError, read_site
from bootstrap_readiness import (CommandTimeout, ReadinessError, SshTransportError,
                                 cancellation, run_command, wait_for_bootstrap)
from sshd_bundle_source import BundleSourceError, bundle_manifest
from sshd_contexts import ContextError, bind_contexts
from sshd_transaction_limits import TRANSACTION_TIMEOUT_SECONDS


class DeployError(Exception):
    """Categorical public errors; never include inputs or subprocess output."""


APPROVED_INPUTS = ContextVar('approved_deploy_inputs', default=None)
SECRETS_LIMIT = 4_194_304


@contextmanager
def approved_inputs():
    """Bind actual controller snapshots to an optional maintenance approval."""
    value = None
    path = os.environ.get('DEPLOY_APPROVED_INPUTS_FILE')
    if path:
        try:
            value = json.loads(read_input(path, private=True, exact_mode=0o600),
                               object_pairs_hook=unique_object)
            if (not isinstance(value, dict) or set(value) != {'files', 'trees'}
                    or not all(isinstance(value[key], dict) for key in ('files', 'trees'))):
                raise ValueError
            for name, entry in value['files'].items():
                if (not Path(name).is_absolute() or not isinstance(entry, dict)
                        or set(entry) != {'sha256', 'private'} or type(entry['private']) is not bool
                        or not isinstance(entry['sha256'], str)
                        or not re.fullmatch('[0-9a-f]{64}', entry['sha256'])):
                    raise ValueError
            normalized = {str(Path(name).absolute()): entry for name, entry in value['files'].items()}
            if len(normalized) != len(value['files']):
                raise ValueError
            value['files'] = normalized
            for name, entries in value['trees'].items():
                if (not Path(name).is_absolute() or not isinstance(entries, dict)
                        or any(not isinstance(key, str) or (item is not None and
                               (not isinstance(item, str) or not re.fullmatch('[0-9a-f]{64}', item)))
                               for key, item in entries.items())):
                    raise ValueError
        except (ValueError, TypeError, UnicodeError):
            raise DeployError('invalid approved deployment inputs') from None
    token = APPROVED_INPUTS.set(value)
    try:
        yield
    finally:
        APPROVED_INPUTS.reset(token)


AUTOLOAD_DIRS = (
    "action_plugins", "become_plugins", "cache_plugins", "callback_plugins", "cliconf_plugins",
    "connection_plugins", "doc_fragments", "filter_plugins", "httpapi_plugins", "inventory_plugins",
    "library", "lookup_plugins", "module_utils", "netconf_plugins", "shell_plugins",
    "strategy_plugins", "terminal_plugins", "test_plugins", "vars_plugins",
)

RECOVERY_STATUS_VALIDATOR = r"""import json
import re
import sys

def reject():
    raise SystemExit(41)

def unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate-key")
        value[key] = item
    return value

raw = sys.stdin.buffer.read(4097)
if not raw or len(raw) > 4096:
    reject()
try:
    value = json.loads(raw, object_pairs_hook=unique)
except (ValueError, UnicodeError):
    reject()
if not isinstance(value, dict) or type(value.get("status")) is not str:
    reject()
status = value["status"]
if status == "idle":
    if set(value) != {"status"}:
        reject()
elif status in {"committed", "rolled_back"}:
    if set(value) != {"generation", "nonce", "status", "deadline", "snapshot_digest"}:
        reject()
    if (type(value["generation"]) is not str
            or re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", value["generation"]) is None
            or type(value["nonce"]) is not str
            or re.fullmatch(r"[0-9a-f]{64}", value["nonce"]) is None
            or type(value["deadline"]) is not int or value["deadline"] <= 0
            or type(value["snapshot_digest"]) is not str
            or re.fullmatch(r"[0-9a-f]{64}", value["snapshot_digest"]) is None):
        reject()
else:
    reject()
"""

RECOVERY_PREFLIGHT = r"""set -eu
root=/usr/local/lib/vpn-sshd
state=/var/lib/vpn-sshd-transaction
migrate=$(/usr/bin/readlink -f "$root/current/sshd_migrate.py")
directory=${migrate%/sshd_migrate.py}
generation=${directory##*/}
[ "$migrate" = "$root/generations/$generation/sshd_migrate.py" ]
[ "${#generation}" -eq 64 ]
case "$generation" in *[!0-9a-f]*) exit 40;; esac
[ "$generation" = "__EXPECTED_GENERATION__" ]
/usr/bin/sudo -n /usr/bin/test -d "$state"
/usr/bin/sudo -n /usr/bin/test ! -L "$state"
[ "$(/usr/bin/sudo -n /usr/bin/stat -c '%u:%g:%a' "$state")" = 0:0:700 ]
/usr/bin/sudo -n /usr/bin/test -f "$state/transaction.lock"
/usr/bin/sudo -n /usr/bin/test ! -L "$state/transaction.lock"
[ "$(/usr/bin/sudo -n /usr/bin/stat -c '%u:%g:%a' "$state/transaction.lock")" = 0:0:600 ]
/usr/bin/sudo -n /usr/bin/python3 -I -B "$root/sshd_bundle.py" status 2>/dev/null | /usr/bin/python3 -I -B -c __STATUS_VALIDATOR__ 2>/dev/null
/usr/bin/sudo -n /usr/bin/python3 -I -B "$migrate" check-installation >/dev/null 2>&1
"""


def validate_discovery_paths(root):
    playbooks = root / "ansible/playbooks"
    if os.path.lexists(playbooks / "roles"):
        raise DeployError("unsupported Ansible discovery path")
    bases = [playbooks]
    roles = root / "ansible/roles"
    if roles.exists():
        for role in roles.iterdir():
            if role.is_symlink():
                raise DeployError("unsupported Ansible discovery path")
            if role.is_dir():
                bases.append(role)
    if any(os.path.lexists(base / name) for base in bases for name in AUTOLOAD_DIRS):
        raise DeployError("unsupported Ansible discovery path")


def private_file(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
    return path


def validate_yaml(data, *, empty=False):
    try:
        value = yaml.safe_load(data)
    except (yaml.YAMLError, UnicodeError):
        raise DeployError("invalid YAML input") from None
    if empty and value is None:
        return
    if not isinstance(value, dict) or (not empty and not value) or any(not isinstance(key, str) for key in value):
        raise DeployError("YAML input must be a mapping")


INVENTORY_MISSING = "generated-inventory-missing: run make inventory PROVIDER=<provider> ENV=<env>"


def read_input(path, *, private=False, exact_mode=None, limit=fleet_inspection.LIMIT, allow_empty=False):
    """Allow trusted macOS directory aliases, but never follow the final file."""
    if type(allow_empty) is not bool:
        raise DeployError('invalid empty-input policy')
    original = Path(path).expanduser().absolute()
    try:
        for parent in reversed(original.parents):
            info = parent.lstat()
            sticky_root = info.st_uid == 0 and info.st_mode & stat.S_ISVTX
            if (info.st_uid not in (0, os.geteuid()) or
                    (not stat.S_ISLNK(info.st_mode) and info.st_mode & 0o022 and not sticky_root)):
                raise DeployError("unsafe input directory")
        fd = os.open(original, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_nlink != 1 or info.st_mode & 0o022
                    or (private and info.st_mode & 0o077)
                    or (exact_mode is not None and stat.S_IMODE(info.st_mode) != exact_mode)):
                raise DeployError("unsafe input file")
            canonical = fleet_inspection._open_local_file(original.resolve(strict=True), private=private)
            try:
                other = os.fstat(canonical)
                if (info.st_dev, info.st_ino) != (other.st_dev, other.st_ino):
                    raise DeployError("input changed during validation")
            finally:
                os.close(canonical)
            data = stream.read(limit + 1)
            if (not data and not allow_empty) or len(data) > limit:
                raise DeployError("empty or oversized input")
            approved = APPROVED_INPUTS.get()
            expected = approved['files'].get(str(original)) if approved is not None else None
            if expected is not None and hashlib.sha256(data).hexdigest() != expected['sha256']:
                raise DeployError('approved deployment input changed')
            return data
    except (OSError, fleet_inspection.InspectionError):
        raise DeployError("unreadable or unsafe input") from None


def read_fenced_input(path, *, private=False, exact_mode=None, limit=fleet_inspection.LIMIT):
    original = Path(path).expanduser().absolute()
    data = read_input(original, private=private, exact_mode=exact_mode, limit=limit)
    try:
        info = original.lstat()
    except OSError:
        raise DeployError("unreadable or unsafe input") from None
    fingerprint = (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_nlink,
                   info.st_size, hashlib.sha256(data).digest())
    return data, (original, private, exact_mode, limit, fingerprint)


def fresh_private_output(value):
    """Validate one fresh diagnostic path without creating controller state."""
    if (not isinstance(value, str) or not Path(value).is_absolute()
            or str(Path(value)) != value or any(part in (".", "..") for part in Path(value).parts)
            or any(ord(char) < 32 or ord(char) == 127
                   or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise DeployError("SSH failure receipt path invalid")
    path = Path(value)
    try:
        if os.path.lexists(path):
            raise DeployError("SSH failure receipt path unavailable")
        parent = path.parent
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o700):
            raise DeployError("SSH failure receipt directory unsafe")
        for ancestor in parent.parents:
            current = ancestor.lstat()
            sticky_root = current.st_uid == 0 and current.st_mode & stat.S_ISVTX
            if (not stat.S_ISDIR(current.st_mode)
                    or current.st_uid not in (0, os.geteuid())
                    or (current.st_mode & 0o022 and not sticky_root)):
                raise DeployError("SSH failure receipt directory unsafe")
    except DeployError:
        raise
    except (OSError, UnicodeError):
        raise DeployError("SSH failure receipt path unavailable") from None
    return path, {"device": info.st_dev, "inode": info.st_ino}


def recheck_private_output(path, expected_identity):
    current_path, current_identity = fresh_private_output(path)
    if current_identity != expected_identity:
        raise DeployError("SSH failure receipt directory changed")
    return current_path


def verify_input_fence(fence):
    path, private, exact_mode, limit, expected = fence
    data = read_input(path, private=private, exact_mode=exact_mode, limit=limit)
    try:
        info = path.lstat()
    except OSError:
        raise DeployError("input changed during validation") from None
    actual = (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_nlink,
              info.st_size, hashlib.sha256(data).digest())
    if actual != expected:
        raise DeployError("input changed during validation")


def execution_environment(root, directory):
    environment = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE")
                   if key in os.environ}
    environment.update(ANSIBLE_CONFIG=str(root / "ansible/ansible.cfg"), ANSIBLE_DEBUG="false",
                       ANSIBLE_HOME=str(directory / "ansible-home"), ANSIBLE_HOST_KEY_CHECKING="true",
                       ANSIBLE_INVENTORY_ENABLED="ini", ANSIBLE_VARS_ENABLED="",
                       ANSIBLE_LOG_PATH=os.devnull, ANSIBLE_STDOUT_CALLBACK="default",
                       ANSIBLE_LOAD_CALLBACK_PLUGINS="false", ANSIBLE_DISPLAY_ARGS_TO_STDOUT="false",
                       ANSIBLE_COLLECTIONS_PATH=str(root / ".ansible/collections"),
                       ANSIBLE_COLLECTIONS_SCAN_SYS_PATH="false", ANSIBLE_ROLES_PATH=str(root / "ansible/roles"))
    for kind in ("VARS", "CALLBACK", "ACTION", "CONNECTION", "LOOKUP", "FILTER", "TEST",
                 "BECOME", "CACHE", "CLICONF", "DOC_FRAGMENT", "HTTPAPI", "INVENTORY",
                 "NETCONF", "STRATEGY", "TERMINAL"):
        environment[f"ANSIBLE_{kind}_PLUGINS"] = os.devnull
    return environment


def tailnet_site_environment(environment, host_count, mode, *, enabled):
    """Ordinary deployment verifies existing access and never enrolls."""
    credential = os.environ.get("TAILSCALE_AUTH_KEY")
    if enabled and host_count != 1:
        raise DeployError("Tailnet management requires one exact inventory node")
    if credential is not None:
        raise DeployError("Tailnet enrollment requires bootstrap-tailnet")
    return environment


def callback_environment(root, directory, environment, *, statistics):
    """Install only source-owned callbacks in an isolated plugin directory.

    The task timing comes from the source, not a collection: operator worktrees install no collections.
    """
    plugins = directory / 'callbacks'
    plugins.mkdir(mode=0o700)
    sources = {'ripdpi_task_timing': 'ansible_task_timing.py',
               **({'ripdpi_check_statistics': 'ansible_check_statistics.py'} if statistics else {})}
    names = tuple(sources)
    for name, source in sources.items():
        (plugins / (name + '.py')).write_bytes(read_input(root / 'scripts' / source))
    result = {**environment, 'ANSIBLE_CALLBACK_PLUGINS': str(plugins),
              'ANSIBLE_CALLBACKS_ENABLED': ','.join(filter(None, (environment.get('ANSIBLE_CALLBACKS_ENABLED'), *names)))}
    if statistics:
        result['RIPDPI_CHECK_STATS_FILE'] = str(directory / 'check-statistics.json')
    return result


@contextmanager
def operation_locks(names, *, deploy):
    """Hold one lock per selected node for this operator account, plus the fleet lock that keeps deploys serial.

    The locks live outside every checkout, so runs from different worktrees coordinate. A preview takes
    only its node locks, so previews of other nodes can run beside a deploy.
    """
    directory = Path.home() / ".local/state/vpn-deploy/locks"
    wanted = ([("deploy.lock", "deploy-in-progress")] if deploy else []) + [
        ("node-" + name + ".lock", "node-operation-in-progress") for name in sorted(names)]
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise DeployError("unsafe operation lock directory") from None
    try:
        info = os.fstat(parent)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise DeployError("unsafe operation lock directory")
        with ExitStack() as held:
            for filename, category in wanted:
                held.enter_context(_operation_lock(parent, filename, category))
            yield
    finally:
        os.close(parent)


@contextmanager
def _operation_lock(parent, filename, category):
    def opener(path, _flags):
        return os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=parent)
    try:
        lock = open(filename, "r+b", buffering=0, opener=opener)
    except OSError:
        raise DeployError("unsafe operation lock") from None
    with lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise DeployError("unsafe operation lock")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DeployError(category) from None
        yield


def require_no_check_changes(path):
    try:
        value = json.loads(read_input(path, private=True), object_pairs_hook=unique_object)
        if (set(value) != {'hosts', 'changed', 'failures', 'unreachable'}
                or any(type(count) is not int or count < 0 for count in value.values())
                or value['hosts'] < 1):
            raise ValueError
    except (ValueError, TypeError, OSError):
        raise DeployError('check-statistics-unavailable') from None
    if any(value[field] for field in ('changed', 'failures', 'unreachable')):
        raise DeployError('configuration-drift-detected')


def tailnet_enabled_for_selection(root, hosts, memberships, metadata, override_values):
    """Resolve the effective replace-semantics Tailnet toggle for selected hosts."""
    enabled = []
    for host in hosts:
        value = effective_vpn(root, host, memberships, metadata, override_values).get(
            "enable_tailnet_management", False)
        if not isinstance(value, bool):
            raise DeployError("Tailnet management toggle invalid")
        if value:
            enabled.append(host["name"])
    return enabled


def effective_vpn(root, host, memberships, metadata, override_values):
    """Resolve the host's `vpn` dictionary with Ansible's replace semantics."""
    vpn = {}
    for group in ("all", "vpn", *memberships[host["name"]]):
        if not re.fullmatch(r"all|vpn|vpn-[a-z0-9][a-z0-9-]*", group):
            raise DeployError("unsupported canonical cohort")
        document = yaml.safe_load(read_input(root / "ansible/group_vars" / (group + ".yml")))
        if document is None:
            document = {}
        if not isinstance(document, dict):
            raise DeployError("canonical variables invalid")
        if "vpn" in document:
            vpn = document["vpn"]
            if not isinstance(vpn, dict):
                raise DeployError("canonical vpn variables invalid")
    host_metadata = metadata.get(host["name"])
    if not isinstance(host_metadata, dict):
        raise DeployError("canonical host metadata invalid")
    if "vpn" in host_metadata:
        vpn = host_metadata["vpn"]
        if not isinstance(vpn, dict):
            raise DeployError("canonical host vpn variables invalid")
    if "vpn" in override_values:
        vpn = override_values["vpn"]
        if not isinstance(vpn, dict):
            raise DeployError("operator vpn variables invalid")
    return vpn


def listener_free_hosts(root, hosts, memberships, metadata, override_values, global_lines, secret_data):
    """Hosts that may use the no-public-listener SSH promotion kind."""
    import no_listener_promotion
    group_wide = dict(line.strip().split("=", 1) for line in global_lines)
    deployed = yaml.safe_load(secret_data)
    shadowing = (group_wide, override_values, deployed if isinstance(deployed, dict) else {})
    return frozenset(
        host["name"] for host in hosts
        if no_listener_promotion.listener_free(
            metadata[host["name"]], effective_vpn(root, host, memberships, metadata, override_values),
            shadowing))


def checked(command, *, environment, cwd, timeout=15, capture=False, stream=False):
    status, output = run_command(command, environment=environment, cwd=cwd, timeout=timeout,
                                 capture=capture, stream=stream)
    if status:
        raise DeployError("local command failed")
    return output


def finish_local_promotion(path, transaction, host, inventory, known_hosts, environment, root):
    """Run only the reviewed local SSH controller with access to the state backend."""
    import tofu_state
    raw = read_input(path, private=True, exact_mode=0o600, limit=32768)
    try:
        request = json.loads(raw, object_pairs_hook=unique_object)
        expected = {key: transaction["ssh_transaction_" + key] for key in (
            "contexts", "bundle_generation", "timeout_seconds", "target_identity", "promotion_config_path",
            "failure_receipt_path", "failure_receipt_parent_identity")}
        expected.update(mode="deploy", schema_version=2, inventory_alias=host, inventory_path=str(inventory),
                        known_hosts_path=str(known_hosts))
        if {key: value for key, value in request.items() if key != "hardening_b64"} != expected:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise DeployError("local SSH promotion request changed") from None
    status, output = run_command([sys.executable, str(root / "scripts/sshd-baseline-controller.py")],
                                 input_data=raw, environment={**environment, **tofu_state.backend_environment()},
                                 cwd=root, capture=True, timeout=7200)
    try:
        if status or json.loads(output) not in ({"status": "unchanged"}, {"status": "committed"}):
            raise ValueError
    except (ValueError, UnicodeError):
        raise DeployError("local SSH promotion failed") from None


def require_recovery_foundation(command, generation, environment):
    """Require the exact read-only recovery capability before site convergence."""
    if re.fullmatch("[0-9a-f]{64}", generation) is None:
        raise DeployError("SSH recovery foundation unavailable")
    remote = RECOVERY_PREFLIGHT.replace("__EXPECTED_GENERATION__", generation).replace(
        "__STATUS_VALIDATOR__", shlex.quote(RECOVERY_STATUS_VALIDATOR))
    remote = (
        "(\n" + remote + "\n)\n"
        "status=$?\n"
        "if [ \"$status\" -eq 0 ]; then exit 0; fi\n"
        "exit 42"
    )
    try:
        status, _output = run_command([*command[:-1], remote], environment=environment, timeout=45)
    except CommandTimeout:
        raise SshTransportError("SSH recovery foundation transport failure") from None
    except ReadinessError:
        raise DeployError("SSH recovery foundation unavailable") from None
    if status == 255:
        raise SshTransportError("SSH recovery foundation transport failure")
    if status:
        raise DeployError("SSH recovery foundation unavailable")


def source_identity(root, environment, *, require_clean):
    """Return the committed source identity; a dirty tree refuses or carries a marker.

    The revision and digest describe HEAD only. Ansible reads the working tree,
    so a dirty tree adds DEPLOY_SOURCE_DIRTY and the identity no longer equals
    any clean identity.
    """
    dirty = checked(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=normal"],
                    environment=environment, cwd=root, capture=True).strip()
    if dirty and require_clean:
        raise DeployError("clean source required")
    result = {"DEPLOY_SOURCE_DIRTY": "1"} if dirty else {}
    for name, flag, size in (("DEPLOY_SOURCE_REVISION", "--revision", 40),
                             ("DEPLOYABLE_SOURCE_DIGEST", "--digest", 64)):
        value = checked([str(root / "scripts/deploy-source-identity.sh"), flag],
                        environment=environment, cwd=root, capture=True).decode().strip()
        if not re.fullmatch("[0-9a-f]{" + str(size) + "}", value):
            raise DeployError("source identity unavailable")
        result[name] = value
    return result


def inventory_selection(inventory, limit, directory):
    if not os.path.lexists(inventory):
        raise DeployError(INVENTORY_MISSING)
    raw = read_input(inventory)
    snapshot = private_file(directory / "source.ini", raw)
    section, rows, groups, global_lines = "", {}, {}, []
    try:
        for line in raw.decode().splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", ";")):
                continue
            if stripped.startswith("[") and stripped.endswith("]"):
                section = stripped[1:-1]
                groups.setdefault(section, [])
                continue
            words = shlex.split(stripped, comments=True)
            if section == "vpn" and words:
                rows[words[0]] = line
                groups[section].append(words[0])
            elif section == "vpn:vars":
                global_lines.append(line)
            elif section.startswith("vpn-") and len(words) == 1:
                groups[section].append(words[0])
        selected = set()
        tokens = limit.split(",") if limit else ["vpn"]
        for token in tokens:
            if not fleet_inspection.SAFE_NAME.fullmatch(token) or token in ("all", "ungrouped"):
                raise DeployError("unsupported inventory selection")
            if token in rows and token in groups:
                raise DeployError("ambiguous inventory selection")
            if token in rows:
                selected.add(token)
            elif token in groups and (token == "vpn" or token.startswith("vpn-")):
                selected.update(groups[token])
            else:
                raise DeployError("unknown inventory selection")
        names = sorted(selected)
        hosts = fleet_inspection.select_hosts(snapshot, names)
    except (UnicodeError, ValueError, fleet_inspection.InspectionError):
        raise DeployError("invalid canonical inventory") from None
    memberships = {name: sorted(group for group, members in groups.items()
                                if group.startswith("vpn-") and group != "vpn-observability-control"
                                and name in members) for name in names}
    data = "[vpn]\n" + "\n".join(rows[name] for name in names) + "\n"
    for group in sorted(groups):
        members = [name for name in names if group in memberships[name]]
        if members:
            data += "[" + group + "]\n" + "\n".join(members) + "\n"
    data += "[vpn:vars]\n" + "\n".join(global_lines) + "\n"
    selected_file = private_file(directory / "selected.ini", data.encode())
    metadata = {}
    for name in names:
        values = dict(line.strip().split("=", 1) for line in global_lines)
        for entry in shlex.split(rows[name], comments=True)[1:]:
            key, value = entry.split("=", 1)
            try:
                values[key] = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                values[key] = value
        metadata[name] = values
    return hosts, memberships, metadata, selected_file, rows, global_lines


def single_inventory(directory, index, host, memberships):
    name = host["name"]
    fields = [name, "ansible_host=" + shlex.quote(host["address"]),
              "ansible_user=" + shlex.quote(host["user"]), "ansible_port=" + str(host["port"])]
    if host["transport"] != host["address"] or host["alias"] != host["address"]:
        fields += ["inspection_transport_host=" + shlex.quote(host["transport"]),
                   "inspection_host_key_alias=" + shlex.quote(host["alias"])]
    data = "[vpn]\n" + " ".join(fields) + "\n"
    for group in memberships[name]:
        data += "[" + group + "]\n" + name + "\n"
    data += "[vpn:vars]\nansible_ssh_private_key_file=" + shlex.quote(host["key"]) + "\n"
    data += "ansible_python_interpreter=/usr/bin/python3\n"
    return private_file(directory / f"{index}-inventory.ini", data.encode())


def portable_ssh_arguments(command):
    options, result = iter(command[1:-2]), []
    for flag in options:
        value = next(options)
        if flag in ("-i", "-l", "-p"):
            value = {"-i": "IdentityFile", "-l": "User", "-p": "Port"}[flag] + "=" + value
            flag = "-o"
        if flag not in ("-F", "-o"):
            raise DeployError("unsupported SSH option")
        if flag == "-o" and value.startswith(("IdentityFile=", "UserKnownHostsFile=")):
            key, value = value.split("=", 1)
            if any(char in value for char in "\r\n\x00"):
                raise DeployError("unsafe SSH path")
            value = key + '="' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
        result.extend((flag, value))
    return shlex.join(result)


MULTIPLEX_OPTIONS = ("ControlPath=none", "ControlMaster=no", "ControlPersist=no")


def multiplexed(command, sockets):
    """Share one run-owned master per host across Ansible tasks.

    Readiness, recovery and every lockout proof keep the fresh strict command.
    """
    if not all(option in command for option in MULTIPLEX_OPTIONS):
        raise DeployError("unsupported SSH option")
    replaced = dict(zip((*MULTIPLEX_OPTIONS, "ConnectionAttempts=1"),
                        ("ControlPath=" + str(sockets / "%C"), "ControlMaster=auto", "ControlPersist=300",
                         "ConnectionAttempts=3")))
    result = [replaced.get(value, value) for value in command]
    index = result.index("ControlPersist=300") + 1
    return result[:index] + ["-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=20"] + result[index:]


def close_master(command):
    with suppress(OSError, subprocess.SubprocessError):
        subprocess.run(["/usr/bin/ssh", *command[1:-2], "-O", "exit", command[-2]], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)


def transport_variables(host, command):
    return {"ansible_host": host["transport"], "ansible_port": host["port"],
            "ansible_user": host["user"], "ansible_ssh_private_key_file": host["key"],
            "ansible_ssh_args": portable_ssh_arguments(command), "ansible_ssh_common_args": "",
            "ansible_ssh_extra_args": "", "ansible_ssh_executable": "/usr/bin/ssh",
            "ansible_scp_executable": "/usr/bin/scp", "ansible_sftp_executable": "/usr/bin/sftp",
            "ansible_connection": "ssh", "ansible_python_interpreter": "/usr/bin/python3",
            "ansible_become": True, "ansible_become_user": "root", "ansible_become_method": "sudo",
            "ansible_become_flags": "-n",
            "ansible_ssh_timeout": 90}


TAILNET_NETWORKS = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
ROUTE_PROBES = 10
ROUTE_MEDIAN_LIMIT_MS = 400
PONG = re.compile(r"^pong from \S+ \(\S+\) via (\S+) in (\d+(?:\.\d+)?)(ms|s)$")
DIRECT_PATH = re.compile(r"^(?:\d{1,3}(?:\.\d{1,3}){3}|\[[0-9A-Fa-f:.]+\]):\d+$")


def require_management_route(transport, environment):
    """Refuse a lossy, slow or unmeasured operator Tailnet route before this node changes."""
    if os.environ.get("DEPLOY_CI_TAILNET_HANDOFF"):
        return
    try:
        address = ipaddress.ip_address(transport)
    except ValueError:
        return
    address = getattr(address, "ipv4_mapped", None) or address
    if not any(address in network for network in TAILNET_NETWORKS):
        return
    try:
        _status, output = run_command(
            ["tailscale", "ping", "--until-direct=false", "--c", "1", "--timeout", "30s", transport],
            environment=environment, timeout=60, capture=True)
        if not any(map(PONG.match, output.decode(errors="replace").splitlines())):
            raise DeployError("management-route-unreachable")
        status, output = run_command(
            ["tailscale", "ping", "--until-direct=false", "--c", str(ROUTE_PROBES), "--timeout", "5s", transport],
            environment=environment, timeout=90, capture=True)
    except ReadinessError:
        raise DeployError("management-route-unmeasured") from None
    replies = [match.groups() for match in map(PONG.match, output.decode(errors="replace").splitlines()) if match]
    if not replies:
        raise DeployError("management-route-unmeasured")
    if len(replies) < ROUTE_PROBES:
        raise DeployError("management-route-lossy")
    if status != 0:
        raise DeployError("management-route-unmeasured")
    median = statistics.median(float(value) * (1000 if unit == "s" else 1) for _path, value, unit in replies)
    if median > ROUTE_MEDIAN_LIMIT_MS:
        raise DeployError("management-route-slow")
    kind = "direct" if all(DIRECT_PATH.match(path) for path, _value, _unit in replies) else "relayed"
    print(f"deploy: management route {kind}, median {median:.0f} ms", file=sys.stderr)


def prepare_host_playbooks(root, directory, index, host, memberships, metadata, secrets, overrides,
                           command, sockets, inventory, known_hosts, transaction):
    paths = []
    for group in ("all", "vpn", *memberships[host["name"]]):
        if not re.fullmatch(r"all|vpn|vpn-[a-z0-9][a-z0-9-]*", group):
            raise DeployError("unsupported canonical cohort")
        data = read_input(root / "ansible/group_vars" / (group + ".yml"))
        validate_yaml(data, empty=True)
        paths.append(str(private_file(directory / f"{index}-{group}.yml", data)))
    paths.append(str(private_file(directory / f"{index}-metadata.json",
                                  json.dumps(metadata[host["name"]]).encode())))
    paths.append(str(secrets))
    if overrides:
        paths.append(str(overrides))
    certificate_variables = list(paths)
    paths.append(str(private_file(directory / f"{index}-transport.json",
                                  json.dumps(dict(transport_variables(host, multiplexed(command, sockets)),
                                                  deploy_fresh_ssh_argv=command)).encode())))
    transaction_vars = dict(transaction, ssh_transaction_inventory_path=str(inventory),
                            ssh_transaction_known_hosts_path=str(known_hosts))
    paths.append(str(private_file(directory / f"{index}-ssh-transaction.json",
                                  json.dumps(transaction_vars, sort_keys=True).encode())))
    files = {host["name"]: paths}
    loader = {"name": "Load canonical deployment inputs for the selected host", "hosts": "vpn",
              "gather_facts": False, "become": False, "tags": ["always"],
              "vars": {"deployment_input_files": files}, "tasks": [{
                  "name": "Load ordered canonical variables without ambient host vars",
                  "ansible.builtin.include_vars": {"file": "{{ deployment_input_file }}", "hash_behaviour": "replace"},
                  "loop": "{{ deployment_input_files[inventory_hostname] }}",
                  "loop_control": {"loop_var": "deployment_input_file"}, "no_log": True}]}
    return {"certificate_variables": certificate_variables,
            **{name: private_file(directory / f"{index}-{name}.json", json.dumps([
                loader, {"import_playbook": str(root / "ansible/playbooks" / (name + ".yml"))}]).encode())
               for name in ("site", "source-drift")}}


def snapshot_promotion_proof(config, alias, directory, hashes):
    """Bind original paths and bytes, never the temporary path used by the proof."""
    def snapshot(name, path):
        if not isinstance(path, str) or not Path(path).is_absolute():
            raise DeployError("invalid promotion proof path")
        raw = read_input(path, private=True, exact_mode=0o600)
        hashes[name] = hashlib.sha256(raw).hexdigest()
        return str(private_file(directory / f"{alias}-proof-{name}", raw))

    frozen = dict(config)
    if "liveness_config" in config:
        frozen["liveness_config"] = snapshot("liveness_config", config["liveness_config"])
    if "executor" in config:
        executor = config["executor"]
        if not isinstance(executor, dict) or set(executor) != {"manifest", "binding"}:
            raise DeployError("invalid promotion proof executor")
        frozen["executor"] = {name: snapshot(name, path) for name, path in executor.items()}
    return frozen


def promotion_input_hashes(inputs):
    return {name: hashlib.sha256(read_input(path, private=True, exact_mode=0o600, limit=SECRETS_LIMIT)).hexdigest()
            for name, path in inputs.items() if path is not None}


def prepare_local_promotion(config, host, membership, path, root, environment, deployed_secrets, hashes):
    """Cloud preparation contacts the sentinel. Run it only after the input review."""
    if config["kind"] == "disposable-staging-intent":
        from disposable_promotion import OnboardingError, prepare_intent
    else:
        from recovery_promotion import PromotionError as OnboardingError
        from recovery_promotion import prepare_intent
    from install_liveness_sentinel import InstallError, require_runtime_pins
    try:
        prepared = prepare_intent(config, host, membership, path.parent, deployed_secrets, environment)
        snapshots = {name: prepared["inputs"][name] for name in config["inputs"]}
        if promotion_input_hashes(snapshots) != hashes:
            raise DeployError("promotion inputs changed during preparation")
        require_runtime_pins(prepared["liveness"], environment)
    except (OnboardingError, InstallError) as error:
        raise DeployError("onboarding capability refused: " + str(error)) from None
    private_file(path, json.dumps(prepared, sort_keys=True).encode())
    checked([sys.executable, str(root / "scripts/sshd-promotion-proof.py"),
             "--validate-config", "--config", str(path)], environment=environment, cwd=path.parent, timeout=30)


def transaction_inputs(mode, hosts, identity, directory, root, environment, *,
                       memberships=None, deployed_secrets=None, listener_free_hosts=frozenset(), review=None):
    if mode == "deploy" and review is None:
        raise DeployError("missing deployment review")
    try:
        raw = read_input(os.environ["DEPLOY_SSH_CONTEXTS_FILE"], private=True, exact_mode=0o600)
        contexts = json.loads(raw, object_pairs_hook=unique_object)
    except (KeyError, ValueError, UnicodeError):
        raise DeployError("SSH contexts unavailable") from None
    names = {host["name"] for host in hosts}
    if not isinstance(contexts, dict) or set(contexts) != names:
        raise DeployError("SSH contexts do not match selection")
    try:
        for name in sorted(names):
            host = next(item for item in hosts if item["name"] == name)
            bind_contexts(contexts[name], host["address"], host["transport"], host["port"])
    except ContextError:
        raise DeployError("SSH contexts invalid") from None
    generation, _manifest = bundle_manifest()
    promotions = None
    failure_receipts = None
    if review is not None:
        try:
            promotion_raw = read_input(
                os.environ["DEPLOY_PROMOTION_CONFIG_FILE"], private=True, exact_mode=0o600)
            promotions = json.loads(promotion_raw, object_pairs_hook=unique_object)
        except (KeyError, ValueError, UnicodeError):
            raise DeployError("promotion proof config unavailable") from None
        if (not isinstance(promotions, dict) or set(promotions) != names
                or any(not isinstance(config, dict) or not config for config in promotions.values())):
            raise DeployError("promotion proof configs do not match selection")
        try:
            receipt_raw = read_input(
                os.environ["DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE"], private=True, exact_mode=0o600)
            receipt_values = json.loads(receipt_raw, object_pairs_hook=unique_object)
        except (KeyError, ValueError, UnicodeError):
            raise DeployError("SSH failure receipt paths unavailable") from None
        if not isinstance(receipt_values, dict) or set(receipt_values) != names:
            raise DeployError("SSH failure receipt paths do not match selection")
        failure_receipts = {
            alias: fresh_private_output(receipt_values[alias]) for alias in sorted(names)
        }
        receipt_targets = {
            (item[1]["device"], item[1]["inode"],
             unicodedata.normalize("NFD", item[0].name.casefold()))
            for item in failure_receipts.values()
        }
        if len(receipt_targets) != len(failure_receipts):
            raise DeployError("SSH failure receipt paths collide")
        review.update(contexts=contexts, generation=generation, promotions=promotions, promotion_files={},
                      failure_receipts={alias: [str(path), ident] for alias, (path, ident) in failure_receipts.items()})
        if mode != "deploy":
            failure_receipts = None
    import no_listener_promotion
    result = {}
    promotion_paths = []
    for host in hosts:
        alias = host["name"]
        expected_target = {
            "inventory_alias": alias,
            "public_service_address_sha256": hashlib.sha256(host["service"].encode()).hexdigest(),
            "deployable_digest": identity["DEPLOYABLE_SOURCE_DIGEST"],
        }
        promotion = None
        local_promotion = False
        if promotions is not None:
            target = promotions[alias].get("target_identity")
            if (not isinstance(target, dict)
                    or any(target.get(key) != value for key, value in expected_target.items())):
                raise DeployError("promotion proof configs do not bind selected targets")
            config = promotions[alias]
            hashes = {}
            review["promotion_files"][alias] = hashes
            if no_listener_promotion.is_kind(config):
                if alias not in listener_free_hosts:
                    raise DeployError("no-listener promotion requires an empty provider listener contract")
                try:
                    no_listener_promotion.validate(config, expected_target)
                except no_listener_promotion.Refusal:
                    raise DeployError("promotion proof configs do not bind selected targets") from None
            elif config.get("kind") in {"disposable-staging-intent", "recovery-promotion-intent", "cloud-promotion-intent"}:
                if len(hosts) != 1 or memberships is None or deployed_secrets is None:
                    raise DeployError("onboarding requires one exact host")
                local_promotion = mode == "deploy"
                if config["kind"] == "disposable-staging-intent":
                    from disposable_promotion import validate_intent
                else:
                    from recovery_promotion import validate_intent
                try:
                    validate_intent(config)
                except ValueError:
                    raise DeployError("invalid promotion intent") from None
                hashes.update(promotion_input_hashes(config["inputs"]))
            else:
                config = snapshot_promotion_proof(config, alias, directory, hashes)
            if mode == "deploy":
                promotion = directory / (alias + "-promotion-config.json")
                if not local_promotion:
                    private_file(promotion, json.dumps(config, sort_keys=True).encode())
                    if not no_listener_promotion.is_kind(config):
                        promotion_paths.append(promotion)
        result[alias] = {
            "ssh_transaction_local_promotion": local_promotion,
            "ssh_transaction_controller_managed": True,
            "ssh_transaction_contexts": contexts[alias],
            "ssh_transaction_bundle_generation": generation,
            "ssh_transaction_timeout_seconds": TRANSACTION_TIMEOUT_SECONDS,
            "ssh_transaction_promotion_config_path": str(promotion) if promotion else None,
            "ssh_transaction_failure_receipt_path": (
                str(failure_receipts[alias][0]) if failure_receipts is not None else None
            ),
            "ssh_transaction_failure_receipt_parent_identity": (
                failure_receipts[alias][1] if failure_receipts is not None else None
            ),
            "ssh_transaction_target_identity": expected_target,
        }
    for promotion in promotion_paths:
        checked([sys.executable, str(root / "scripts/sshd-promotion-proof.py"),
                 "--validate-config", "--config", str(promotion)],
                environment=environment, cwd=directory, timeout=30)
    return result


def prepare_network_exposure_inputs(root, directory, values, hosts, environment):
    config = values.get("network_exposure_gate")
    if config is None or config["mode"] == "disabled":
        return values, []
    selected = sorted(host["name"] for host in hosts)
    if config["mode"] in {"canary", "enforce"} and sorted(config["authorized_hosts"]) != selected:
        raise DeployError("network exposure promotion does not match selection")
    artifact_data, artifact_fence = read_fenced_input(
        config["artifact"], private=True, exact_mode=0o600, limit=4 * 1024 * 1024)
    key_data, key_fence = read_fenced_input(
        config["trusted_key"], private=True, exact_mode=0o600)
    artifact = private_file(directory / "network-exposure-artifact.json", artifact_data)
    trusted_key = private_file(directory / "network-exposure-trusted-key.pem", key_data)
    normalized = dict(config, artifact=str(artifact), trusted_key=str(trusted_key))
    result = dict(values, network_exposure_gate=normalized)
    for host in selected:
        command = [sys.executable, str(root / "scripts/network-exposure-gate.py"),
                   "--mode", normalized["mode"], "--artifact", normalized["artifact"],
                   "--trusted-key", normalized["trusted_key"], "--trusted-key-sha256",
                   normalized["trusted_key_sha256"], "--source-id", normalized["source_id"],
                   "--promotion-approved", str(normalized["promotion_approved"]).lower(),
                   "--promotion-digest", normalized["promotion_digest"], "--inventory-host", host,
                   "--authorized-hosts-json", json.dumps(
                       normalized["authorized_hosts"], separators=(",", ":")), "--internal-plan"]
        output = checked(command, environment=environment, cwd=directory, timeout=20, capture=True)
        try:
            document = json.loads(output, object_pairs_hook=unique_object)
        except (UnicodeError, ValueError):
            raise DeployError("network exposure validation failed") from None
        if (not isinstance(document, dict) or set(document) != {"summary", "plan"}
                or not isinstance(document["summary"], dict) or not isinstance(document["plan"], dict)):
            raise DeployError("network exposure validation failed")
    return result, [artifact_fence, key_fence]


def review_digest(review, identity, files, input_fences, site_fences):
    review.update(source=identity, inputs=[hashlib.sha256(path.read_bytes()).hexdigest() for path in files],
                  fences=[(str(item[0]), item[-1][-1].hex()) for item in input_fences],
                  sites=[(name, [(entry[0], entry[-1].hex() if entry[-1] else None)
                                 for entry in entries if len(entry) == 3]) for name, entries in site_fences],
                  settings={key: os.environ.get("DEPLOY_" + key, "") for key in
                            ("ENV", "PROVIDER", "LIMIT", "TAGS", "SKIP_PRECHECK")})
    return hashlib.sha256(json.dumps(review, sort_keys=True, allow_nan=False).encode()).hexdigest()


def journal_digest(command, environment, kind):
    """Read only the digest of the exact interrupted journal on the pinned node."""
    if kind not in {"pending", "site"}:
        raise DeployError("unknown recovery journal")
    path = f"/var/lib/vpn-nginx-publication/nginx.service/{kind}.json"
    remote = (f"sudo -n test -f {path} && sudo -n test ! -L {path} && "
              f"sudo -n sha256sum -- {path}")
    status, output = run_command([*command[:-1], remote], environment=environment,
                                 capture=True, timeout=30, output_limit=256)
    if status or not re.fullmatch(rb"[0-9a-f]{64}  " + re.escape(path.encode()) + rb"\n", output):
        raise DeployError("interrupted journal unavailable")
    return output[:64].decode("ascii")


def publish_review(filename, value):
    path, _parent = fresh_private_output(filename)
    try:
        create_private(path, (value + "\n").encode())
    except OSError:
        raise DeployError("cannot publish runtime review") from None


def recovery_approval(kind, journal, reviewed):
    binding = hashlib.sha256(f"recovery:{kind}:{journal}:{reviewed}".encode()).hexdigest()
    return f"{kind}:{journal}:{binding}"


@approved_inputs()
def controller(mode):
    if os.environ.get("ANSIBLE_DEBUG", "false").lower() not in ("false", "0", "no", "off"):
        raise DeployError("Ansible debug is not supported")
    if mode not in ("deploy", "dry-run"):
        raise DeployError("unsupported deployment mode")
    strict_check = os.environ.get('DEPLOY_REQUIRE_NO_CHANGES', '0')
    if strict_check not in {'0', '1'} or strict_check == '1' and mode != 'dry-run':
        raise DeployError('invalid-check-statistics-mode')
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="vpn-deploy-") as temporary, \
            tempfile.TemporaryDirectory(prefix="vd-ssh-", dir="/tmp") as control, ExitStack() as held:
        directory, sockets = Path(temporary).resolve(), Path(control).resolve()
        environment = execution_environment(root, directory)
        identity = source_identity(root, environment, require_clean=mode == "deploy")
        if "DEPLOY_SOURCE_DIRTY" in identity:
            print("warning: dry-run uses uncommitted sources; the source identity names HEAD only",
                  file=sys.stderr)
        environment.update(identity)
        validate_discovery_paths(root)
        hosts, memberships, metadata, _inventory, _rows, _global_lines = inventory_selection(
            Path(os.environ.get("DEPLOY_INVENTORY") or root / "ansible/inventory/generated.ini"),
            os.environ.get("DEPLOY_LIMIT", ""), directory)
        selected_environment = os.environ.get("DEPLOY_ENV", "")
        if not selected_environment or any(
                str(metadata[host["name"]].get("env", "")) != selected_environment for host in hosts):
            raise DeployError("selected inventory hosts must belong to ENV")
        expected_provider = os.environ.get("DEPLOY_EXPECTED_PROVIDER")
        if expected_provider and any(
                metadata[host["name"]].get("provider") != expected_provider for host in hosts):
            raise DeployError("selected inventory hosts must belong to PROVIDER")
        expected_address = os.environ.get("DEPLOY_EXPECTED_ADDRESS")
        if expected_address and (len(hosts) != 1 or hosts[0]["address"] != expected_address):
            raise DeployError("selected inventory host must match the registered address")
        held.enter_context(operation_locks([host["name"] for host in hosts], deploy=mode == "deploy"))
        secret_data = read_input(os.environ["DEPLOY_SECRETS_FILE"], private=True, exact_mode=0o600,
                                 limit=SECRETS_LIMIT)
        validate_yaml(secret_data)
        secrets = private_file(directory / "secrets.yaml", secret_data)
        environment["VPN_SECRETS_FILE"] = str(secrets)
        overrides, override_values, input_fences, site_fences = None, {}, [], []
        if os.environ.get("DEPLOY_EXTRA_VARS_FILE"):
            if not os.environ.get("DEPLOY_LIMIT"):
                raise DeployError("extra vars require an explicit inventory selection")
            override_data, override_fence = read_fenced_input(
                os.environ["DEPLOY_EXTRA_VARS_FILE"], private=True, exact_mode=0o600)
            source_overrides = private_file(directory / "source-overrides.yml", override_data)
            checked([sys.executable, str(root / "scripts/validate-ansible-extra-vars.py"), str(source_overrides)],
                    environment=environment, cwd=directory)
            override_values = yaml.safe_load(source_overrides.read_text())
            override_values, exposure_fences = prepare_network_exposure_inputs(
                root, directory, override_values, hosts, environment)
            input_fences = [override_fence, *exposure_fences]
            for key, snapshot_name in (("nginx_xhttp_public_site_dir", "public-site"),
                                       ("reality_self_steal_public_site_dir", "self-steal-site"),
                                       ("hysteria_public_site_dir", "hysteria-site")):
                if key not in override_values:
                    continue
                original_site = override_values[key]
                entries, fingerprint = read_site(original_site)
                approved = APPROVED_INPUTS.get()
                if approved is not None:
                    actual = {name: None if content is None else hashlib.sha256(content).hexdigest()
                              for name, content in entries.items()}
                    if actual != approved['trees'].get(original_site):
                        raise DeployError('approved public site changed')
                site_fences.append((original_site, fingerprint))
                snapshot = directory / snapshot_name
                for relative, content in entries.items():
                    path = snapshot / relative
                    if content is None:
                        path.mkdir(mode=0o700)
                    else:
                        private_file(path, content)
                override_values = dict(override_values, **{key: str(snapshot)})
            normalized = (yaml.safe_dump(override_values, sort_keys=True).encode()
                          if "network_exposure_gate" in override_values or site_fences else override_data)
            overrides = private_file(directory / "operator-overrides.yml", normalized)
        known_hosts = private_file(directory / "known_hosts", read_input(os.environ.get(
            "DEPLOY_KNOWN_HOSTS", str(Path.home() / ".ssh/known_hosts"))))
        commands, identities = [], set()
        for index, host in enumerate(hosts):
            host["key"] = str(private_file(directory / f"identity-{index}", read_input(host["key"], private=True)))
            host["transport"] = override_values.get("ansible_host", host["transport"])
            host["port"] = override_values.get("ansible_port", host["port"])
            pair = (host["transport"].lower(), host["port"])
            if pair in identities:
                raise DeployError("duplicate effective transport")
            identities.add(pair)
            commands.append(fleet_inspection.ssh_command(host, known_hosts))
        review_file = os.environ.get("DEPLOY_REVIEW_FILE")
        expected_review = os.environ.get("DEPLOY_REVIEW_SHA256")
        recovery = os.environ.get("DEPLOY_RECOVERY_APPROVAL")
        exact = (len(hosts) == 1 and os.environ.get("DEPLOY_LIMIT") == hosts[0]["name"]
                 and not os.environ.get("DEPLOY_TAGS") and os.environ.get("DEPLOY_SKIP_PRECHECK") != "1")
        if (review_file and mode != "dry-run") or ((expected_review or recovery) and mode != "deploy"):
            raise DeployError("invalid runtime review mode")
        if recovery and (not exact or expected_review or not re.fullmatch(r"(site|pending):[0-9a-f]{64}:[0-9a-f]{64}", recovery)):
            raise DeployError("invalid recovery approval or scope")
        review = {} if review_file or mode == "deploy" else None
        transactions = transaction_inputs("deploy" if mode == "deploy" else "check",
                                          hosts, identity, directory, root, environment,
                                          memberships=memberships, deployed_secrets=secret_data, review=review,
                                          listener_free_hosts=listener_free_hosts(
                                              root, hosts, memberships, metadata, override_values,
                                              _global_lines, secret_data))
        if os.environ.get("DEPLOY_CI_TAILNET_HANDOFF"):
            from ci_deployment import confirmed_sources
            from tailnet_management import Refusal
            try:
                if len(hosts) != 1 or "DEPLOY_SOURCE_DIRTY" in identity:
                    raise ValueError
                handoff_raw, handoff_fence = read_fenced_input(
                    os.environ["DEPLOY_CI_TAILNET_HANDOFF"], private=True, exact_mode=0o600, limit=65536)
                host = hosts[0]
                transactions[host["name"]]["tailnet_management"] = confirmed_sources(
                    json.loads(handoff_raw, object_pairs_hook=unique_object), host,
                    metadata[host["name"]], memberships[host["name"]], identity,
                    known_hosts.read_bytes(), transactions[host["name"]]["ssh_transaction_contexts"])
                input_fences.append(handoff_fence)
            except (ValueError, KeyError, TypeError, UnicodeError, Refusal):
                raise DeployError("CI Tailnet handoff refused") from None
        tailnet_hosts = tailnet_enabled_for_selection(
            root, hosts, memberships, metadata, override_values)
        site_environment = tailnet_site_environment(
            environment, len(hosts), mode, enabled=bool(tailnet_hosts))
        if review is not None:
            reviewed = review_digest(review, identity, [_inventory, secrets, known_hosts, *[Path(h["key"]) for h in hosts]],
                                     input_fences, site_fences)
            if recovery:
                kind, journal, _binding = recovery.split(":")
                if recovery != recovery_approval(kind, journal, reviewed):
                    raise DeployError("recovery inputs changed since dry-run")
            elif mode == "deploy" and not expected_review:
                raise DeployError("DEPLOY_REVIEW_SHA256 required from a successful dry-run")
            elif expected_review and reviewed != expected_review:
                raise DeployError("runtime inputs changed since dry-run")
            for host in hosts:
                alias = host["name"]
                if transactions[alias]["ssh_transaction_local_promotion"]:
                    prepare_local_promotion(review["promotions"][alias], host, memberships[alias],
                                            Path(transactions[alias]["ssh_transaction_promotion_config_path"]),
                                            root, environment, secret_data, review["promotion_files"][alias])
        prepared = []
        for index, (host, command) in enumerate(zip(hosts, commands)):
            inventory = single_inventory(directory, index, host, memberships)
            playbooks = prepare_host_playbooks(
                root, directory, index, host, memberships, metadata, secrets, overrides,
                command, sockets, inventory, known_hosts, transactions[host["name"]])
            arguments = ["-i", str(inventory)]
            if overrides:
                arguments += ["--extra-vars", "@" + str(overrides)]
            prepared.append((host, command, playbooks, arguments))
        skip_precheck = os.environ.get("DEPLOY_SKIP_PRECHECK", "") == "1"
        precheck_environment = {**environment, "TMPDIR": str(directory)}
        environments = [str(metadata[host["name"]].get("env", "")) for host in hosts]
        if not skip_precheck or not all(name.startswith("ci-") for name in environments):
            scope = [argument for name in environments for argument in ("--environment", name)]
            checked([sys.executable, str(root / "scripts/validate-secrets.py"), str(secrets), "--strict", *scope],
                    environment=precheck_environment, cwd=directory)
        if not skip_precheck:
            checked([sys.executable, str(root / "scripts/spot-check-secrets.py")],
                    environment=precheck_environment, cwd=directory)
            for _host, _command, playbooks, _arguments in prepared:
                certificate_environment = {**precheck_environment, "VPN_CERT_VARS_FILES":
                                           json.dumps(playbooks["certificate_variables"])}
                checked([str(root / "scripts/check-certs.sh")],
                        environment=certificate_environment, cwd=directory)
        for fence in input_fences:
            verify_input_fence(fence)
        for original_site, fingerprint in site_fences:
            if read_site(original_site)[1] != fingerprint:
                raise DeployError("operator public site changed before convergence")
        if mode == "deploy":
            for host, _command, _playbooks, _arguments in prepared:
                transaction = transactions[host["name"]]
                recheck_private_output(
                    transaction["ssh_transaction_failure_receipt_path"],
                    transaction["ssh_transaction_failure_receipt_parent_identity"],
                )
        try:
            for host, command, playbooks, arguments in prepared:
                require_management_route(host["transport"], environment)
                wait_for_bootstrap(command[:-1], environment=environment)
                require_recovery_foundation(
                    command, transactions[host["name"]]["ssh_transaction_bundle_generation"], environment)
                current = source_identity(root, environment, require_clean=mode == "deploy")
                if current != identity:
                    raise DeployError("source changed during readiness")
                validate_discovery_paths(root)
                site =["ansible-playbook", str(playbooks["site"]), *arguments]
                if mode == "dry-run":
                    site += ["--check", "--diff"]
                if os.environ.get("DEPLOY_TAGS"):
                    site += ["--tags", os.environ["DEPLOY_TAGS"]]
                site_directory = directory / ('site-' + host['name'])
                site_directory.mkdir(mode=0o700)
                checked_environment = callback_environment(root, site_directory, site_environment,
                                                           statistics=strict_check == '1')
                transaction = transactions[host["name"]]
                local_request = directory / (host["name"] + "-ssh-request.json")
                marker = site_directory / "interrupted"
                if review_file and exact:
                    checked_environment["VPN_INTERRUPTED_PREVIEW"] = str(marker)
                if recovery:
                    if journal_digest(command, environment, kind) != journal:
                        raise DeployError("interrupted journal changed")
                    if kind == "pending":
                        checked(["ansible-playbook", str(playbooks["source-drift"]), *arguments],
                                environment=environment, cwd=directory, timeout=300, stream=True)
                if transaction["ssh_transaction_local_promotion"]:
                    checked_environment["VPN_PROMOTION_REQUEST"] = str(local_request)
                with (deployment_silence.coverage_silence(metadata[host["name"]].get("observability_node_id"))
                      if mode == "deploy" else nullcontext()):
                    try:
                        checked(site, environment=checked_environment, cwd=directory, timeout=7200, stream=True)
                    except DeployError:
                        if review_file and exact and marker.is_file() and "DEPLOY_SOURCE_DIRTY" not in identity:
                            kind = marker.read_text(encoding="ascii")
                            journal = journal_digest(command, environment, kind)
                            publish_review(review_file + ".recovery", recovery_approval(kind, journal, reviewed))
                        raise
                    if mode == "deploy" and source_identity(root, environment, require_clean=False) != identity:
                        raise DeployError("node converged from sources that changed during the run")
                    if transaction["ssh_transaction_local_promotion"]:
                        finish_local_promotion(local_request, transaction, host["name"], arguments[1], known_hosts,
                                               environment, root)
                if strict_check == '1':
                    require_no_check_changes(site_directory / 'check-statistics.json')
                if mode == "deploy":
                    checked(["ansible-playbook", str(playbooks["source-drift"]), *arguments],
                            environment=environment, cwd=directory, timeout=300, stream=True)
                    audit_environment = {**environment, "ENV": os.environ.get("DEPLOY_ENV", "prod"),
                                         "PROVIDER": os.environ.get("DEPLOY_PROVIDER", "upcloud")}
                    audit_environment.update({key: os.environ[key]
                                              for key in ("AGE_KEY", "AUDIT_LOG_FILE", "AUDIT_ACTOR")
                                              if key in os.environ})
                    try:
                        status, _output = run_command(
                            [str(root / "scripts/audit-log.sh"), "append-best-effort",
                             "--action", "site-deploy", "--note",
                             "playbook=site.yml node=" + host["name"] + " warp_outbound_role=conditional"],
                            environment=audit_environment, cwd=root, timeout=30)
                    except ReadinessError:
                        status = 1
                    if status:
                        print("warning: deployment audit unavailable", file=sys.stderr)
        finally:
            for _host, command, _playbooks, _arguments in prepared:
                close_master(multiplexed(command, sockets))
        if review_file:
            publish_review(review_file, reviewed)


def main():
    try:
        with cancellation():
            controller(sys.argv[1])
    except (DeployError, BundleSourceError, ReadinessError, fleet_inspection.InspectionError, SiteInputError) as error:
        print("deploy: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
