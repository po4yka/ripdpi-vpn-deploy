"""Shared private writes and strict JSON parsing in scripts/opslib/safe_io.py."""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

from opslib import safe_io
from script_loader import load_script


def _mode(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


def _fail_fsync(monkeypatch: pytest.MonkeyPatch, *, directory: bool = False) -> None:
    real_fsync = os.fsync

    def fsync(fd: int) -> None:
        if stat.S_ISDIR(os.fstat(fd).st_mode) == directory:
            raise OSError("injected fsync failure")
        real_fsync(fd)

    monkeypatch.setattr(safe_io.os, "fsync", fsync)


def _same_status(result: os.stat_result, path: Path) -> bool:
    current = os.stat(path)
    fields = ("st_dev", "st_ino", "st_nlink", "st_ctime_ns", "st_mode", "st_size")
    return all(getattr(result, field) == getattr(current, field) for field in fields)


def test_replace_publishes_exact_bytes_and_mode_without_leftovers(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    target.write_bytes(b"old")
    target.chmod(0o644)

    result = safe_io.write_private(target, b'{"a": 1}\n')

    assert target.read_bytes() == b'{"a": 1}\n'
    assert _mode(target) == 0o600
    assert _same_status(result, target)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


def test_requested_group_mode_is_set_regardless_of_umask(tmp_path: Path) -> None:
    previous = os.umask(0o077)
    try:
        safe_io.write_private(tmp_path / "shared", b"x", mode=0o640)
    finally:
        os.umask(previous)
    assert _mode(tmp_path / "shared") == 0o640


@pytest.mark.parametrize("mode", [0o644, 0o4600, 0o2600, 0o1600])
def test_world_access_or_special_mode_is_refused_before_any_write(tmp_path: Path, mode: int) -> None:
    with pytest.raises(ValueError):
        safe_io.write_private(tmp_path / "public", b"x", mode=mode)
    with pytest.raises(ValueError):
        safe_io.create_private(tmp_path / "public", b"x", mode=mode)
    assert list(tmp_path.iterdir()) == []


def test_failed_write_keeps_target_and_removes_temporary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "state.json"
    target.write_bytes(b"old")
    _fail_fsync(monkeypatch)

    with pytest.raises(OSError, match="injected"):
        safe_io.write_private(target, b"new")

    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


@pytest.mark.parametrize("write", [safe_io.write_private, safe_io.create_private])
def test_file_then_directory_is_synced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write: object
) -> None:
    synced: list[tuple[bool, bytes | None]] = []
    real_fsync = os.fsync
    target = tmp_path / "state.json"

    def fsync(fd: int) -> None:
        content = target.read_bytes() if target.exists() else None
        synced.append((stat.S_ISDIR(os.fstat(fd).st_mode), content))
        real_fsync(fd)

    monkeypatch.setattr(safe_io.os, "fsync", fsync)
    write(target, b"x")  # type: ignore[operator]

    assert synced[0][0] is False
    assert (True, b"x") in synced[1:]


def test_failed_directory_sync_removes_no_replace_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail_fsync(monkeypatch, directory=True)
    with pytest.raises(OSError, match="injected"):
        safe_io.write_private(tmp_path / "evidence.json", b"x", publish="no-replace")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("publish", ["replace", "no-replace"])
def test_symlink_target_is_refused_and_not_written_through(tmp_path: Path, publish: str) -> None:
    victim = tmp_path / "victim"
    victim.write_bytes(b"victim")
    link = tmp_path / "link"
    link.symlink_to(victim)

    with pytest.raises(OSError):
        safe_io.write_private(link, b"attack", publish=publish)  # type: ignore[arg-type]

    assert victim.read_bytes() == b"victim"
    assert link.is_symlink()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["link", "victim"]


def test_symlink_parent_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "alias").symlink_to(real)

    with pytest.raises(OSError):
        safe_io.write_private(tmp_path / "alias" / "state.json", b"x")
    with pytest.raises(OSError):
        safe_io.create_private(tmp_path / "alias" / "state.json", b"x")

    assert list(real.iterdir()) == []


def test_no_replace_refuses_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "evidence.json"
    target.write_bytes(b"first")

    with pytest.raises(FileExistsError):
        safe_io.write_private(target, b"second", publish="no-replace")

    assert target.read_bytes() == b"first"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["evidence.json"]


