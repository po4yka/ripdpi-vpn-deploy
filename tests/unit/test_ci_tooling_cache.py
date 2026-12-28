"""CI caches preserve pinned installs and consolidated validator coverage."""

import os
from pathlib import Path
import re
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
SETUP = "$/.github/actions/setup-ci-python"
DISPOSABLE_SETUP = "$/.github/actions/setup-disposable-ci"
GALAXY_JOBS = {"ansible", "molecule", "molecule-failure-scenarios", "molecule-full-stack"}
NATIVE_JOBS = {"native-runtime", "transport-runtime-acceptance", "transport-native-acceptance"}
PYTHON_JOBS = GALAXY_JOBS | {"actionlint", "python-validators", "unit-tests", "bats-test"} | NATIVE_JOBS
VALIDATORS = {
    "yamllint -c .yamllint.yml .",
    "python3 scripts/check-secrets-coverage.py",
    "python3 scripts/check-templates-render.py",
    "python3 scripts/check-xray-breaking-changes.py",
    "python3 scripts/render-snapshots.py",
    "python3 scripts/validate-secrets.py",
    "python3 scripts/validate-bundle.py",
}
OLD_CONTEXTS = {
    "yamllint", "secrets-coverage", "templates-render", "jinja snapshot diff",
    "secrets schema (lenient on example)",
}


NATIVE_PACKAGE_JOBS = {
    "transport-runtime-acceptance": ("--snapshot 20261101T120000Z", (
        "nftables=1.0.9-1ubuntu0.1", "libnftables1=1.0.9-1ubuntu0.1",
        "nginx=1.24.0-2ubuntu7.19", "nginx-common=1.24.0-2ubuntu7.19")),
    "transport-native-acceptance": ("-o Acquire::Retries=5", (
        "nftables=1.0.9-1ubuntu0.2", "libnftables1=1.0.9-1ubuntu0.2")),
}


