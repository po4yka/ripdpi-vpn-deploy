"""Commit all files in a recipient handoff with one pointer replacement."""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import stat
from uuid import uuid4

from vpnd.protected_file import open_private


FILES = {"index.html", "config.singbox.json", "qr.svg", "qr-ripdpi.svg"}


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
def generation(root: Path):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError("share output must be owner-controlled")
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        old = previous_bundle(root)
        stage = root / ("generation-" + uuid4().hex)
        link = root / (".current-" + uuid4().hex)
        stage.mkdir(mode=0o700)
        try:
            yield stage
            descriptor = os.open(stage, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            if not os.path.samestat(info, root.lstat()):
                raise ValueError("share output directory changed")
            os.symlink(stage.name, link.name, dir_fd=directory)
            os.replace(link.name, "current", src_dir_fd=directory, dst_dir_fd=directory)
            os.fsync(directory)
        finally:
            if not os.path.samestat(info, root.lstat()):
                raise ValueError("share output directory changed")
            link.unlink(missing_ok=True)
            if not (root / "current").is_symlink() or os.readlink(root / "current") != stage.name:
                retire(directory, stage.name)
        if old is not None:
            retire(directory, old.name)
    finally:
        os.close(directory)


def retire(directory, name):
    descriptor = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=directory)
    try:
        for item in os.listdir(descriptor):
            if item in FILES:
                os.unlink(item, dir_fd=descriptor)
        os.rmdir(name, dir_fd=directory)
    finally:
        os.close(descriptor)
