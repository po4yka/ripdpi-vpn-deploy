"""Commit all files in a recipient handoff with one pointer replacement."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import stat
from uuid import uuid4

from vpnd.protected_file import open_private, write_private


FILES = {"index.html", "config.singbox.json", "qr.svg", "qr-ripdpi.svg"}
PENDING = ".publication.json"


def identity(path):
    if path is None:
        return None
    info = path.lstat()
    return [path.name, info.st_dev, info.st_ino]


def reconcile(root, directory, current):
    """Retire only the inactive directory of the recorded switch, even after interruption."""
    marker = root / PENDING
    if not os.path.lexists(marker):
        return
    with open_private(marker) as handle:
        pair = json.loads(handle.read(1025))
    active = identity(current)
    if not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1] or active not in pair:
        raise ValueError("current bundle differs from pending publication")
    inactive = pair[1] if pair[0] == active else pair[0]
    os.fsync(directory)
    if inactive is not None:
        if (not isinstance(inactive, list) or len(inactive) != 3 or not isinstance(inactive[0], str)
                or not re.fullmatch("generation-[0-9a-f]{32}", inactive[0])
                or current is not None and inactive[0] == current.name):
            raise ValueError("invalid pending bundle")
        try:
            retire(directory, inactive)
        except FileNotFoundError:
            if os.path.lexists(root / inactive[0]):
                raise
    os.fsync(directory)
    os.unlink(PENDING, dir_fd=directory)
    os.fsync(directory)


def previous_bundle(root):
    for name in FILES:
        if os.path.lexists(root / name):
            raise ValueError("existing flat bundle or symlink, select a fresh --out directory")
    current = root / "current"
    if not os.path.lexists(current):
        return None
    if not current.is_symlink() or current.lstat().st_uid != os.getuid():
        raise ValueError("invalid current bundle link")
    name = os.readlink(current)
    if not re.fullmatch("generation-[0-9a-f]{32}", name):
        raise ValueError("invalid current bundle target")
    old = root / name
    info = old.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("unsafe current bundle")
    contents = set(os.listdir(old))
    if "index.html" not in contents or not contents <= FILES:
        raise ValueError("unexpected files in current bundle")
    for item in contents:
        with open_private(old / item):
            pass
    return old


@contextmanager
def generation(root: Path, check_authority):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError("share output must be owner-controlled")
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        old = previous_bundle(root)
        reconcile(root, directory, old)
        stage = root / ("generation-" + uuid4().hex)
        link = root / (".current-" + uuid4().hex)
        stage.mkdir(mode=0o700)
        staged = identity(stage)
        try:
            write_private(root / PENDING, json.dumps([identity(old), staged]).encode())
            os.fsync(directory)
            yield stage
            descriptor = os.open(stage, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            if not os.path.samestat(info, root.lstat()) or identity(stage) != staged:
                raise ValueError("share output directory changed")
            os.symlink(stage.name, link.name, dir_fd=directory)
            check_authority()
            os.replace(link.name, "current", src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            if not os.path.samestat(info, root.lstat()):
                raise ValueError("share output directory changed")
            active = (root / "current").is_symlink() and os.readlink(root / "current") == stage.name
            try:
                link.unlink(missing_ok=True)
                if os.path.lexists(root / PENDING):
                    reconcile(root, directory, previous_bundle(root))
                elif not active:
                    retire(directory, staged)
            except (OSError, ValueError) as error:
                if active:
                    raise RuntimeError(
                        f"bundle activated at {stage}, durability or cleanup unconfirmed. "
                        "Check current and retry with the same output directory."
                    ) from error
                raise
    finally:
        os.close(directory)


def retire(directory, recorded):
    name, device, inode = recorded
    descriptor = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=directory)
    try:
        info = os.fstat(descriptor)
        contents = set(os.listdir(descriptor))
        if ((info.st_dev, info.st_ino) != (device, inode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or not contents <= FILES):
            raise ValueError("unsafe retired bundle")
        for item in contents:
            os.unlink(item, dir_fd=descriptor)
        os.rmdir(name, dir_fd=directory)
    finally:
        os.close(descriptor)
