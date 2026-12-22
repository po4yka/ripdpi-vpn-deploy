"""Admission of private operator inputs and of the source identity.

The deploy controller, recovery, device lifecycle and SSH ownership read the
same private files and bind the same committed source. They share these
functions, so an input that one of them refuses is refused by all of them.
"""
import hashlib
import os
import re
import shlex
import stat
from contextvars import ContextVar
from pathlib import Path

import fleet_inspection
from bootstrap_readiness import run_command
from opslib.safe_io import create_private

APPROVED_INPUTS = ContextVar('approved_deploy_inputs', default=None)


class DeployError(Exception):
    """Categorical public errors; never include inputs or subprocess output."""


def private_file(path, data):
    """Write one new owner-only snapshot durably and return its path."""
    create_private(path, data)
    return path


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


def checked(command, *, environment, cwd, timeout=15, capture=False, stream=False):
    status, output = run_command(command, environment=environment, cwd=cwd, timeout=timeout,
                                 capture=capture, stream=stream)
    if status:
        raise DeployError("local command failed")
    return output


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
