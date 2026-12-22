"""Offline AWG client toolchain installer: archive safety, reuse, activation and locking."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shlex
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLCHAIN = ROOT / "scripts/install-awg-client-tools.py"


def _load_toolchain():
    spec = importlib.util.spec_from_file_location("awg_toolchain_installer", TOOLCHAIN)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_vendor_archive_rejects_traversal_links_duplicates_and_non_vendor(
    tmp_path: Path,
) -> None:
    module = _load_toolchain()

    def archive_with(entries: list[tuple[str, bytes | None, str]]) -> io.BytesIO:
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for name, payload, kind in entries:
                member = tarfile.TarInfo(name)
                if kind == "symlink":
                    member.type = tarfile.SYMTYPE
                    member.linkname = "../../escape"
                    archive.addfile(member)
                else:
                    raw = payload or b""
                    member.size = len(raw)
                    archive.addfile(member, io.BytesIO(raw))
        stream.seek(0)
        return stream

    malicious = (
        [("../escape", b"x", "file")],
        [("vendor/link", None, "symlink")],
        [("outside/file", b"x", "file")],
        [("vendor/file", b"one", "file"), ("vendor/file", b"two", "file")],
    )
    for entries in malicious:
        with tarfile.open(fileobj=archive_with(entries), mode="r:") as archive:
            with pytest.raises(ValueError, match="unsafe|only vendor"):
                module.extract_vendor(archive, tmp_path / "source")
        assert not (tmp_path / "escape").exists()


def test_existing_toolchain_reuse_rejects_content_and_mode_tampering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load_toolchain()
    monkeypatch.setattr(module, "ROOT_UID", os.geteuid())
    monkeypatch.setattr(module, "ROOT_GID", os.getegid())
    target = tmp_path / "toolchain"
    (target / "bin").mkdir(parents=True)
    (target / "bin/amneziawg-go").write_bytes(b"go")
    (target / "bin/awg").write_bytes(b"tools")
    (target / "bin/awg-quick").write_bytes(b"quick")
    (target / "source").write_bytes(b"source")
    (target / "manifest.json").write_bytes(b"{}\n")
    for binary in (target / "bin").iterdir():
        binary.chmod(0o755)
    module.freeze_tree(target)
    inputs = {
        "goBundleSha256": "a" * 64,
        "goCommit": "b" * 40,
        "toolsBundleSha256": "c" * 64,
        "toolsCommit": "d" * 40,
        "vendorSha256": "e" * 64,
    }
    binaries = {
        name: module.digest(target / "bin" / name) for name in module.BINARY_NAMES
    }
    manifest = {
        "schemaVersion": module.MANIFEST_SCHEMA,
        "inputs": inputs,
        "binaries": binaries,
        "treeSha256": module.tree_digest(target),
    }
    (target / "manifest.json").chmod(0o600)
    (target / "manifest.json").write_bytes(module.canonical(manifest))
    (target / "manifest.json").chmod(0o400)
    assert module.validate_existing(target, inputs) == binaries

    original_manifest = (target / "manifest.json").read_bytes()
    manifest["treeSha256"] = "f" * 64
    (target / "manifest.json").chmod(0o600)
    (target / "manifest.json").write_bytes(module.canonical(manifest))
    (target / "manifest.json").chmod(0o400)
    with pytest.raises(ValueError, match="modified"):
        module.validate_existing(target, inputs)
    (target / "manifest.json").chmod(0o600)
    (target / "manifest.json").write_bytes(original_manifest)
    (target / "manifest.json").chmod(0o400)

    (target / "bin/awg").chmod(0o600)
    with pytest.raises(ValueError, match="metadata"):
        module.validate_existing(target, inputs)
    (target / "bin/awg").chmod(0o700)
    (target / "bin/awg").write_bytes(b"tampered")
    (target / "bin/awg").chmod(0o500)
    with pytest.raises(ValueError, match="modified"):
        module.validate_existing(target, inputs)


def test_existing_legacy_toolchain_permissions_are_hardened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load_toolchain()
    monkeypatch.setattr(module, "ROOT_UID", os.geteuid())
    monkeypatch.setattr(module, "ROOT_GID", os.getegid())
    target = tmp_path / "toolchain"
    (target / "bin").mkdir(parents=True)
    for name in module.BINARY_NAMES:
        binary = target / "bin" / name
        binary.write_bytes(name.encode())
        binary.chmod(0o755)
    (target / "source").write_bytes(b"source")
    (target / "manifest.json").write_bytes(b"{}\n")
    for path in [*target.rglob("*"), target]:
        mode = 0o555 if path.is_dir() or path.stat().st_mode & 0o111 else 0o444
        path.chmod(mode)
    inputs = {
        "goBundleSha256": "a" * 64,
        "goCommit": "b" * 40,
        "toolsBundleSha256": "c" * 64,
        "toolsCommit": "d" * 40,
        "vendorSha256": "e" * 64,
    }
    binaries = {
        name: module.digest(target / "bin" / name) for name in module.BINARY_NAMES
    }
    manifest = {
        "schemaVersion": module.MANIFEST_SCHEMA,
        "inputs": inputs,
        "binaries": binaries,
        "treeSha256": module.tree_digest(target),
    }
    (target / "manifest.json").chmod(0o644)
    (target / "manifest.json").write_bytes(module.canonical(manifest))
    (target / "manifest.json").chmod(0o444)

    assert module.harden_legacy_tree(target, inputs) == binaries
    assert stat.S_IMODE(target.stat().st_mode) == 0o500
    assert stat.S_IMODE((target / "bin").stat().st_mode) == 0o500
    assert stat.S_IMODE((target / "source").stat().st_mode) == 0o400
    assert stat.S_IMODE((target / "manifest.json").stat().st_mode) == 0o400
    for name in module.BINARY_NAMES:
        assert stat.S_IMODE((target / "bin" / name).stat().st_mode) == 0o500


@pytest.fixture(params=[0o022, 0o077], ids=["umask022", "umask077"])
def toolchain_umask(request):
    previous = os.umask(request.param)
    try:
        yield
    finally:
        os.umask(previous)


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_digest_keyed_build_activates_complete_clean_host_command_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, toolchain_umask
) -> None:
    module = _load_toolchain()
    monkeypatch.setattr(module, "ROOT_UID", os.geteuid())
    monkeypatch.setattr(module, "ROOT_GID", os.getegid())
    monkeypatch.setattr(module, "BASE", tmp_path / "toolchains")
    monkeypatch.setattr(module, "ACTIVE_LINK", tmp_path / "active-bin")
    monkeypatch.setattr(module, "COMMAND_DIR", tmp_path / "bin")
    monkeypatch.setattr(module, "LOCK_DIR", tmp_path / "lock")
    monkeypatch.setattr(module, "LOCK_FILE", tmp_path / "lock/lane.lock")

    def bundle(name: str, files: dict[str, bytes]) -> tuple[Path, str]:
        repo = tmp_path / name
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "config", "user.name", "test"], check=True
        )
        subprocess.run(
            ["git", "-C", str(repo), "config", "user.email", "test@example.invalid"],
            check=True,
        )
        for relative, payload in files.items():
            path = repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        if name == "tools":
            (repo / "src/wg-quick/awg").symlink_to("../wg")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "fixture"], check=True)
        commit = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True,
            text=True,
            capture_output=True,
        ).stdout.strip()
        output = tmp_path / f"{name}.bundle"
        subprocess.run(
            ["git", "-C", str(repo), "bundle", "create", str(output), "HEAD"],
            check=True,
        )
        output.chmod(0o600)
        return output, commit

    fixture = tmp_path / "canonical-fixture"
    script = (ROOT / "ansible/roles/amneziawg/molecule/default/files/prepare-sources.sh").read_text()
    script = script.replace("fixture=/opt/molecule-awg-fixture", "fixture=" + shlex.quote(str(fixture)))
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment["GIT_DEFAULT_HASH"] = "sha1"
    subprocess.run(["sh", "-c", script], env=environment, check=True, capture_output=True, timeout=30)
    go_source = fixture / "amneziawg-go"
    go_commit = subprocess.check_output(["git", "-C", str(go_source), "rev-parse", "HEAD"], text=True).strip()
    assert go_commit == "c477e2aa7b49a02381861e8ce41170e9c1f615eb"
    go_bundle = tmp_path / "go.bundle"
    subprocess.run(["git", "-C", str(go_source), "bundle", "create", str(go_bundle), "HEAD"],
                   check=True, capture_output=True, timeout=30)
    go_bundle.chmod(0o600)
    assets = ROOT / "ansible/roles/amneziawg/files"
    correction = json.loads(subprocess.check_output(
        [module.sys.executable, str(assets / "awg_source_correction.py"), "describe", "--commit", go_commit], text=True))
    monkeypatch.setattr(module, "CORRECTION_BASE", tmp_path / "corrections")
    correction_directory = module.CORRECTION_BASE / ("awg-source-" + correction["digest"])
    correction_directory.mkdir(parents=True, mode=0o755)
    for name in module.CORRECTION_FILES:
        shutil.copyfile(assets / name, correction_directory / name)
        (correction_directory / name).chmod(0o644)
        os.chown(correction_directory / name, os.geteuid(), os.getegid())
    tools_bundle, tools_commit = bundle(
        "tools",
        {
            "src/Makefile": b"all:\n\t@true\n",
            "src/wg-quick/linux.bash": b"#!/usr/bin/env bash\nexit 0\n",
        },
    )
    vendor = tmp_path / "vendor.tar"
    with tarfile.open(vendor, mode="w") as archive:
        payload = b"fixture\n"
        member = tarfile.TarInfo("vendor/modules.txt")
        member.size = len(payload)
        archive.addfile(member, io.BytesIO(payload))
    vendor.chmod(0o600)

    outside = tmp_path / "outside-build"
    outside.write_bytes(b"preserve external link target")

    builds = []

    def fixture_make(path: Path) -> None:
        builds.append(path.name)
        if path.name == "amneziawg-go":
            subprocess.run(["make"], cwd=path, check=True, capture_output=True, timeout=30)
        else:
            output = path / "wg"
            output.write_bytes(b"synthetic tools activation fixture; no tunnel")
            output.chmod(0o755)
            (path / "build-link").symlink_to(outside)

    monkeypatch.setattr(module, "run_offline_make", fixture_make)
    args = SimpleNamespace(
        go_bundle=go_bundle,
        go_bundle_sha256=module.digest(go_bundle),
        go_commit=go_commit,
        tools_bundle=tools_bundle,
        tools_bundle_sha256=module.digest(tools_bundle),
        tools_commit=tools_commit,
        vendor_archive=vendor,
        vendor_sha256=module.digest(vendor),
        correction_directory=correction_directory,
        correction_digest=correction["digest"],
    )

    legacy_inputs = {"goBundleSha256": args.go_bundle_sha256, "goCommit": args.go_commit,
                     "toolsBundleSha256": args.tools_bundle_sha256, "toolsCommit": args.tools_commit,
                     "vendorSha256": args.vendor_sha256}
    legacy_id = __import__("hashlib").sha256(module.canonical(legacy_inputs)).hexdigest()
    legacy = module.BASE / legacy_id
    (legacy / "bin").mkdir(parents=True)
    for name in module.BINARY_NAMES:
        path = legacy / "bin" / name
        path.write_bytes(b"retained legacy activation fixture: " + name.encode())
        path.chmod(0o700)
    (legacy / "manifest.json").write_bytes(b"{}\n")
    module.freeze_tree(legacy)
    legacy_binaries = {name: module.digest(legacy / "bin" / name) for name in module.BINARY_NAMES}
    legacy_manifest = {"schemaVersion": module.MANIFEST_SCHEMA, "inputs": legacy_inputs,
                       "binaries": legacy_binaries, "treeSha256": module.tree_digest(legacy)}
    (legacy / "manifest.json").chmod(0o600)
    (legacy / "manifest.json").write_bytes(module.canonical(legacy_manifest))
    (legacy / "manifest.json").chmod(0o400)
    assert module.validate_existing(legacy, legacy_inputs) == legacy_binaries
    module.activate_toolchain(legacy, legacy_binaries)
    retained = ((legacy / "manifest.json").read_bytes(), module.tree_digest(legacy))

    first = module.build(args)
    assert outside.read_bytes() == b"preserve external link target"
    assert first["changed"] is True
    assert first["inputs"]["goSourceCorrection"] == correction
    assert first["inputs"]["goSourceCorrection"]["profile"] == "synthetic-no-tun"
    assert first["toolchainId"] != legacy_id
    assert ((legacy / "manifest.json").read_bytes(), module.tree_digest(legacy)) == retained
    target = module.BASE / first["toolchainId"]
    assert target.is_dir()
    assert {path.name for path in target.iterdir()} == {"bin", "manifest.json"}
    assert stat.S_IMODE(target.stat().st_mode) == 0o500
    assert set(first["binaries"]) == set(module.BINARY_NAMES)
    assert module.ACTIVE_LINK.is_symlink()
    for name in module.BINARY_NAMES:
        command = module.COMMAND_DIR / name
        assert command.is_symlink()
        assert os.readlink(command) == str(module.ACTIVE_LINK / name)
        assert module.digest(command) == first["binaries"][name]
    second = module.build(args)
    assert second == {**first, "changed": False}

    command = module.COMMAND_DIR / "awg"
    command.unlink()
    command.symlink_to(tmp_path / "attacker-awg")
    repaired = module.build(args)
    assert repaired["changed"] is True
    assert os.readlink(command) == str(module.ACTIVE_LINK / "awg")
    assert builds == ["amneziawg-go", "src"]

    accepted = (module.ACTIVE_LINK.resolve(), (target / "manifest.json").read_bytes())
    args.go_commit = "0" * 40
    with pytest.raises(subprocess.CalledProcessError):
        module.build(args)
    args.go_commit = go_commit
    manifest_asset = correction_directory / "awg-source-correction.json"
    original_asset = manifest_asset.read_bytes()
    manifest_asset.write_bytes(original_asset + b"\n")
    with pytest.raises(subprocess.CalledProcessError):
        module.build(args)
    manifest_asset.write_bytes(original_asset)
    assert builds == ["amneziawg-go", "src"]
    assert (module.ACTIVE_LINK.resolve(), (target / "manifest.json").read_bytes()) == accepted


def test_activation_failure_preserves_previous_complete_toolchain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, toolchain_umask
) -> None:
    module = _load_toolchain()
    monkeypatch.setattr(module, "ROOT_UID", os.geteuid())
    monkeypatch.setattr(module, "ROOT_GID", os.getegid())
    monkeypatch.setattr(module, "ACTIVE_LINK", tmp_path / "active-bin")
    monkeypatch.setattr(module, "COMMAND_DIR", tmp_path / "bin")
    target_one = tmp_path / "toolchains/one"
    target_two = tmp_path / "toolchains/two"
    binaries: dict[str, str] = {}
    for target, marker in ((target_one, b"one"), (target_two, b"two")):
        (target / "bin").mkdir(parents=True)
        for name in module.BINARY_NAMES:
            path = target / "bin" / name
            path.write_bytes(marker + name.encode())
            path.chmod(0o500)
            if target == target_one:
                binaries[name] = module.digest(path)
    module.activate_toolchain(target_one, binaries)
    old_destination = os.readlink(module.ACTIVE_LINK)
    second_binaries = {
        name: module.digest(target_two / "bin" / name) for name in module.BINARY_NAMES
    }
    real_replace = module.replace_symlink

    def crash_before_switch(target: str, destination: Path) -> None:
        if destination == module.ACTIVE_LINK:
            raise OSError("simulated activation crash")
        real_replace(target, destination)

    monkeypatch.setattr(module, "replace_symlink", crash_before_switch)
    with pytest.raises(OSError, match="simulated activation crash"):
        module.activate_toolchain(target_two, second_binaries)
    assert os.readlink(module.ACTIVE_LINK) == old_destination
    for name in module.BINARY_NAMES:
        assert module.digest(module.COMMAND_DIR / name) == binaries[name]


@pytest.mark.parametrize(
    "kind", ["private", "writable", "symlink", "foreign_uid", "foreign_gid"]
)
def test_activation_rejects_unsafe_existing_command_directory_without_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    module = _load_toolchain()
    monkeypatch.setattr(module, "ROOT_UID", os.geteuid() + (kind == "foreign_uid"))
    monkeypatch.setattr(module, "ROOT_GID", os.getegid() + (kind == "foreign_gid"))
    command_dir = tmp_path / "bin"
    target = tmp_path / "existing-directory"
    target.mkdir()
    target.chmod({"private": 0o700, "writable": 0o777}.get(kind, 0o755))
    (target / "sentinel").write_text("must remain unchanged")
    if kind == "symlink":
        command_dir.symlink_to(target, target_is_directory=True)
    else:
        target.rename(command_dir)
        target = command_dir
    monkeypatch.setattr(module, "COMMAND_DIR", command_dir)
    before = target.stat()
    with pytest.raises(ValueError, match="AWG command directory is unsafe"):
        module.activate_toolchain(tmp_path / "not-used", {})
    after = target.stat()
    assert (after.st_mode, after.st_uid, after.st_gid, after.st_ino) == (
        before.st_mode,
        before.st_uid,
        before.st_gid,
        before.st_ino,
    )
    assert (target / "sentinel").read_text() == "must remain unchanged"
    assert command_dir.is_symlink() == (kind == "symlink")


def test_toolchain_installer_uses_nonblocking_shared_lane_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load_toolchain()
    monkeypatch.setattr(module, "ROOT_UID", os.geteuid())
    monkeypatch.setattr(module, "ROOT_GID", os.getegid())
    monkeypatch.setattr(module, "LOCK_DIR", tmp_path / "lock")
    monkeypatch.setattr(module, "LOCK_FILE", tmp_path / "lock/lane.lock")

    with module.lane_lock():
        with pytest.raises(ValueError, match="already running"):
            with module.lane_lock():
                pass
