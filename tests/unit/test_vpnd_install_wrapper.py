"""The checkout installer publishes a working launcher or leaves the previous one alone."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]

FAKE_PYTHON = """#!{python}
import os, sys
from pathlib import Path
arguments = sys.argv[1:]
if arguments[:2] == ["-m", "venv"]:
    target = Path(arguments[2]) / "bin/python"
    target.parent.mkdir(parents=True)
    target.write_text(Path(__file__).read_text())
    target.chmod(0o755)
elif arguments[:2] == ["-m", "pip"]:
    with open(os.environ["PIP_LOG_FILE"], "a") as log:
        log.write(" ".join(arguments[2:]) + "\\n")
    sys.exit(int(os.environ.get("PIP_EXIT", "0")))
elif arguments[:1] == ["-c"] and "version_info" in arguments[1]:
    sys.exit(int(os.environ.get("VERSION_EXIT", "0")))
else:
    os.execv({python!r}, [{python!r}, *arguments])
"""


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "check out"
    (root / "scripts").mkdir(parents=True)
    for name in ("install-vpnd.sh", "vpnd-cli.py"):
        shutil.copy2(ROOT / "scripts" / name, root / "scripts" / name)
    shutil.copytree(ROOT / "vpnd/src", root / "vpnd/src", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "requirements.txt"):
        shutil.copy2(ROOT / "vpnd" / name, root / "vpnd" / name)
    binary = tmp_path / "bin"
    binary.mkdir()
    (binary / "python3").write_text(FAKE_PYTHON.format(python=sys.executable))
    (binary / "python3").chmod(0o755)
    return root


def install(checkout, **environment):
    tmp_path = checkout.parent
    environment = {
        **os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "ALLOW_ROOT": "1",
        "PREFIX": str(tmp_path / "pre fix"), "PIP_LOG_FILE": str(tmp_path / "pip.log"), **environment,
    }
    return subprocess.run(["bash", str(checkout / "scripts/install-vpnd.sh")], cwd=tmp_path, env=environment,
                          capture_output=True, text=True, timeout=30, check=False)


def test_install_runs_the_checkout_from_a_hash_locked_environment(checkout):
    prefix = checkout.parent / "pre fix"
    result = install(checkout, VPN_ENV="leaked-environment")
    assert result.returncode == 0, result.stderr
    lock = checkout / "vpnd/requirements.txt"
    digest = hashlib.sha256(lock.read_bytes()).hexdigest()[:16]
    launcher = prefix / "bin/vpnd"
    version = subprocess.run([str(launcher), "--version"], capture_output=True, text=True, timeout=30, check=True)
    assert version.stdout.startswith("vpnd ")
    assert (prefix / f"lib/vpnd/env-{digest}/bin/python").is_file()
    pip = (checkout.parent / "pip.log").read_text().splitlines()
    assert pip[0].startswith("--isolated ") and pip[0].endswith(f"-r {lock}")
    assert {"--require-hashes", "--no-deps", "--only-binary=:all:"} <= set(pip[0].split())
    page = (prefix / "share/man/man1/vpnd.1").read_text()
    assert "leaked-environment" not in page
    assert install(checkout).returncode == 0
    assert (checkout.parent / "pip.log").read_text().splitlines() == pip


@pytest.mark.parametrize("failure", ["dependencies", "source"])
def test_failed_install_keeps_the_previous_command(checkout, failure):
    prefix = checkout.parent / "pre fix"
    assert install(checkout).returncode == 0
    launcher = prefix / "bin/vpnd"
    before = launcher.read_bytes()
    environments = sorted((prefix / "lib/vpnd").iterdir())
    if failure == "dependencies":
        with (checkout / "vpnd/requirements.txt").open("a") as lock:
            lock.write("\n")
        result = install(checkout, PIP_EXIT="23")
        assert sorted((prefix / "lib/vpnd").iterdir()) == environments
    else:
        (checkout / "scripts/vpnd-cli.py").write_text("raise SystemExit(9)\n")
        result = install(checkout)
    assert result.returncode != 0
    assert launcher.read_bytes() == before
    assert not list((prefix / "lib/vpnd").glob(".staging.*"))


@pytest.mark.parametrize("environment,message", [
    ({"VERSION_EXIT": "1"}, "requires Python 3.12"),
    ({"PREFIX": "relative/prefix"}, "absolute path"),
])
def test_unsupported_input_is_refused_before_the_prefix_changes(checkout, environment, message):
    result = install(checkout, **environment)
    assert result.returncode == 1 and message in result.stderr
    assert not (checkout.parent / "pre fix").exists() and not (checkout.parent / "relative").exists()
