"""Bounded passive collection. Executed over SSH stdin, never installed remotely."""
from __future__ import annotations

import datetime as dt
import ipaddress
import json
import os
from pathlib import Path
import re
import selectors
import shlex
import stat
import subprocess
import time

LIMIT = 65536
SERVICES = (
    "ssh.service", "xray.service", "nginx.service", "hysteria-server.service",
    "awg-quick.target", "tailscaled.service",
    "vpn-backup.service", "vpn-backup.timer", "vpn-watchdog.service", "vpn-watchdog.timer",
)
PROPERTIES = ("LoadState", "ActiveState", "SubState", "Result", "ExecMainStatus", "ExecMainExitTimestamp")
SAFE_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,252}\Z")
AWG_UNIT = re.compile(r"awg-quick@[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}\.service\Z")
MANIFEST = "/var/lib/ripdpi-vpn-deploy/manifest.json"
RESTORE = "/var/lib/vpn-backup/restore-drill-last-success.json"
# The drill runs weekly: two slots plus timer delay, so one failed run is not yet stale.
RESTORE_MAX_AGE = dt.timedelta(days=15)
SNAPSHOT_MAX_AGE = dt.timedelta(hours=36)
BACKUP_STATUS = "/var/lib/vpn-backup/backup-stage-status.json"


class InspectionError(Exception):
    """Only categorical messages from this class may reach operator output."""


