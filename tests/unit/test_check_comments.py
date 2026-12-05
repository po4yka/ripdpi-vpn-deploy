"""Comment ban: what the scanner counts as a comment, and the ratchet over it."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check-comments.py"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "tests").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts" / "check-comments.py")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


def _write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)


def _run(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", "scripts/check-comments.py", *args], cwd=repo, capture_output=True, text=True
    )


def _comments(repo: Path, name: str) -> list[tuple[int, str]]:
    out = _run(repo, "--list", name)
    assert out.returncode == 0, out.stderr
    return [(c["line"], c["text"].strip()) for c in map(json.loads, out.stdout.splitlines())]


@pytest.mark.parametrize(
    ("name", "text", "expected"),
    [
        ("a.py", "x = '# not'  # real\n# block\n", [(1, "real"), (2, "block")]),
        ("a.py", "import os  # noqa: F401\nx = 1  # type: ignore\n", []),
        (
            "a.sh",
            '#!/bin/bash\n# shellcheck disable=SC2034\nn=$# ${#x}\ncat <<EOF\n# data\nEOF\necho "#x" # gone\n',
            [(7, "gone")],
        ),
        ("a.yml", "key: 'v # q'\nother: v # note\n- uses: o/a@abc123 # v7.0.1\n", [(2, "note")]),
        (
            "a.conf.j2",
            "{# jinja #}\nlisten {{ '#' if x }};\n# rendered\n{{ ansible_managed | comment }}\n",
            [(1, "jinja"), (3, "rendered")],
        ),
        ("a.tf", 'a = "#x" // slash\n/* one\ntwo */\n', [(1, "slash"), (2, "/* one"), (3, "two */")]),
        (
            "p.rego",
            "# METADATA\n# title: rule\npackage p\n# why\n",
            [(4, "why")],
        ),
        ("Makefile", "x := 1 # set\n\\#notcomment\nt:\n\t@# quiet\n\t-@echo a@#b\n", [(1, "set"), (4, "quiet")]),
        ("tests/fixtures/f.sh", "# fixture data\n", []),
        ("t/.terraform.lock.hcl", "# This file is maintained automatically by \"tofu init\".\n", []),
    ],
)
def test_scanner_finds_comments_but_not_strings_data_or_directives(repo, name, text, expected) -> None:
    _write(repo, {name: text})
    assert _comments(repo, name) == expected


def test_ratchet_refuses_new_comments_and_unrecorded_removals(repo) -> None:
    _write(repo, {"a.py": "# one\n# two\nx = 1\n"})
    assert "--update" in _run(repo).stderr
    assert _run(repo, "--update").returncode == 0
    assert json.loads((repo / "tests/comment-baseline.json").read_text()) == {"a.py": 2}
    assert _run(repo).returncode == 0

    _write(repo, {"a.py": "# one\n# two\n# three\nx = 1\n", "b.sh": "echo hi # new\n"})
    grown = _run(repo)
    assert grown.returncode == 1
    assert "a.py: 3 comment lines, baseline 2" in grown.stderr
    assert "b.sh: 1 comment lines, baseline 0" in grown.stderr
    assert _run(repo, "--update").returncode == 1
    assert json.loads((repo / "tests/comment-baseline.json").read_text()) == {"a.py": 2}

    _write(repo, {"a.py": "x = 1\n", "b.sh": "echo hi\n"})
    shrunk = _run(repo)
    assert shrunk.returncode == 1
    assert "--update" in shrunk.stderr
    assert _run(repo, "--update").returncode == 0
    assert json.loads((repo / "tests/comment-baseline.json").read_text()) == {}
    assert _run(repo).returncode == 0


def test_node_bound_baseline_files_are_exempt(repo):
    bound = "ansible/roles/baseline/files/sshd_bundle.py"
    _write(repo, {"tests/comment-baseline.json": "{}\n", bound: "# kept\nx = 1\n",
                  "ansible/roles/baseline/files/other.py": "# new\n"})
    result = _run(repo)
    assert result.returncode == 1 and "other.py" in result.stdout + result.stderr and bound not in result.stdout + result.stderr
