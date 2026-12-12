"""Local operation identities and observations. Encrypted intent stays authoritative."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
import fcntl
import os
from pathlib import Path
import stat

from device_migration_io import encoded
from device_migration_receipt import UUID
from encrypted_client_document import private_file
from opslib.safe_io import load_strict_json, write_private


class OperationConflict(ValueError):
    pass


@contextmanager
def index(operation, *, write):
    directory = Path(operation.journal_path).parent / ".device-operations"
    if write:
        directory.mkdir(mode=0o700, exist_ok=True)
    try:
        parent = os.open(directory, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY | os.O_CLOEXEC)
    except FileNotFoundError:
        if write:
            raise
        yield None
        return
    try:
        info = os.fstat(parent)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise OperationConflict("unsafe-operation-directory")
        fcntl.flock(parent, (fcntl.LOCK_EX if write else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        yield parent
    finally:
        os.close(parent)


def filename(operation):
    key = operation.manifest["id"]
    if not UUID.fullmatch(key):
        raise OperationConflict("invalid-operation-id")
    return Path(key + ".json")


def read(parent, operation):
    if parent is None:
        return None
    flags = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC | os.O_RDONLY
    try:
        descriptor = os.open(filename(operation), flags, dir_fd=parent)
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, "rb") as handle:
        if private_file(descriptor).st_size > 1024:
            raise OperationConflict("invalid-operation-record")
        row = load_strict_json(handle.read(1025))
    if (not isinstance(row, dict) or set(row) != {"request", "completed", "observed_at", "verified"}
            or type(row["completed"]) is not bool or type(row["verified"]) not in (bool, type(None))
            or (row["observed_at"] is None) != (row["verified"] is None)):
        raise OperationConflict("invalid-operation-record")
    if row["observed_at"] is not None:
        row["observed_at"] = datetime.fromisoformat(row["observed_at"]).isoformat()
    if row["request"] != operation.manifest_digest:
        raise OperationConflict("operation-identity-conflict")
    return row


def record(parent, operation, *, completed=False, verified=None):
    previous = read(parent, operation)
    row = previous or {"request": operation.manifest_digest, "completed": False, "observed_at": None, "verified": None}
    row["completed"] |= completed
    if verified is not None:
        row.update(observed_at=datetime.now(UTC).isoformat(), verified=verified)
    directory = Path(operation.journal_path).parent / ".device-operations"
    if not os.path.samestat(os.fstat(parent), directory.lstat()):
        raise OperationConflict("operation-store-changed")
    write_private(filename(operation), encoded(row), dir_fd=parent, publish="replace" if previous else "no-replace")


def dispatch(operation, command, approval):
    with index(operation, write=command not in {"plan", "status"}) as parent:
        previous = read(parent, operation)
        if command == "plan":
            if previous:
                raise OperationConflict("operation-id-already-used")
            return operation.inspect()[-1]
        if command == "status":
            result = operation.status()
            if previous and previous["observed_at"]:
                result["last_verification"] = {k: previous[k] for k in ("observed_at", "verified")}
            return result
        if command == "prepare":
            if previous:
                raise OperationConflict("operation-id-already-used")
            result = operation.prepare(approval)
            record(parent, operation)
            return result
        if command not in {"run", "resume", "verify"}:
            raise ValueError("invalid-operation-command")
        status = operation.status()
        if status.get("archived"):
            raise OperationConflict("operation-archived")
        if status["phase"] == "complete":
            if approval is not None:
                raise OperationConflict("unexpected-verification-approval")
            try:
                result = operation.verify()
            except (Exception, KeyboardInterrupt):
                record(parent, operation, completed=True, verified=False)
                raise
            record(parent, operation, completed=True, verified=True)
            return result
        if command == "verify" or (previous and previous["completed"]):
            raise OperationConflict("operation-incomplete")
        result = operation.run(approval)
        record(parent, operation, completed=result["phase"] == "complete")
        return result