def bounded_command(command, *, timeout=5, limit=LIMIT, input_bytes=b"", environment=None, input_limit=LIMIT * 2,
                    refusals=None):
    """Bound stdin, both output streams, and our fixed command's lifetime.

    A failed command whose entire stderr equals a `refusals` key raises that fixed category instead of
    command-failed; any other stderr stays private.
    """
    if not 0 <= input_limit <= 4 * 1024 * 1024 or len(input_bytes) > input_limit:
        raise InspectionError("input-limit")
    env = environment if environment is not None else {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, env=env, start_new_session=True)
    except OSError:
        raise InspectionError("command-unavailable") from None
    output = bytearray()
    errors = bytearray()
    total = 0
    position = 0
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            for stream in (process.stdout, process.stderr):
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, selectors.EVENT_READ)
            if input_bytes:
                os.set_blocking(process.stdin.fileno(), False)
                selector.register(process.stdin, selectors.EVENT_WRITE)
            else:
                process.stdin.close()
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise InspectionError("timeout")
                for key, events in selector.select(remaining):
                    if events & selectors.EVENT_WRITE:
                        try:
                            position += os.write(key.fd, input_bytes[position:position + 4096])
                        except BlockingIOError:
                            continue
                        except BrokenPipeError:
                            raise InspectionError("command-failed") from None
                        if position == len(input_bytes):
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                    else:
                        try:
                            chunk = os.read(key.fd, 4096)
                        except BlockingIOError:
                            continue
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        total += len(chunk)
                        if total > limit:
                            raise InspectionError("output-limit")
                        if key.fileobj is process.stdout:
                            output.extend(chunk)
                        elif refusals:
                            errors.extend(chunk)
            try:
                code = process.wait(timeout=max(0.001, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                raise InspectionError("timeout") from None
            if code:
                raise InspectionError((refusals or {}).get(bytes(errors), "command-failed"))
            return bytes(output)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        for stream in (process.stdin, process.stdout, process.stderr):
            stream.close()


def _check_node(fd, owner, directory=False):
    info = os.fstat(fd)
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if info.st_uid != owner or info.st_mode & 0o022 or not expected(info.st_mode):
        raise InspectionError("unsafe-file")
    if not directory and info.st_size > LIMIT:
        raise InspectionError("file-limit")


def read_beneath(root_fd, relative_path, *, owner=0):
    """Walk trusted descriptors without following links or blocking on a FIFO."""
    parts = relative_path.split("/")
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise InspectionError("unsafe-path")
    fd = os.dup(root_fd)
    try:
        _check_node(fd, owner, directory=True)
        for index, part in enumerate(parts):
            directory = index < len(parts) - 1
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            if directory:
                flags |= os.O_DIRECTORY
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            _check_node(fd, owner, directory=directory)
        chunks = bytearray()
        while True:
            chunk = os.read(fd, min(4096, LIMIT + 1 - len(chunks)))
            if not chunk:
                return bytes(chunks)
            chunks.extend(chunk)
            if len(chunks) > LIMIT:
                raise InspectionError("file-limit")
    except OSError:
        raise InspectionError("unreadable-file") from None
    finally:
        os.close(fd)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InspectionError("duplicate-field")
        result[key] = value
    return result


def decode_json(raw):
    try:
        result = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, UnicodeError, RecursionError):
        raise InspectionError("malformed-json") from None
    if not isinstance(result, dict):
        raise InspectionError("malformed-json")
    return result


def read_host_json(path):
    if path not in (MANIFEST, RESTORE, BACKUP_STATUS):
        raise InspectionError("unsupported-path")
    root_fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        return decode_json(read_beneath(root_fd, path[1:]))
    finally:
        os.close(root_fd)


def parse_time(value):
    if not isinstance(value, str) or len(value) > 40:
        raise InspectionError("invalid-time")
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError
        return parsed.astimezone(dt.timezone.utc)
    except (ValueError, OverflowError):
        raise InspectionError("invalid-time") from None


def timestamp(value):
    return value.isoformat().replace("+00:00", "Z")


def manifest_evidence(raw):
    if (not isinstance(raw, dict) or type(raw.get("schema_version")) is not int
            or raw["schema_version"] != 2
            or not isinstance(raw.get("source_revision"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", raw["source_revision"])
            or not isinstance(raw.get("deployable_digest"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", raw["deployable_digest"])):
        return {"status": "unknown"}
    return {"status": "observed", **{k: raw[k] for k in ("schema_version", "source_revision", "deployable_digest")}}


def latest_backup_evidence(raw, now):
    """Stage results of the last backup run; fresh only when the local backup and its integrity check both succeeded within 36 hours."""
    try:
        if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
            raise InspectionError("invalid-backup-status")
        stages = {}
        for name in ("local_backup", "integrity"):
            stage = raw.get(name)
            if not isinstance(stage, dict) or stage.get("result") not in ("pending", "success", "failed"):
                raise InspectionError("invalid-backup-status")
            stages[name] = {"result": stage["result"]}
            if "succeeded_at" in stage:
                succeeded = parse_time(stage["succeeded_at"])
                if succeeded > now:
                    raise InspectionError("invalid-time")
                stages[name]["succeeded_at"] = timestamp(succeeded)
        fresh = all(stage["result"] == "success" and "succeeded_at" in stage
                    and now - parse_time(stage["succeeded_at"]) <= SNAPSHOT_MAX_AGE
                    for stage in stages.values())
        return {"status": "observed" if fresh else "stale", "version": 1, **stages}
    except InspectionError:
        return {"status": "unknown"}


def restore_evidence(raw, now):
    try:
        if (not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1
                or raw.get("repository_source") not in ("local", "remote")):
            raise InspectionError("invalid-restore")
        snapshot = parse_time(raw.get("snapshot_time"))
        verified = parse_time(raw.get("verified_at"))
        if max(snapshot, verified) > now or snapshot > verified:
            raise InspectionError("invalid-time")
        return {"status": "stale" if now - verified > RESTORE_MAX_AGE else "observed",
                "version": 1, "repository_source": raw["repository_source"],
                "snapshot_time": timestamp(snapshot), "verified_at": timestamp(verified),
                # The drill restores a snapshot at most 36 hours old, so its age is bounded by both windows.
                "snapshot_freshness": "stale" if now - snapshot > RESTORE_MAX_AGE + SNAPSHOT_MAX_AGE else "observed"}
    except InspectionError:
        return {"status": "unknown"}


def _address(value):
    if value == "*":
        return value
    try:
        # Interface scopes are not needed for this report and are not emitted.
        return str(ipaddress.ip_address(value.split("%", 1)[0]))
    except ValueError:
        raise InspectionError("invalid-address") from None


def parse_listeners(raw):
    result = []
    for line in raw.splitlines():
        fields = line.split()
        if len(fields) != 6 or fields[0] not in ("tcp", "udp"):
            raise InspectionError("malformed-listeners")
        try:
            address, port_text = fields[4].rsplit(":", 1)
            port = int(port_text)
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            raise InspectionError("malformed-listeners") from None
        # ss prints a scoped address as [fe80::1]%eth0:546: drop the scope before the brackets.
        result.append({"protocol": fields[0], "address": _address(address.split("%", 1)[0].strip("[]")), "port": port})
    return result


def service_evidence(raw):
    values = {}
    for line in raw.splitlines():
        key, separator, value = line.partition("=")
        if not separator or key not in PROPERTIES or key in values:
            raise InspectionError("malformed-service")
        values[key] = value
    if not {"LoadState", "ActiveState", "SubState"} <= values.keys():
        raise InspectionError("malformed-service")
    for optional in ("Result", "ExecMainStatus", "ExecMainExitTimestamp"):
        values.setdefault(optional, "")
    enums = {
        "LoadState": {"loaded", "not-found", "masked", "error", "bad-setting", "merged", "stub"},
        "ActiveState": {"active", "inactive", "failed", "activating", "deactivating", "reloading", "maintenance", "refreshing"},
        "SubState": {"running", "dead", "failed", "exited", "waiting", "elapsed", "listening", "start", "start-pre", "start-post", "stop", "stop-sigterm", "stop-sigkill", "stop-post", "auto-restart", "auto-restart-queued", "reload", "cleaning", "final-sigterm", "final-sigkill", "condition"},
        "Result": {"", "success", "exit-code", "signal", "core-dump", "timeout", "watchdog", "start-limit-hit", "resources", "protocol", "oom-kill", "exec-condition", "assert", "dependency"},
    }
    result = {"status": "observed"}
    for source, dest in (("LoadState", "load_state"), ("ActiveState", "active_state"), ("SubState", "sub_state"), ("Result", "result")):
        result[dest] = values[source] if values[source] in enums[source] else "unknown"
    if any(result[field] == "unknown" for field in ("load_state", "active_state", "sub_state", "result")):
        return {"status": "unknown"}
    try:
        code = int(values["ExecMainStatus"])
        if not 0 <= code <= 255:
            raise ValueError
        result["exec_main_status"] = code
    except ValueError:
        result["exec_main_status"] = None
    # systemd's human timestamp is parsed, never copied as free-form output.
    try:
        parsed = dt.datetime.strptime(values["ExecMainExitTimestamp"], "%a %Y-%m-%d %H:%M:%S UTC")
        result["exec_main_exit_timestamp"] = timestamp(parsed.replace(tzinfo=dt.timezone.utc))
    except ValueError:
        result["exec_main_exit_timestamp"] = None
    return result


def collect():
    now = dt.datetime.now(dt.timezone.utc)
    result = {"schema_version": 1, "observed_at": timestamp(now), "services": {},
              "manifest": {"status": "unknown"}, "listeners": {"status": "unknown"},
              "backup": {"latest_snapshot": {"status": "unknown"}, "restore": {"status": "unknown"}}}
    instances = []
    discovery_failed = False
    try:
        raw = bounded_command(["/usr/bin/systemctl", "show", "--no-pager", "--property=Wants", "awg-quick.target"], timeout=1).decode("utf-8").strip()
        if not raw.startswith("Wants="):
            raise InspectionError("malformed-awg-target")
        instances = raw[6:].split()
        if len(instances) > 16 or len(instances) != len(set(instances)) or any(not AWG_UNIT.fullmatch(u) for u in instances):
            raise InspectionError("malformed-awg-target")
    except (InspectionError, UnicodeError):
        discovery_failed = True
        instances = []
    for unit in (*SERVICES, *sorted(instances)):
        try:
            raw = bounded_command(["/usr/bin/systemctl", "show", "--no-pager", "--property=" + ",".join(PROPERTIES), unit], timeout=1)
            result["services"][unit] = service_evidence(raw.decode("utf-8"))
        except (InspectionError, UnicodeError):
            result["services"][unit] = {"status": "unknown"}
    if discovery_failed:
        result["services"]["awg-quick.target"] = {"status": "unknown"}
    try:
        raw = bounded_command(["/usr/bin/ss", "-H", "-lntu"], timeout=2)
        result["listeners"] = {"status": "observed", "items": parse_listeners(raw.decode("utf-8"))}
    except (InspectionError, UnicodeError):
        result["listeners"] = {"status": "unknown"}
    try:
        result["manifest"] = manifest_evidence(read_host_json(MANIFEST))
    except InspectionError:
        result["manifest"] = {"status": "unknown"}
    try:
        result["backup"]["restore"] = restore_evidence(read_host_json(RESTORE), now)
    except InspectionError:
        result["backup"]["restore"] = {"status": "unknown"}
    try:
        result["backup"]["latest_snapshot"] = latest_backup_evidence(read_host_json(BACKUP_STATUS), now)
    except InspectionError:
        result["backup"]["latest_snapshot"] = {"status": "unknown"}
    # Set by a package that needs a restart; automatic reboots are off, so the operator must see it.
    result["reboot_required"] = os.path.lexists("/run/reboot-required")
    return result


def _connection_name(value):
    if not isinstance(value, str) or not value or value.startswith("-"):
        raise InspectionError("invalid-host")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        if not SAFE_NAME.fullmatch(value):
            raise InspectionError("invalid-host") from None
        return value


def _inventory_address(values, key, default):
    if key not in values:
        return default
    value = values[key]
    try:
        if str(ipaddress.ip_address(value)) != value:
            raise ValueError
    except ValueError:
        raise InspectionError("invalid-service-address") from None
    return value


def _open_local_file(path, private=False):
    candidate = Path(path).expanduser().absolute()
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, part in enumerate(candidate.parts[1:]):
            if part in (".", ".."):
                raise InspectionError("unsafe-local-path")
            directory = index < len(candidate.parts) - 2
            child = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_DIRECTORY if directory else 0), dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            if directory:
                sticky_root = info.st_uid == 0 and info.st_mode & stat.S_ISVTX
                if info.st_uid not in (0, os.getuid()) or (info.st_mode & 0o022 and not sticky_root):
                    raise InspectionError("unsafe-local-parent")
            elif (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                  or info.st_mode & (0o077 if private else 0o022)):
                raise InspectionError("unsafe-local-file")
        return fd
    except (InspectionError, OSError) as exc:
        os.close(fd)
        raise InspectionError(str(exc) if isinstance(exc, InspectionError) else "unreadable-local-file") from None


def _local_file(path, private=False):
    if any(char.isspace() or char in "%\"'\\" for char in str(path)):
        raise InspectionError("unsafe-ssh-path")
    fd = _open_local_file(path, private)
    os.close(fd)
    return str(Path(path).expanduser().absolute())


def _require_egress_pairing(section, values):
    """The egress section and the egress-proxy provider belong together, in production only.

    The payload origin is a dedicated production host of the Hetzner root; Hetzner stays a VPN provider elsewhere.
    """
    if section not in ("egress", "payload-origin"):
        if values.get("provider") == "egress-proxy":
            raise InspectionError("egress-provider-section-mismatch")
        return
    try:
        build = json.loads(values.get("vpn_build_environment", ""))
    except ValueError:
        build = None
    provider = "egress-proxy" if section == "egress" else "hetzner"
    if values.get("provider") != provider or values.get("env") != "prod" or build != "prod":
        raise InspectionError(f"{section}-pairing-invalid")


def select_hosts(inventory_path, selected, *, primary_section="vpn", include_variables=False, selection_kind="name", include_cohorts=False, read_key=True):
    if selection_kind not in ("name", "provider-env"):
        raise InspectionError("unsupported-selection-kind")
    if not selected or any(not isinstance(s, str) for s in selected) or len(selected) != len(set(selected)):
        raise InspectionError("explicit-host-subset-required")
    for selection in selected:
        parts = selection.split(":") if selection_kind == "provider-env" else [selection]
        if (len(parts) != (2 if selection_kind == "provider-env" else 1)
                or any(not SAFE_NAME.fullmatch(part) or part == "all" for part in parts)):
            raise InspectionError("explicit-host-subset-required")
    sections = ("vpn", "vpn-observability-control", "observability-kuma", "egress", "payload-origin")
    if primary_section not in sections:
        raise InspectionError("unsupported-inventory-section")
    try:
        with os.fdopen(_open_local_file(inventory_path), "rb") as stream:
            raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise InspectionError("inventory-limit")
        lines = raw.decode("utf-8").splitlines()
    except (OSError, UnicodeError):
        raise InspectionError("unreadable-inventory") from None
    hosts, global_vars, observability_vars, cohorts = {}, {}, {}, {}
    section = ""
    for line in lines:
        line = line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            if section not in ("vpn:vars", "observability:vars", "observability:children") and not SAFE_NAME.fullmatch(section):
                raise InspectionError("unsupported-inventory-section")
            continue
        try:
            words = shlex.split(line, comments=True)
        except ValueError:
            raise InspectionError("malformed-inventory") from None
        if section in ("vpn:vars", "observability:vars"):
            target = global_vars if section == "vpn:vars" else observability_vars
            assignments = words
        elif section == "vpn-observability-control" and len(words) == 1 and words[0] in hosts:
            membership = hosts[words[0]]["__sections"]
            if membership != {"vpn"}:
                raise InspectionError("duplicate-or-invalid-host")
            membership.add(section)
            continue
        elif section in sections:
            if not words or not SAFE_NAME.fullmatch(words[0]) or words[0] in hosts:
                raise InspectionError("duplicate-or-invalid-host")
            target = hosts.setdefault(words[0], {})
            target["__sections"] = {section}
            assignments = words[1:]
        elif section == "observability:children" and len(words) == 1 and words[0] in sections and words[0] not in ("egress", "payload-origin"):
            continue
        elif section.startswith("vpn-") and len(words) == 1 and SAFE_NAME.fullmatch(words[0]):
            cohorts.setdefault(words[0], set()).add(section[4:])
            continue
        else:
            raise InspectionError("unsupported-inventory")
        for assignment in assignments:
            key, separator, value = assignment.partition("=")
            if not separator or not value or key in target or not re.fullmatch(r"[a-z_][a-z_0-9]*", key):
                raise InspectionError("ambiguous-inventory-variable")
            if key.startswith("ansible_") and key not in ("ansible_host", "ansible_user", "ansible_port", "ansible_ssh_private_key_file", "ansible_python_interpreter"):
                raise InspectionError("unsupported-connection-option")
            target[key] = value
    if selection_kind == "provider-env":
        resolved = []
        for pair in selected:
            provider, environment = pair.split(":")
            matches = [name for name, values in hosts.items()
                       if primary_section in values["__sections"]
                       and values.get("provider") == provider and values.get("env") == environment]
            if not matches:
                raise InspectionError("host-not-found")
            if len(matches) != 1:
                raise InspectionError("ambiguous-provider-environment")
            resolved.append(matches[0])
        selected = resolved
    result = []
    for name in selected:
        if name not in hosts or primary_section not in hosts[name].get("__sections", set()):
            raise InspectionError("host-not-found")
        host_values = hosts[name]
        if global_vars.keys() & host_values.keys():
            raise InspectionError("ambiguous-inventory-variable")
        inherited = dict(global_vars)
        if observability_vars:
            for key, value in observability_vars.items():
                if key in inherited and inherited[key] != value:
                    raise InspectionError("ambiguous-inventory-variable")
                inherited[key] = value
        if inherited.keys() & host_values.keys():
            raise InspectionError("ambiguous-inventory-variable")
        values = {**inherited, **host_values}
        _require_egress_pairing(primary_section, values)
        try:
            connection = _connection_name(values["ansible_host"])
            # The host's primary address is its SSH identity; a rotated client
            # address (vpn_service_address) never becomes a host-key alias.
            address = _inventory_address(values, "vpn_host_address", connection)
            service = _inventory_address(values, "vpn_service_address", address)
            user = values["ansible_user"]
            port = int(values["ansible_port"])
            if not re.fullmatch(r"[a-z_][a-z_0-9-]{0,31}", user) or not 1 <= port <= 65535:
                raise InspectionError("invalid-connection")
            # read_key=False validates the inventory where the key is absent (the ops repository check).
            key = (_local_file(values["ansible_ssh_private_key_file"], private=True) if read_key
                   else values["ansible_ssh_private_key_file"])
        except (KeyError, ValueError):
            raise InspectionError("missing-or-invalid-connection") from None
        override = "inspection_transport_host" in values
        if override != ("inspection_host_key_alias" in values):
            raise InspectionError("paired-transport-identity-required")
        if address != connection and override and (
            _connection_name(values["inspection_transport_host"]) != connection
            or _connection_name(values["inspection_host_key_alias"]) != address
        ):
            raise InspectionError("conflicting-transport-identity")
        host = {"name": name, "address": address, "service": service, "port": port, "user": user, "key": key,
                "transport": _connection_name(values.get("inspection_transport_host", connection)),
                "alias": _connection_name(values.get("inspection_host_key_alias", address))}
        if include_variables:
            host["variables"] = {key: value for key, value in values.items() if key != "__sections"}
        if include_cohorts:
            host["cohorts"] = sorted(cohorts.get(name, set()))
        result.append(host)
    for key in ("alias", "transport"):
        identities = {(host[key].lower(), host["port"]) for host in result}
        if len(identities) != len(result):
            raise InspectionError("duplicate-host-identity")
    return result


def _strict_connection_options(host, known_hosts_path):
    known_hosts = _local_file(known_hosts_path)
    alias = host["alias"] if host["port"] == 22 else "[" + host["alias"] + "]:" + str(host["port"])
    return ["BatchMode=yes", "StrictHostKeyChecking=yes", "UpdateHostKeys=no", "IdentitiesOnly=yes",
               "ControlPath=none", "ControlMaster=no", "ControlPersist=no", "ProxyCommand=none", "ProxyJump=none",
               "ClearAllForwardings=yes", "PermitLocalCommand=no", "RemoteCommand=none", "IdentityAgent=none",
               "ForwardAgent=no", "ForwardX11=no", "GlobalKnownHostsFile=/dev/null", "VerifyHostKeyDNS=no",
               "RequestTTY=no", "ConnectTimeout=10", "ConnectionAttempts=1", "LogLevel=ERROR",
               "PasswordAuthentication=no", "KbdInteractiveAuthentication=no", "GSSAPIAuthentication=no",
               "PreferredAuthentications=publickey",
               "UserKnownHostsFile=" + known_hosts, "HostKeyAlias=" + alias]


def _with_options(program, options):
    command = [program, "-F", "/dev/null"]
    for option in options:
        command.extend(["-o", option])
    return command


def ssh_command(host, known_hosts_path):
    options = _strict_connection_options(host, known_hosts_path)
    command = _with_options("ssh", options)
    return command + ["-i", host["key"], "-l", host["user"], "-p", str(host["port"]),
                      host["transport"], "sudo -n /usr/bin/python3 -I -B -S -"]


def sftp_command(host, known_hosts_path):
    options = [*_strict_connection_options(host, known_hosts_path), "User=" + host["user"]]
    return _with_options("sftp", options) + ["-b", "-", "-i", host["key"], "-P", str(host["port"]),
                                              host["transport"]]


def _keys(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise InspectionError("malformed-report")


def validate_report(raw, now):
    """Validate every remote field before it crosses the controller's output boundary."""
    try:
        _keys(raw, ("schema_version", "observed_at", "services", "manifest", "listeners", "backup", "reboot_required"))
        if type(raw["reboot_required"]) is not bool:
            raise InspectionError("malformed-report")
        if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
            raise InspectionError("unsupported-report")
        observed = parse_time(raw["observed_at"])
        if observed > now or timestamp(observed) != raw["observed_at"]:
            raise InspectionError("invalid-time")
        if not isinstance(raw["services"], dict) or not set(SERVICES) <= raw["services"].keys() or len(raw["services"]) > len(SERVICES) + 16:
            raise InspectionError("malformed-services")
        for unit, evidence in raw["services"].items():
            if unit not in SERVICES and not AWG_UNIT.fullmatch(unit):
                raise InspectionError("unsupported-service")
            if evidence == {"status": "unknown"}:
                continue
            _keys(evidence, ("status", "load_state", "active_state", "sub_state", "result", "exec_main_status", "exec_main_exit_timestamp"))
            if evidence["status"] != "observed":
                raise InspectionError("malformed-service")
            fields = []
            for source, dest in (("LoadState", "load_state"), ("ActiveState", "active_state"), ("SubState", "sub_state"), ("Result", "result")):
                value = evidence[dest]
                if not isinstance(value, str) or len(value) > 32 or "\n" in value:
                    raise InspectionError("malformed-service")
                fields.append(source + "=" + value)
            code = evidence["exec_main_status"]
            if code is not None and (type(code) is not int or not 0 <= code <= 255):
                raise InspectionError("malformed-service")
            fields.append("ExecMainStatus=" + (str(code) if code is not None else ""))
            expected = service_evidence("\n".join(fields))
            exit_time = evidence["exec_main_exit_timestamp"]
            if exit_time is not None:
                if parse_time(exit_time) > observed:
                    raise InspectionError("invalid-time")
                expected["exec_main_exit_timestamp"] = timestamp(parse_time(exit_time))
            if expected != evidence:
                raise InspectionError("malformed-service")
        if manifest_evidence(raw["manifest"]) != raw["manifest"]:
            raise InspectionError("malformed-manifest")
        _keys(raw["backup"], ("latest_snapshot", "restore"))
        latest = raw["backup"]["latest_snapshot"]
        if latest_backup_evidence(latest, observed) != latest:
            raise InspectionError("malformed-backup-status")
        restore = raw["backup"]["restore"]
        if restore_evidence(restore, observed) != restore:
            raise InspectionError("malformed-restore")
        listeners = raw["listeners"]
        if listeners != {"status": "unknown"}:
            _keys(listeners, ("status", "items"))
            if listeners["status"] != "observed" or not isinstance(listeners["items"], list) or len(listeners["items"]) > 512:
                raise InspectionError("malformed-listeners")
            for item in listeners["items"]:
                _keys(item, ("protocol", "address", "port"))
                if (item["protocol"] not in ("tcp", "udp") or type(item["port"]) is not int
                        or not 1 <= item["port"] <= 65535 or _address(item["address"]) != item["address"]):
                    raise InspectionError("malformed-listeners")
        return raw
    except (TypeError, ValueError, KeyError, AttributeError):
        raise InspectionError("malformed-report") from None


def observation_status(report, now):
    """Observation completeness, never a client/protocol health verdict."""
    if any(s.get("active_state") == "failed" for s in report["services"].values()):
        return "error"
    evidence = [*report["services"].values(), report["manifest"], report["listeners"], report["backup"]["restore"]]
    if any(item["status"] == "unknown" for item in evidence):
        return "unknown"
    if (now - parse_time(report["observed_at"]) > dt.timedelta(minutes=5)
            or any(item["status"] == "stale" for item in evidence)
            or report["backup"]["restore"].get("snapshot_freshness") == "stale"
            or report["backup"]["latest_snapshot"]["status"] == "stale"):
        return "stale"
    return "observed"


if __name__ == "__main__":
    print(json.dumps(collect(), sort_keys=True))