def test_no_replace_publishes_absent_target(tmp_path: Path) -> None:
    target = tmp_path / "evidence.json"
    result = safe_io.write_private(target, b"first", publish="no-replace")
    assert target.read_bytes() == b"first"
    assert _mode(target) == 0o600
    assert _same_status(result, target)
    assert os.stat(target).st_nlink == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["evidence.json"]


def test_create_refuses_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "claim"
    target.write_bytes(b"first")
    with pytest.raises(FileExistsError):
        safe_io.create_private(target, b"second")
    assert target.read_bytes() == b"first"


def test_create_publishes_new_private_file(tmp_path: Path) -> None:
    target = tmp_path / "claim"
    result = safe_io.create_private(target, b"claim")
    assert target.read_bytes() == b"claim"
    assert _mode(target) == 0o600
    assert _same_status(result, target)


def test_failed_create_leaves_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fail_fsync(monkeypatch)
    with pytest.raises(OSError, match="injected"):
        safe_io.create_private(tmp_path / "claim", b"claim")
    assert list(tmp_path.iterdir()) == []


def test_failed_create_keeps_a_file_that_replaced_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "claim"
    other = tmp_path / "other"
    other.write_bytes(b"other writer")
    real_fsync = os.fsync

    def fsync(fd: int) -> None:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            os.replace(other, target)
            raise OSError("injected fsync failure")
        real_fsync(fd)

    monkeypatch.setattr(safe_io.os, "fsync", fsync)
    with pytest.raises(OSError, match="injected"):
        safe_io.create_private(target, b"claim")
    assert target.read_bytes() == b"other writer"


def test_directory_descriptor_anchors_the_write(tmp_path: Path) -> None:
    parent = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        safe_io.write_private(Path("state.json"), b"a", dir_fd=parent)
        safe_io.create_private(Path("claim"), b"b", dir_fd=parent)
        with pytest.raises(ValueError):
            safe_io.write_private(Path("sub/state.json"), b"c", dir_fd=parent)
    finally:
        os.close(parent)
    assert (tmp_path / "state.json").read_bytes() == b"a"
    assert (tmp_path / "claim").read_bytes() == b"b"


@pytest.mark.parametrize(
    "script",
    [
        "scripts/monitor-protocol-liveness.py",
        "scripts/protocol-liveness.py",
        "scripts/reality_target_monitor.py",
        "scripts/snell-refinement.py",
    ],
)
def test_migrated_state_writers_publish_private_json_and_refuse_symlinks(
    tmp_path: Path, script: str
) -> None:
    writer = load_script(script).atomic_json
    target = tmp_path / "state" / "state.json"
    writer(target, {"b": 1, "a": [2]})

    assert json.loads(target.read_text()) == {"a": [2], "b": 1}
    assert _mode(target) == 0o600
    assert sorted(p.name for p in target.parent.iterdir()) == ["state.json"]

    victim = tmp_path / "victim"
    victim.write_text("victim")
    link = target.parent / "link.json"
    link.symlink_to(victim)
    with pytest.raises(OSError):
        writer(link, {"a": 1})
    assert victim.read_text() == "victim"
    assert link.is_symlink()


def _loop_items(node: object) -> set[str]:
    # Literal loop items of every task whose own text names ../scripts/ with an item.
    items: set[str] = set()
    if isinstance(node, list):
        for child in node:
            items |= _loop_items(child)
    elif isinstance(node, dict):
        loop = node.get("loop")
        if isinstance(loop, list) and "../scripts/" in json.dumps(node, default=str):
            items |= {f"scripts/{item}" for item in loop if isinstance(item, str) and item.endswith(".py")}
        for child in node.values():
            items |= _loop_items(child)
    return items


