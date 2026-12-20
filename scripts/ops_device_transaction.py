"""Serialize a fleet snapshot and publish a verified set of encrypted documents."""
from __future__ import annotations

import fcntl
import os
import shutil
import stat
from contextlib import ExitStack, contextmanager
from pathlib import Path

import device_lifecycle
import encrypted_client_document as encrypted
from ops_device_artifacts import Refused


@contextmanager
def document_lock(path):
    lock = Path(str(path) + ".new-client.lock")
    flags = os.O_NOFOLLOW | os.O_RDWR | os.O_CLOEXEC | os.O_NONBLOCK
    try:
        fd = os.open(lock, flags | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
    except FileExistsError:
        fd = os.open(lock, flags)
        created = False
    try:
        info = encrypted.private_file(fd)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused("device-authority-busy") from None
        if not os.path.samestat(info, lock.lstat()):
            raise Refused("private-lock-changed")
        try:
            yield lock, info
        finally:
            if created and os.path.samestat(info, lock.lstat()):
                lock.unlink()
    finally:
        os.close(fd)


def revision(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
            or info.st_mode & 0o022 or info.st_size > encrypted.MAX_BYTES):
        raise Refused("unsafe-device-source")
    return encrypted.identity(info)


def verify(snapshot):
    if any(revision(path) != expected for path, expected in snapshot.items()):
        raise Refused("device-authority-changed")


def require_reconciled(root):
    if os.path.lexists(root / "config/.device-transaction"):
        raise Refused("device-transaction-recovery-required")


@contextmanager
def locked_snapshot(root, paths, inputs):
    config = root / "config"
    for directory in (config, root / "requests"):
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise Refused("unsafe-device-directory")
    with ExitStack() as locks:
        held = [locks.enter_context(document_lock(path)) for path in sorted(paths.values())]
        require_reconciled(root)
        snapshot = {path: revision(path) for path in [*paths.values(), config / "device-generation"]}
        snapshot.update({lock: encrypted.identity(info) for lock, info in held})
        snapshot.update(inputs)
        verify(snapshot)
        yield snapshot


def sync(directory):
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def publish(root, paths, documents, changes, prepared, content, snapshot):
    work = root / "config/.device-transaction"
    work.mkdir(mode=0o700)
    backups = work / "before"
    generation = root / "config/device-generation"
    installed = {}
    recover = False
    try:
        backups.mkdir(mode=0o700)
        for key, candidate in changes.items():
            source = paths[key]
            staged = work / source.name
            shutil.copyfile(source, staged)
            staged.chmod(0o600)

            def transform(current, key=key, candidate=candidate):
                if current != documents[key]:
                    raise Refused("device-authority-changed")
                return device_lifecycle.postimage(current, candidate)

            encrypted.operate(staged, transform)
        for name, data in ((prepared.name, content), (generation.name, prepared.stem + "\n")):
            with (work / name).open("x") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        destinations = [*(paths[key] for key in changes), generation, prepared]
        snapshot = {**snapshot, prepared: None}
        existing = {path for path in destinations if snapshot[path] is not None}
        verify(snapshot)
        for destination in destinations:
            if destination in existing:
                backup = backups / destination.name
                shutil.copy2(destination, backup)
                with backup.open("rb") as backup_stream:
                    os.fsync(backup_stream.fileno())
        for directory in (backups, work, work.parent):
            sync(directory)
        recover = True
        try:
            for destination in destinations:
                verify(snapshot)
                staged = work / destination.name
                info = staged.lstat()
                installed[destination] = info
                os.replace(staged, destination)
                current = destination.lstat()
                if not os.path.samestat(info, current):
                    raise Refused("device-authority-changed")
                snapshot[destination] = encrypted.identity(current)
                sync(destination.parent)
            verify(snapshot)
        except BaseException:
            for destination, info in reversed(installed.items()):
                if revision(destination) != snapshot[destination]:
                    raise Refused("device-transaction-recovery-required") from None
                if (work / destination.name).exists():
                    continue
                if not os.path.samestat(destination.lstat(), info):
                    raise Refused("device-transaction-recovery-required") from None
                if destination not in existing:
                    destination.unlink()
                else:
                    os.replace(backups / destination.name, destination)
                sync(destination.parent)
            recover = False
            raise
        recover = False
    finally:
        if not recover:
            shutil.rmtree(work)
