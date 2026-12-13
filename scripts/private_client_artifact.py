"""Publish one new recipient artifact through private directory authority."""
from contextlib import contextmanager, suppress
from encrypted_client_document import CommittedPublication
import os
from pathlib import Path
import secrets
import stat


def _open_parent(destination):
    path = Path(os.path.abspath(destination))
    repository = Path(__file__).resolve().parents[1]
    if path.is_relative_to(repository) and not path.is_relative_to(repository / 'secrets/local'):
        raise ValueError('unsafe-recipient-output')
    for directory in (path.parent, *path.parent.parents):
        info = directory.lstat()
        sticky = info.st_uid == 0 and info.st_mode & stat.S_ISVTX
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.getuid())
                or (info.st_mode & 0o022 and not sticky)):
            raise ValueError('unsafe-recipient-output')
    parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        directory = os.fstat(parent)
        if directory.st_uid != os.getuid() or stat.S_IMODE(directory.st_mode) != 0o700:
            raise ValueError('unsafe-recipient-output')
    except BaseException:
        os.close(parent)
        raise
    return path, parent, directory


@contextmanager
def _reserve(destination):
    path, parent, directory = _open_parent(destination)
    descriptor = None
    created = None
    complete = False
    try:
        descriptor = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=parent)
        created = os.fstat(descriptor)

        def validate():
            current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
            current_directory = path.parent.lstat()
            if ((current.st_dev, current.st_ino) != (created.st_dev, created.st_ino)
                    or current.st_uid != os.getuid() or current.st_nlink != 1
                    or stat.S_IMODE(current.st_mode) != 0o600
                    or (current_directory.st_dev, current_directory.st_ino) != (directory.st_dev, directory.st_ino)
                    or current_directory.st_uid != os.getuid()
                    or stat.S_IMODE(current_directory.st_mode) != 0o700):
                raise ValueError('recipient-output-changed')

        def write(payload):
            remaining = memoryview(payload.encode())
            while remaining:
                count = os.write(descriptor, remaining)
                if count <= 0:
                    raise OSError('recipient-publication-refused')
                remaining = remaining[count:]
            os.fsync(descriptor)
            validate()
            os.fsync(parent)

        try:
            yield write, validate, parent, created
        except CommittedPublication:
            complete = True
            raise
        complete = True
    finally:
        try:
            if not complete and created is not None:
                with suppress(FileNotFoundError):
                    current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                    if (current.st_dev, current.st_ino) == (created.st_dev, created.st_ino):
                        os.unlink(path.name, dir_fd=parent)
        finally:
            try:
                if descriptor is not None:
                    os.close(descriptor)
            finally:
                os.close(parent)


@contextmanager
def new_output(destination):
    """Reserve a private destination before credential mutation; rollback on failure."""
    with _reserve(destination) as (write, validate, _, _created):
        yield write, validate


def publish(destination, payload):
    with new_output(destination) as (write, _validate):
        write(payload)


def _identity(info):
    return f'{info.st_dev}:{info.st_ino}'


def _withdraw(parent, name, quarantine, verified):
    os.mkdir(quarantine, 0o700, dir_fd=parent)
    private = os.open(quarantine, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        os.rename(name, 'file', src_dir_fd=parent, dst_dir_fd=private)
        moved = os.stat('file', dir_fd=private, follow_symlinks=False)
        if not os.path.samestat(verified, moved):
            os.link('file', name, src_dir_fd=private, dst_dir_fd=parent, follow_symlinks=False)
            os.unlink('file', dir_fd=private)
            raise ValueError('device-output-conflict')
        os.unlink('file', dir_fd=private)
    finally:
        os.close(private)
        os.rmdir(quarantine, dir_fd=parent)


def reconcile_device_output(destination, expected, record, *, revoke):
    path, parent, _ = _open_parent(destination)
    try:
        stage = record['stage']
        quarantine = stage + '.withdraw'
        try:
            os.stat(quarantine, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise ValueError('device-output-withdrawal-unconfirmed')
        for name in (stage, path.name):
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
            except FileNotFoundError:
                continue
            with os.fdopen(fd, 'rb') as stream:
                info = os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or _identity(info) != record['identity']
                        or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600
                        or info.st_nlink != 1 and not (name == stage and info.st_nlink == 2
                            and os.path.samestat(info, os.stat(path.name, dir_fd=parent, follow_symlinks=False)))):
                    raise ValueError('device-output-conflict')
                actual = stream.read(len(expected) + 1)
                if (not expected.startswith(actual) or name == path.name and actual != expected
                        or not os.path.samestat(info, os.stat(name, dir_fd=parent, follow_symlinks=False))):
                    raise ValueError('device-output-conflict')
                if name == path.name and not revoke:
                    os.fsync(parent)
                    return True
                _withdraw(parent, name, quarantine, info)
        os.fsync(parent)
        return False
    finally:
        os.close(parent)


def publish_device_output(destination, expected, record, remember):
    path = Path(destination)
    if record and reconcile_device_output(path, expected, record, revoke=False):
        return
    if os.path.lexists(path):
        raise ValueError('device-output-conflict')
    stage = '.device-' + secrets.token_hex(16)
    with _reserve(path.with_name(stage)) as (write, _validate, parent, created):
        remember({'stage': stage, 'identity': _identity(created)})
        write(expected.decode())
        os.link(stage, path.name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        if not all(os.path.samestat(created, os.stat(name, dir_fd=parent, follow_symlinks=False))
                   for name in (path.name, stage)):
            raise ValueError('recipient-output-changed')
        os.unlink(stage, dir_fd=parent)
        os.fsync(parent)
