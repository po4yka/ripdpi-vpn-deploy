"""Private durable file writes, strict JSON parsing and canonical JSON for operator scripts.

Every write keeps the same floor, and no parameter turns it off: the parent
and every file are opened with O_NOFOLLOW, the requested mode is set on the
open descriptor, the file is fsynced before publication and the directory
after it, and a failed call leaves no new file behind (except a replace whose
directory fsync fails after the rename). The parameters carry
only the deliberate differences between callers: the mode, replace or
no-replace publication, and a directory descriptor for callers that check
their own directory chain.

A duplicate-key error never contains the key, because keys can be device or
target names.
"""
from __future__ import annotations

import contextlib
import errno
import json
import os
import secrets
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_NEW_FILE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC


def _check_mode(mode: int) -> None:
    if mode & ~0o770:
        raise ValueError("private file mode must not grant world access or special bits")


@contextlib.contextmanager
def _parent(path: Path, dir_fd: int | None) -> Iterator[tuple[int, str]]:
    if dir_fd is not None:
        name = os.fspath(path)
        if name in {"", ".", ".."} or "/" in name:
            raise ValueError("a name under dir_fd must be one path component")
        yield dir_fd, name
        return
    path = Path(path)
    if path.name in {"", ".", ".."}:
        raise ValueError("target path has no file name")
    fd = os.open(path.parent, _DIRECTORY_FLAGS)
    try:
        yield fd, path.name
    finally:
        os.close(fd)


def _fill(fd: int, data: bytes, mode: int) -> None:
    os.fchmod(fd, mode)
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]
    os.fsync(fd)


def _remove_if_created(parent: int, name: str, created: os.stat_result | None) -> None:
    """Remove name only while it still holds the file that this call created."""
    if created is None:
        return
    with contextlib.suppress(OSError):
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if (current.st_dev, current.st_ino) == (created.st_dev, created.st_ino):
            os.unlink(name, dir_fd=parent)


def write_private(
    path: Path,
    data: bytes,
    *,
    mode: int = 0o600,
    publish: Literal["replace", "no-replace"] = "replace",
    dir_fd: int | None = None,
) -> os.stat_result:
    """Write data to a random temporary file and publish it at path.

    "replace" replaces an existing file; "no-replace" raises FileExistsError
    when the name exists. A symbolic link at path or as its parent raises
    OSError. Returns the status of the published file. When the directory
    fsync fails after a replace, the new content stays and OSError is raised.
    """
    _check_mode(mode)
    if publish not in ("replace", "no-replace"):
        raise ValueError("publish must be 'replace' or 'no-replace'")
    with _parent(path, dir_fd) as (parent, name):
        if publish == "replace":
            with contextlib.suppress(FileNotFoundError):
                current = os.stat(name, dir_fd=parent, follow_symlinks=False)
                if stat.S_ISLNK(current.st_mode):
                    raise OSError(errno.ELOOP, "target is a symbolic link")
        temporary = ".safe-io-" + secrets.token_hex(16)
        fd = -1
        created: os.stat_result | None = None
        try:
            fd = os.open(temporary, _NEW_FILE_FLAGS, 0o600, dir_fd=parent)
            created = os.fstat(fd)
            _fill(fd, data, mode)
            if publish == "replace":
                os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
            else:
                os.link(
                    temporary,
                    name,
                    src_dir_fd=parent,
                    dst_dir_fd=parent,
                    follow_symlinks=False,
                )
                os.unlink(temporary, dir_fd=parent)
            os.fsync(parent)
            return os.fstat(fd)
        except BaseException:
            _remove_if_created(parent, temporary, created)
            if publish == "no-replace":
                _remove_if_created(parent, name, created)
            raise
        finally:
            if fd >= 0:
                os.close(fd)


def create_private(
    path: Path, data: bytes, *, mode: int = 0o600, dir_fd: int | None = None
) -> os.stat_result:
    """Create path exclusively and write data into it.

    The name is reserved before the content is written. An existing name
    raises FileExistsError. A failed write removes the file only while the
    name still holds the file that this call created.
    """
    _check_mode(mode)
    with _parent(path, dir_fd) as (parent, name):
        fd = -1
        created: os.stat_result | None = None
        try:
            fd = os.open(name, _NEW_FILE_FLAGS, 0o600, dir_fd=parent)
            created = os.fstat(fd)
            _fill(fd, data, mode)
            os.fsync(parent)
            return os.fstat(fd)
        except BaseException:
            _remove_if_created(parent, name, created)
            raise
        finally:
            if fd >= 0:
                os.close(fd)


def unique_object(
    pairs: list[tuple[str, Any]], *, error: type[Exception] = ValueError
) -> dict[str, Any]:
    """Build a JSON object and raise error for a repeated key, without naming it."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise error("duplicate JSON object key")
        result[key] = value
    return result


def load_strict_json(raw: bytes | str, *, error: type[Exception] = ValueError) -> Any:
    """Parse JSON, refusing repeated keys; every parse failure raises error."""
    try:
        return json.loads(raw, object_pairs_hook=lambda pairs: unique_object(pairs, error=error))
    except error:
        raise
    except (ValueError, RecursionError) as exc:
        raise error("invalid JSON document") from exc


def canonical_json(value: Any) -> bytes:
    """Encode value as sorted, compact ASCII JSON; NaN and infinities raise ValueError."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def canonical_line(value: Any) -> bytes:
    """Encode value as canonical JSON with one final newline, the form of files on disk."""
    return canonical_json(value) + b"\n"


def is_canonical_line(raw: bytes, value: Any) -> bool:
    """Say whether raw is exactly the canonical line of value; a value that JSON cannot hold is not."""
    try:
        return raw == canonical_line(value)
    except (ValueError, RecursionError):
        return False
