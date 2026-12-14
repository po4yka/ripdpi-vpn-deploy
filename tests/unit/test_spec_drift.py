"""Every spec names the code it covers, and code changes without their spec warn."""

import os
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/check-spec-drift.py"


def _run(*args, **env):
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=ROOT, capture_output=True, text=True,
                          check=False, env={**os.environ, "GITHUB_ACTIONS": "", **env})


def _covers():
    specs = sorted(p for p in (ROOT / "docs/specs").rglob("*.md") if p.name != "README.md")
    result = {}
    for spec in specs:
        lines = spec.read_text().splitlines()
        assert lines[2].startswith("Covers: `"), f"{spec.relative_to(ROOT)}: line 3 is not a Covers line"
        result[spec.relative_to(ROOT).as_posix()] = lines[2].removeprefix("Covers: ").strip("`").split("`, `")
    return result


def _tracked():
    return subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()


def _covered_file():
    covers = _covers()
    code = next(path for path in _tracked() if fnmatchcase(path, next(iter(covers.values()))[0]))
    return code, [spec for spec, globs in covers.items() if any(fnmatchcase(code, glob) for glob in globs)]


def test_every_spec_covers_only_globs_that_match_tracked_files():
    tracked = _tracked()
    stale = [f"{spec}: {glob}" for spec, globs in _covers().items() for glob in globs
             if glob.startswith("docs/") or not any(fnmatchcase(path, glob) for path in tracked)]
    assert not stale, "Covers globs that match no tracked code file:\n" + "\n".join(stale)


def test_code_change_without_its_spec_warns_and_never_fails():
    code, owners = _covered_file()
    result = _run(code)
    assert result.returncode == 0
    assert result.stdout == f"spec drift: {code} changed but its spec did not: {', '.join(owners)}\n"


def test_changing_the_spec_with_the_code_is_silent():
    code, owners = _covered_file()
    result = _run(code, *owners)
    assert result.returncode == 0 and result.stdout == ""


def test_uncovered_files_are_silent_and_ci_gets_an_annotation():
    assert _run("CHANGELOG.md").stdout == ""
    code, _ = _covered_file()
    assert _run(code, GITHUB_ACTIONS="true").stdout.startswith(f"::warning file={code}::")
