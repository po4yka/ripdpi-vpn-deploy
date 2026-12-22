"""Private operator input admission in scripts/opslib/deploy_inputs.py."""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

import pytest

from opslib import deploy_inputs
from opslib.deploy_inputs import DeployError


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    path = tmp_path.resolve() / "inputs"
    path.mkdir(mode=0o700)
    return path


def _file(path: Path, data: bytes = b"private", mode: int = 0o600) -> Path:
    path.write_bytes(data)
    path.chmod(mode)
    return path


def test_reads_an_owner_only_file(directory: Path) -> None:
    path = _file(directory / "input")
    assert deploy_inputs.read_input(path, private=True, exact_mode=0o600) == b"private"


def test_symlinked_file_is_refused(directory: Path) -> None:
    target = _file(directory / "target")
    link = directory / "link"
    link.symlink_to(target)
    with pytest.raises(DeployError, match="^unreadable or unsafe input$"):
        deploy_inputs.read_input(link)


@pytest.mark.parametrize(("mode", "options"), [
    (0o640, {"private": True}), (0o604, {"private": True}), (0o620, {}), (0o602, {}),
    (0o400, {"private": True, "exact_mode": 0o600}),
])
def test_wrong_permissions_are_refused(directory: Path, mode: int, options: dict) -> None:
    path = _file(directory / "input", mode=mode)
    with pytest.raises(DeployError, match="^unsafe input file$"):
        deploy_inputs.read_input(path, **options)


def test_public_input_may_be_world_readable(directory: Path) -> None:
    assert deploy_inputs.read_input(_file(directory / "input", mode=0o644)) == b"private"


def test_directory_that_others_can_write_is_refused(directory: Path) -> None:
    path = _file(directory / "input")
    directory.chmod(0o777)
    with pytest.raises(DeployError, match="^unsafe input directory$"):
        deploy_inputs.read_input(path)


def test_hard_linked_file_and_fifo_are_refused(directory: Path) -> None:
    path = _file(directory / "input")
    os.link(path, directory / "second")
    os.mkfifo(directory / "fifo", 0o600)
    for candidate in (path, directory / "fifo"):
        with pytest.raises(DeployError, match="^unsafe input file$"):
            deploy_inputs.read_input(candidate)


def test_size_limits(directory: Path) -> None:
    empty = _file(directory / "empty", b"")
    full = _file(directory / "full", b"x" * 9)
    assert deploy_inputs.read_input(empty, allow_empty=True) == b""
    assert deploy_inputs.read_input(full, limit=9) == b"x" * 9
    for path, limit in ((empty, 9), (full, 8)):
        with pytest.raises(DeployError, match="^empty or oversized input$"):
            deploy_inputs.read_input(path, limit=limit)


def test_refusal_does_not_name_the_path(directory: Path) -> None:
    with pytest.raises(DeployError) as caught:
        deploy_inputs.read_input(directory / "device-alpha")
    assert "device-alpha" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_approved_digest_is_enforced(directory: Path) -> None:
    path = _file(directory / "input")
    entry = {"sha256": hashlib.sha256(b"private").hexdigest(), "private": True}
    token = deploy_inputs.APPROVED_INPUTS.set({"files": {str(path): entry}, "trees": {}})
    try:
        assert deploy_inputs.read_input(path) == b"private"
        path.write_bytes(b"changed")
        with pytest.raises(DeployError, match="^approved deployment input changed$"):
            deploy_inputs.read_input(path)
    finally:
        deploy_inputs.APPROVED_INPUTS.reset(token)


@pytest.mark.parametrize("change", ["content", "mode", "replacement"])
def test_fence_detects_a_change_after_the_read(directory: Path, change: str) -> None:
    path = _file(directory / "input")
    data, fence = deploy_inputs.read_fenced_input(path)
    assert data == b"private"
    deploy_inputs.verify_input_fence(fence)
    if change == "content":
        path.write_bytes(b"PRIVATE")
    elif change == "mode":
        path.chmod(0o400)
    else:
        os.replace(_file(directory / "other"), path)
    with pytest.raises(DeployError, match="^input changed during validation$"):
        deploy_inputs.verify_input_fence(fence)


def test_private_file_creates_once_and_never_follows_a_link(directory: Path) -> None:
    path = directory / "snapshot"
    assert deploy_inputs.private_file(path, b"one") == path
    assert path.read_bytes() == b"one" and stat.S_IMODE(path.lstat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        deploy_inputs.private_file(path, b"two")
    link = directory / "link"
    link.symlink_to(directory / "elsewhere")
    with pytest.raises(FileExistsError):
        deploy_inputs.private_file(link, b"two")
    assert path.read_bytes() == b"one" and not (directory / "elsewhere").exists()


@pytest.mark.parametrize("dirty", [b"", b" M file\n"])
def test_source_identity_marks_or_refuses_a_dirty_tree(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, dirty: bytes) -> None:
    def run(command: list[str], **_options: object) -> tuple[int, bytes]:
        return 0, dirty if command[0] == "git" else {"--revision": b"a" * 40, "--digest": b"b" * 64}[command[1]]

    monkeypatch.setattr(deploy_inputs, "run_command", run)
    clean = {"DEPLOY_SOURCE_REVISION": "a" * 40, "DEPLOYABLE_SOURCE_DIGEST": "b" * 64}
    if dirty:
        with pytest.raises(DeployError, match="^clean source required$"):
            deploy_inputs.source_identity(tmp_path, {}, require_clean=True)
        clean["DEPLOY_SOURCE_DIRTY"] = "1"
    assert deploy_inputs.source_identity(tmp_path, {}, require_clean=not dirty) == clean


@pytest.mark.parametrize("value", [b"", b"a" * 39, b"A" * 40])
def test_source_identity_refuses_a_malformed_revision(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: bytes) -> None:
    monkeypatch.setattr(deploy_inputs, "run_command", lambda command, **_options: (0, b"" if command[0] == "git" else value))
    with pytest.raises(DeployError, match="^source identity unavailable$"):
        deploy_inputs.source_identity(tmp_path, {}, require_clean=True)