def run_native_package_install(tmp_path, job_name, failed_calls):
    """Run the job's container install script with stub apt-get failing its first calls."""
    job = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"][job_name]
    step = next(step["run"] for step in job["steps"]
                if "apt-get" in step.get("run", "") and "docker exec" in step["run"])
    body = re.search(r"/bin/bash -eu -c '(.*?)'\n", step, re.DOTALL).group(1)
    calls, stubs = tmp_path / "apt-get.calls", tmp_path / "bin"
    stubs.mkdir()
    for name, script in {
        "apt-get": f'echo "$*" >> "{calls}"\n[ "$(wc -l < "{calls}")" -gt {failed_calls} ]\n',
        "sleep": "exit 0\n", "chmod": "exit 0\n", "install": "exit 0\n", "mount": "exit 0\n",
        "chown": "exit 0\n",
    }.items():
        (stubs / name).write_text("#!/bin/sh\n" + script)
        (stubs / name).chmod(0o755)
    result = subprocess.run(["bash", "-eu", "-c", body], capture_output=True, text=True, timeout=30,
                            env={**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}"})
    return result, calls.read_text().splitlines()


@pytest.mark.parametrize("job_name", sorted(NATIVE_PACKAGE_JOBS))
@pytest.mark.parametrize("failed_calls", [0, 1, 3])
def test_native_package_pins_retry_the_archive_until_it_serves_them(tmp_path, job_name, failed_calls):
    source, pins = NATIVE_PACKAGE_JOBS[job_name]
    result, calls = run_native_package_install(tmp_path, job_name, failed_calls)
    assert result.returncode == 0, result.stderr
    assert calls and all(source in call for call in calls)
    assert all("APT::Update::Error-Mode=any" in call for call in calls if call.endswith(" update"))
    install = calls[-1].split()
    assert "install" in install
    for pin in pins:
        assert pin in install


@pytest.mark.parametrize("job_name", sorted(NATIVE_PACKAGE_JOBS))
def test_native_package_install_fails_after_bounded_archive_outage(tmp_path, job_name):
    source, _ = NATIVE_PACKAGE_JOBS[job_name]
    result, calls = run_native_package_install(tmp_path, job_name, failed_calls=1000)
    assert result.returncode == 1
    assert "::error::" in result.stdout + result.stderr
    assert len(calls) == 5 and all(source in call for call in calls)


def test_runner_apt_installs_refresh_lists_through_the_shared_action():
    apt_update = "$/.github/actions/apt-update"
    checked = 0
    for workflow in sorted((ROOT / ".github/workflows").glob("*.yml")):
        for name, job in (yaml.safe_load(workflow.read_text()).get("jobs") or {}).items():
            steps = job.get("steps") or []
            for index, step in enumerate(steps):
                script = step.get("run", "")
                if "docker exec" in script or not re.search(r"\bapt-get\b", script):
                    continue
                checked += 1
                if "Dir::Etc::sourceparts=-" in script:
                    continue
                assert "apt-get update" not in script, (workflow.name, name)
                assert any(s.get("uses") == apt_update for s in steps[:index]), (workflow.name, name)
    assert checked >= 9
    action = yaml.safe_load((ROOT / ".github/actions/apt-update/action.yml").read_text())
    script = action["runs"]["steps"][0]["run"]
    for option in ("Dir::Etc::sourcelist=/etc/apt/sources.list.d/ubuntu.sources",
                   "Dir::Etc::sourceparts=-", "APT::Update::Error-Mode=any"):
        assert option in script
    assert "allow-insecure" not in script.lower() and "trusted=yes" not in script


def test_all_ci_python_consumers_share_the_pinned_cached_install():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    disposable_steps = yaml.safe_load(
        (ROOT / ".github/actions/setup-disposable-ci/action.yml").read_text()
    )["runs"]["steps"]
    expanded_steps = {
        name: [child for step in job.get("steps", []) for child in (
            disposable_steps if step.get("uses") == DISPOSABLE_SETUP else [step]
        )]
        for name, job in jobs.items()
    }
    consumers = {
        name: [step for step in steps if step.get("uses") == SETUP]
        for name, steps in expanded_steps.items()
    }
    assert {name for name, steps in consumers.items() if steps} == PYTHON_JOBS
    for name in PYTHON_JOBS:
        assert len(consumers[name]) == 1
        assert consumers[name][0].get("with", {}).get("galaxy", "false") == (
            "true" if name in GALAXY_JOBS | NATIVE_JOBS else "false"
        )
        if name in GALAXY_JOBS:
            assert jobs[name]["env"]["ANSIBLE_COLLECTIONS_PATH"] == "${{ github.workspace }}/.ansible/collections"
    assert not any(
        "pip install" in step.get("run", "")
        for steps in expanded_steps.values() for step in steps
    )


def test_cache_keys_follow_locks_and_never_skip_dependency_validation():
    action = yaml.safe_load((ROOT / ".github/actions/setup-ci-python/action.yml").read_text())
    steps = action["runs"]["steps"]
    python = next(step for step in steps if step.get("uses", "").startswith("actions/setup-python@"))
    assert python["with"] == {
        "python-version": "3.13", "cache": "pip", "cache-dependency-path": "requirements.txt",
    }
    pip = next(step for step in steps if "pip install" in step.get("run", ""))
    assert "if" not in pip
    assert pip["run"] == "python -m pip install --require-hashes --no-deps -r requirements.txt"
    cache = next(step for step in steps if step.get("uses", "").startswith("actions/cache@"))
    assert re.fullmatch(r"actions/cache@[0-9a-f]{40}", cache["uses"])
    assert cache["with"]["path"] == "${{ github.workspace }}/.ansible/collections"
    key = cache["with"]["key"]
    for value in ("runner.os", "runner.arch", "steps.python.outputs.python-version",
                  "hashFiles('requirements.txt', 'requirements.yml')"):
        assert value in key
    assert "hashFiles('.github/actions/setup-ci-python/collections.sha256')" in key
    assert "restore-keys" not in cache["with"]
    galaxy = next(step for step in steps if step.get("run") == "bash scripts/install-ansible-collections.sh")
    assert galaxy["if"] == "inputs.galaxy == 'true'"
    assert galaxy["env"]["ANSIBLE_COLLECTIONS_PATH"] == cache["with"]["path"]


def test_galaxy_outage_uses_verified_archives_and_rechecks_the_lock():
    directory = ROOT / ".github/actions/setup-ci-python"
    action = yaml.safe_load((directory / "action.yml").read_text())
    assert action["runs"]["steps"][-1]["run"] == "bash scripts/install-ansible-collections.sh"
    run = (ROOT / "scripts/install-ansible-collections.sh").read_text()
    assert "set -euo pipefail" in run
    assert 'ansible-galaxy collection install -r requirements.yml --collections-path "$ANSIBLE_COLLECTIONS_PATH"' in run
    assert "exit 1" in run
    assert run.index("for attempt in 1 2 3") < run.index("HTTP Code: 5[0-9]{2}") < run.index("curl ")
    assert "https://codeload.github.com/ansible-collections/" in run
    assert run.index("sha256sum -c -") < run.index("tar -xzf") < run.index("install --offline")
    assert run.rstrip().endswith('install --offline --collections-path "$ANSIBLE_COLLECTIONS_PATH" -r requirements.yml')
    entries = (directory / "collections.sha256").read_text().splitlines()
    archives = set()
    for entry in entries:
        match = re.fullmatch(r"[0-9a-f]{64}  ([a-z._]+)-[0-9a-f]{40}\.tar\.gz", entry)
        assert match
        archives.add(match[1])
    direct = yaml.safe_load((ROOT / "requirements.yml").read_text())["collections"]
    assert archives == {item["name"] for item in direct} | {"community.library_inventory_filtering"}
    assert len(entries) == len(archives)


def test_local_validation_installs_the_same_collections_before_lint_and_syntax():
    makefile = (ROOT / "Makefile").read_text()
    assert "ansible-collections:\n\tbash scripts/install-ansible-collections.sh" in makefile
    assert "ansible-syntax-check: ansible-collections" in makefile
    assert "validate ansible-syntax-check: export ANSIBLE_COLLECTIONS_PATH := $(CURDIR)/.ansible/collections" in makefile
    validate = makefile.split("validate: terraform-init ansible-syntax-check", 1)[1].split("\n\n", 1)[0]
    assert validate.index("refresh_schemas()") < validate.index("ansible-lint --offline $(ANSIBLE_DIR)")
    assert "ANSIBLE_LINT_NODEPS" not in validate


@pytest.mark.parametrize(("final_status", "expected_downloads"), [(403, 0), (503, 1)])
def test_galaxy_fallback_rejects_client_errors_and_bad_archives(tmp_path, final_status, expected_downloads):
    directory = tmp_path / ".github/actions/setup-ci-python"
    directory.mkdir(parents=True)
    (directory / "collections.sha256").write_bytes((ROOT / ".github/actions/setup-ci-python/collections.sha256").read_bytes())
    commands = {
        "ansible-galaxy": (
            'echo "$*" >> attempts\n'
            'status=503\n'
            f'if [ "$(wc -l < attempts)" -eq 3 ]; then status={final_status}; fi\n'
            'echo "https://galaxy.ansible.com (HTTP Code: $status)" >&2\nexit 1'
        ),
        "sleep": "exit 0",
        "curl": 'echo "$*" >> downloads\nprintf "corrupt" > "${!#}"',
        "tar": "touch extracted",
    }
    for name, body in commands.items():
        path = tmp_path / name
        path.write_text("#!/usr/bin/env bash\n" + body + "\n")
        path.chmod(0o755)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/install-ansible-collections.sh")], cwd=tmp_path,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}, capture_output=True, text=True, timeout=15,
    )
    assert result.returncode != 0
    assert len((tmp_path / "attempts").read_text().splitlines()) == 3
    downloads = tmp_path / "downloads"
    assert (len(downloads.read_text().splitlines()) if downloads.exists() else 0) == expected_downloads
    assert not (tmp_path / "extracted").exists()