def test_files_that_run_outside_the_checkout_do_not_import_opslib() -> None:
    # Ansible resolves ../scripts/ on the controller and sends that one file to
    # the host (copy, script, file lookup), and an install command in a workflow
    # or shell script copies one file out of scripts/, so the file cannot import opslib.
    root = Path(__file__).resolve().parents[2]

    def ls_files(*paths: str) -> list[str]:
        return subprocess.run(
            ["git", "ls-files", *paths], cwd=root, capture_output=True, text=True, check=True
        ).stdout.splitlines()

    tracked = ls_files("ansible")
    shipped = {name for name in tracked if re.fullmatch(r"ansible/roles/[^/]+/files/.+\.py", name)}
    install = re.compile(
        r"^[ \t]*(?:sudo[ \t]+(?:-\S+[ \t]+)*)?install[ \t](?:[^\n]*\\\n)*?[^\n]*?\bscripts/([A-Za-z0-9_.-]+\.py)",
        re.MULTILINE,
    )
    for name in ls_files(".github", "scripts/*.sh"):
        if (root / name).is_file() and not (root / name).is_symlink():
            shipped.update(f"scripts/{match}" for match in install.findall((root / name).read_text(errors="replace")))
    # A controller script that reads the source of another script sends that text to a host.
    source_read = re.compile(r"scripts/([A-Za-z0-9_.-]+\.py)['\"]\)\.read_(?:text|bytes)\(")
    module_read = re.compile(r"Path\((\w+)\.__file__\)\.read_(?:text|bytes)\(")
    for name in ls_files("scripts/*.py"):
        if name.count("/") != 1:
            continue
        text = (root / name).read_text(errors="replace")
        shipped.update(f"scripts/{match}" for match in source_read.findall(text))
        for alias in module_read.findall(text):
            imported = re.search(rf"^\s*import\s+(\w+)\s+as\s+{alias}\s*$|^\s*import\s+({alias})\s*$", text, re.MULTILINE)
            assert imported, f"{name}: no import for {alias}"
            shipped.add(f"scripts/{imported.group(1) or imported.group(2)}.py")
    for name in tracked:
        if not name.endswith((".yml", ".yaml", ".j2")):
            continue
        text = (root / name).read_text(errors="replace")
        shipped.update(f"scripts/{match}" for match in re.findall(r"\.\./scripts/([A-Za-z0-9_.-]+\.py)", text))
        if re.search(r"\.\./scripts/(?:\{\{\s*item|'+\s*~\s*item)", text):
            looped = _loop_items(yaml.safe_load(text))
            assert looped, f"{name}: no literal loop items for a ../scripts/ item reference"
            shipped |= looped
    assert {
        "scripts/backup-configure.py",
        "scripts/tailnet_management.py",
        "scripts/transport_socks.py",
        "scripts/payload_probe_content.py",
        "scripts/real-vps-awg-nat.py",
        "scripts/device_lifecycle_probe_worker.py",
        "scripts/fleet_inspection.py",
    } <= shipped
    # A node-side path such as /opt/.../current/scripts/ runs from a deployed tree.
    assert "scripts/real-vps-awg-nat-rotation.py" not in shipped
    importer = re.compile(r"^\s*(?:from\s+opslib\b|import\s+(?:[\w.]+\s*,\s*)*opslib\b)", re.MULTILINE)
    offenders = sorted(
        name for name in shipped
        if (root / name).is_file() and importer.search((root / name).read_text(errors="replace"))
    )
    assert offenders == []


class Refusal(Exception):
    pass


def test_duplicate_key_raises_caller_error_without_the_key() -> None:
    raw = b'{"outer": {"device-alpha": 1, "device-alpha": 2}}'
    with pytest.raises(Refusal) as caught:
        safe_io.load_strict_json(raw, error=Refusal)
    assert "device-alpha" not in str(caught.value)


def test_duplicate_key_hook_defaults_to_value_error() -> None:
    with pytest.raises(ValueError) as caught:
        json.loads('{"target-beta": 1, "target-beta": 2}', object_pairs_hook=safe_io.unique_object)
    assert "target-beta" not in str(caught.value)


@pytest.mark.parametrize(
    "raw",
    [b"{", b"[" * 100_000, b"\xff", b"1" * 5000],
    ids=["truncated", "deep-nesting", "invalid-utf8", "long-integer"],
)
def test_malformed_json_raises_caller_error(raw: bytes) -> None:
    with pytest.raises(Refusal):
        safe_io.load_strict_json(raw, error=Refusal)


def test_strict_json_returns_document() -> None:
    assert safe_io.load_strict_json(b'{"a": [1, {"b": null}]}') == {"a": [1, {"b": None}]}
