"""Executable contract for the offline exact-source bundle helper."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "scripts/build-awg-source-bundle.sh"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, stdout=subprocess.PIPE)


def _clean_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "source"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Bundle Test")
    _git(repo, "config", "user.email", "bundle@example.invalid")
    (repo / "tracked.txt").write_text("tracked\n")
    _git(repo, "add", "tracked.txt")
    _git(repo, "commit", "-qm", "test: seed source")
    return repo


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_bundle_helper_rejects_untracked_input(tmp_path: Path) -> None:
    repo = _clean_repo(tmp_path)
    (repo / "untracked.txt").write_text("must not be omitted\n")

    completed = subprocess.run(
        [str(HELPER), "--repo", str(repo), "--output", str(tmp_path / "out.bundle")],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    assert completed.returncode != 0
    assert "including untracked files" in completed.stderr
    assert not (tmp_path / "out.bundle").exists()


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_bundle_helper_reports_commit_bundle_and_archive_digests(
    tmp_path: Path,
) -> None:
    repo = _clean_repo(tmp_path)
    output = tmp_path / "out.bundle"

    completed = subprocess.run(
        [str(HELPER), "--repo", str(repo), "--output", str(output)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    receipt = json.loads(completed.stdout)

    assert output.is_file()
    assert set(receipt) == {
        "sourceArchiveSha256",
        "sourceBundleSha256",
        "sourceSha",
    }
    assert len(receipt["sourceSha"]) == 40
    assert len(receipt["sourceBundleSha256"]) == 64
    assert len(receipt["sourceArchiveSha256"]) == 64


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_bundle_helper_uses_python_tempfiles_beside_atomic_output(
    tmp_path: Path,
) -> None:
    source = HELPER.read_text()
    repo = _clean_repo(tmp_path)
    output_parent = tmp_path / "owner controlled output"
    output_parent.mkdir(mode=0o700)
    output = output_parent / "source.bundle"

    completed = subprocess.run(
        [str(HELPER), "--repo", str(repo), "--output", str(output)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )

    assert "tempfile.mkstemp" in source
    assert "$(mktemp" not in source
    assert "os.replace" in source
    assert json.loads(completed.stdout)["sourceBundleSha256"]
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert list(output_parent.iterdir()) == [output]


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_bundle_helper_cleans_sibling_tempfiles_on_failure(tmp_path: Path) -> None:
    repo = _clean_repo(tmp_path)
    output_parent = tmp_path / "private output"
    output_parent.mkdir(mode=0o700)
    output = output_parent / "source.bundle"
    real_git = shutil.which("git")
    assert real_git is not None
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    git_stub = bin_dir / "git"
    git_stub.write_text(
        "#!/usr/bin/env bash\n"
        "if [[ $1 == bundle && $2 == verify ]]; then exit 17; fi\n"
        f'exec {real_git!r} "$@"\n'
    )
    git_stub.chmod(0o700)

    completed = subprocess.run(
        [str(HELPER), "--repo", str(repo), "--output", str(output)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
    )

    assert completed.returncode == 17
    assert list(output_parent.iterdir()) == []


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_bundle_helper_rejects_head_change_during_generation(tmp_path: Path) -> None:
    repo = _clean_repo(tmp_path)
    output_parent = tmp_path / "private output"
    output_parent.mkdir(mode=0o700)
    output = output_parent / "source.bundle"
    real_git = shutil.which("git")
    assert real_git is not None
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    git_stub = bin_dir / "git"
    git_stub.write_text(
        "#!/usr/bin/env bash\n"
        "if [[ $1 == -C && $3 == bundle && $4 == create ]]; then\n"
        f"  {real_git!r} -C \"$2\" commit --allow-empty -qm 'test: race HEAD'\n"
        "fi\n"
        f'exec {real_git!r} "$@"\n'
    )
    git_stub.chmod(0o700)

    completed = subprocess.run(
        [str(HELPER), "--repo", str(repo), "--output", str(output)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
    )

    assert completed.returncode != 0
    assert "source HEAD changed" in completed.stderr
    assert list(output_parent.iterdir()) == []


def test_bundle_builder_rejects_symlink_output() -> None:
    source = (ROOT / "scripts/build-awg-source-bundle.sh").read_text()
    assert '[[ ! -L "$output" ]]' in source
    assert "git bundle verify" in source


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_bundle_builder_emits_exact_clean_head_and_rejects_dirty_tree(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    secure = tmp_path / "secure"
    repo.mkdir()
    secure.mkdir(mode=0o700)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "test@example.invalid"],
        check=True,
    )
    (repo / "source").write_text("one\n")
    subprocess.run(["git", "-C", str(repo), "add", "source"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "test"], check=True)
    expected = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()
    output = secure / "source.bundle"

    built = subprocess.run(
        [
            str(ROOT / "scripts/build-awg-source-bundle.sh"),
            "--repo",
            str(repo),
            "--output",
            str(output),
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    metadata = json.loads(built.stdout)
    assert metadata["sourceSha"] == expected
    assert (
        metadata["sourceBundleSha256"]
        == __import__("hashlib").sha256(output.read_bytes()).hexdigest()
    )
    assert len(metadata["sourceArchiveSha256"]) == 64
    subprocess.run(
        ["git", "bundle", "verify", str(output)], check=True, capture_output=True
    )

    (repo / "source").write_text("dirty\n")
    rejected = subprocess.run(
        [
            str(ROOT / "scripts/build-awg-source-bundle.sh"),
            "--repo",
            str(repo),
            "--output",
            str(output),
        ],
        text=True,
        capture_output=True,
    )
    assert rejected.returncode != 0
    assert "source changes, including untracked files" in rejected.stderr