def test_combined_validators_preserve_every_check_and_required_context():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    job = jobs["python-validators"]
    assert "python-validators" in jobs["required"]["needs"]
    assert "if" not in job and "continue-on-error" not in job
    steps = job["steps"]
    for command in VALIDATORS:
        matching = [step for step in steps if step.get("run") == command]
        assert len(matching) == 1
        assert matching[0]["if"] == "${{ !cancelled() }}"
        assert "continue-on-error" not in matching[0]
    assert not OLD_CONTEXTS.intersection(item.get("name") for item in jobs.values())


def _matrix_rows(job):
    matrix = job.get("strategy", {}).get("matrix", {})
    if "include" in matrix:
        return matrix["include"]
    [(key, values)] = matrix.items()
    return [{key: value} for value in values]


def _evaluate_row_condition(condition, row):
    if condition is None:
        return True
    function = re.fullmatch(r"(contains|startsWith)\(matrix\.([\w-]+), '([^']*)'\)", condition)
    if function:
        value = str(row[function[2]])
        return function[3] in value if function[1] == "contains" else value.startswith(function[3])
    equal = re.fullmatch(r"matrix\.([\w-]+) == '([^']*)'", condition)
    assert equal, condition
    return str(row[equal[1]]) == equal[2]


def test_disk_reserving_lanes_free_the_hosted_toolchains_before_setup():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    freeing = set()
    for name, job in jobs.items():
        steps = job.get("steps", [])
        cleanup = [step for step in steps if step.get("uses") == "$/.github/actions/free-runner-disk"]
        if not cleanup:
            continue
        assert len(cleanup) == 1, name
        assert steps.index(cleanup[0]) == 1 and steps[0]["uses"].startswith("actions/checkout@"), name
        for row in _matrix_rows(job):
            if _evaluate_row_condition(cleanup[0].get("if"), row):
                freeing.add((name, " ".join(f"{key}={value}" for key, value in sorted(row.items()))))
    assert freeing == {
        ("molecule", "roles=observability_kuma"),
        ("molecule", "roles=hysteria observability_agent observability_deadman"),
        ("molecule", "roles=xray honeypot observability_control_plane intrusion_prevention"),
        ("molecule-failure-scenarios", "role=observability_agent scenario=enabled"),
        ("molecule-failure-scenarios", "role=observability_control_plane scenario=enabled"),
        ("molecule-failure-scenarios", "role=observability_deadman scenario=enabled"),
        ("native-runtime", "goals=test-native-runtime part=1 runtime-group=1"),
        ("native-runtime", "goals=test-native-runtime part=2 runtime-group=2"),
    }
    action = yaml.safe_load((ROOT / ".github/actions/free-runner-disk/action.yml").read_text())
    script = action["runs"]["steps"][0]["run"]
    assert "set -euo pipefail" in script and script.count("df -h /") == 2
    for path in ("/usr/share/dotnet", "/usr/local/lib/android", "/opt/ghc", "/opt/hostedtoolcache/CodeQL"):
        assert path in script
    assert 'sudo rm -rf -- "$path"' in script and "hostedtoolcache/Python" not in script
    assert 'wait "$pid"' in script
