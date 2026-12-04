"""Tests for environment-scoped Terraform workspace selection."""
from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "terraform-env.sh"
SETTINGS = 'bucket = "fixture"\nkey = "state/upcloud/terraform.tfstate"\nworkspace_key_prefix = "state/workspaces"\nuse_lockfile = true\n'
DIGEST = hashlib.sha256(SETTINGS.encode()).hexdigest()


def _terraform_stub(tmp_path: Path) -> Path:
    stub = tmp_path / "tofu"
    stub.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
printf 'TF_DATA_DIR=%s %s\\n' "$TF_DATA_DIR" "$*" >> "$STUB_LOG"
while [[ "${1:-}" == -chdir=* ]]; do shift; done
case "${1:-}" in
  init|output) exit 0 ;;
  workspace)
    case "${2:-}" in
      select)
        [[ "${3:-}" == "${EXISTING_WORKSPACE:-default}" ]] && exit 0
        exit 1
        ;;
      new) exit 0 ;;
    esac
    ;;
esac
"""
    )
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    return stub


def _run(
    tmp_path: Path,
    *,
    env_name: str,
    args: list[str],
    existing: str = "default",
    provider: str = "upcloud",
    backend_root: str | None = None,
) -> subprocess.CompletedProcess[str]:
    stub_dir = _terraform_stub(tmp_path).parent
    if backend_root is None:
        (tmp_path / "backend").mkdir(exist_ok=True)
        (tmp_path / "backend" / f"{provider}.s3.tfbackend").write_text(SETTINGS.replace("state/upcloud/", f"state/{provider}/"))
        backend_root = str(tmp_path / "backend")
    env = {k: v for k, v in os.environ.items() if k != "TF_BACKEND_ROOT"} | {
        "TF_BACKEND_ROOT": backend_root,
        "PATH": f"{stub_dir}:{os.environ['PATH']}",
        "STUB_LOG": str(tmp_path / "terraform.log"),
        "PROVIDER": provider,
        "ENV": env_name,
        "EXISTING_WORKSPACE": existing,
    }
    return subprocess.run(["bash", str(SCRIPT), *args], cwd=REPO_ROOT, env=env, text=True, capture_output=True)


def test_prod_keeps_legacy_default_workspace(tmp_path: Path) -> None:
    result = _run(tmp_path, env_name="prod", args=["output", "-raw", "server_ipv4"])

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "terraform.log").read_text().splitlines() == [
        f"TF_DATA_DIR={REPO_ROOT / 'terraform/providers/upcloud/.terraform-env/default' / DIGEST} -chdir={REPO_ROOT / 'terraform/providers/upcloud'} workspace select default",
        f"TF_DATA_DIR={REPO_ROOT / 'terraform/providers/upcloud/.terraform-env/default' / DIGEST} -chdir={REPO_ROOT / 'terraform/providers/upcloud'} output -raw server_ipv4",
    ]


def test_init_creates_missing_nonprod_workspace(tmp_path: Path) -> None:
    result = _run(tmp_path, env_name="green-2026", args=["init", "-input=false"])

    assert result.returncode == 0, result.stderr
    lines = (tmp_path / "terraform.log").read_text().splitlines()
    data = REPO_ROOT / "terraform/providers/upcloud/.terraform-env/green-2026" / DIGEST
    prefix = f"TF_DATA_DIR={data} -chdir={REPO_ROOT / 'terraform/providers/upcloud'}"
    assert lines[0].startswith(prefix + " init -input=false -backend-config=")
    assert lines[0].endswith(" -backend-config=use_lockfile=true")
    assert lines[1:] == [prefix + " workspace select green-2026", prefix + " workspace new green-2026"]


def test_non_init_refuses_to_create_missing_workspace(tmp_path: Path) -> None:
    result = _run(tmp_path, env_name="green-2026", args=["output", "-raw", "server_ipv4"])

    assert result.returncode != 0
    assert "run 'make PROVIDER=upcloud ENV=green-2026 init' first" in result.stderr
    assert (tmp_path / "terraform.log").read_text().splitlines() == [
        f"TF_DATA_DIR={REPO_ROOT / 'terraform/providers/upcloud/.terraform-env/green-2026' / DIGEST} -chdir={REPO_ROOT / 'terraform/providers/upcloud'} workspace select green-2026",
    ]


# Operations roots live under terraform/ops; they hold no VPN node.
@pytest.mark.parametrize(("provider", "root"), [
    ("scaleway", "terraform/providers/scaleway"),
    ("egress-proxy", "terraform/ops/egress-proxy"),
    ("porkbun", "terraform/ops/porkbun"),
])
def test_root_is_selected_for_the_provider(tmp_path: Path, provider: str, root: str) -> None:
    result = _run(
        tmp_path,
        env_name="prod",
        args=["output", "-raw", "server_ipv4"],
        provider=provider,
    )

    assert result.returncode == 0, result.stderr
    digest = hashlib.sha256(SETTINGS.replace("upcloud", provider).encode()).hexdigest()
    data = REPO_ROOT / root / ".terraform-env/default" / digest
    assert (tmp_path / "terraform.log").read_text().splitlines() == [
        f"TF_DATA_DIR={data} -chdir={REPO_ROOT / root} workspace select default",
        f"TF_DATA_DIR={data} -chdir={REPO_ROOT / root} output -raw server_ipv4",
    ]


def test_vultr_plan_runs_control_plane_preflight_first(tmp_path: Path, stub_tofu_backend) -> None:
    stub_dir = _terraform_stub(tmp_path).parent
    python = stub_dir / "python3"
    python.write_text(
        '#!/usr/bin/env bash\n'
        f'if [[ "${{1##*/}}" == tofu_backend.py ]]; then exec "{sys.executable}" "$@"; fi\n'
        "printf 'preflight\\n' >> \"$STUB_LOG\"\n"
    )
    python.chmod(python.stat().st_mode | stat.S_IXUSR)
    env = os.environ | {
        "PATH": f"{stub_dir}:{os.environ['PATH']}",
        "STUB_LOG": str(tmp_path / "terraform.log"),
        "PROVIDER": "vultr",
        "ENV": "p2-vultr",
        "EXISTING_WORKSPACE": "p2-vultr",
        "TF_VAR_vultr_api_key": "test-key",
    }

    result = subprocess.run(
        ["bash", str(SCRIPT), "plan", "-refresh-only"],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
    )

    assert result.returncode == 0, result.stderr
    lines = (tmp_path / "terraform.log").read_text().splitlines()
    assert lines[0].endswith("workspace select p2-vultr")
    assert lines[1] == "preflight"
    assert lines[2].endswith("plan -refresh-only")


def test_operator_scripts_pass_provider_and_environment_to_wrapper() -> None:
    for script in [REPO_ROOT / "scripts/destroy.sh", REPO_ROOT / "scripts/drift-since-tag.sh"]:
        source = script.read_text()
        assert 'env PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh"' in source


def test_backup_rejects_unsafe_environment_before_reading_state() -> None:
    result = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts/backup-tf-state.sh")],
        cwd=REPO_ROOT,
        env=os.environ | {"ENV": "../escape", "PROVIDER": "upcloud"},
        text=True,
        capture_output=True,
    )

    assert result.returncode == 2
    assert "ENV must contain only letters, numbers, and hyphens" in result.stderr


def test_default_alias_refuses_before_terraform(tmp_path):
    result = _run(tmp_path, env_name="default", args=["init"])
    assert result.returncode == 2
    assert "reserved" in result.stderr
    assert not (tmp_path / "terraform.log").exists()


def test_reserved_alias_refuses_backup_and_cohort_before_private_inputs():
    for script, arguments, settings in (
        ("backup-tf-state.sh", [], {"ENV": "default"}),
        ("new-cohort.sh", ["default"], {"SOURCE_ENV": "prod"}),
        ("new-cohort.sh", ["green"], {"SOURCE_ENV": "default"}),
    ):
        result = subprocess.run(["bash", str(REPO_ROOT / "scripts" / script), *arguments],
            env=os.environ | {"PROVIDER": "upcloud", **settings},
            capture_output=True, text=True, timeout=10)
        assert result.returncode != 0
        assert "reserved" in result.stderr
        assert "missing" not in result.stderr


@pytest.mark.parametrize("source, zone", [
    ('zone = "de-fra1"\n', ""),
    ('server_name = "blue"\n', "fi-hel1"),
], ids=["no-server-name", "no-zone"])
def test_failed_cohort_rewrite_leaves_no_destination(tmp_path: Path, source: str, zone: str) -> None:
    folder = tmp_path / "upcloud"
    folder.mkdir()
    (folder / "prod.tfvars").write_text(source)
    result = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts/new-cohort.sh"), "spare", *([zone] if zone else [])],
        env=os.environ | {"PROVIDER": "upcloud", "SOURCE_ENV": "prod", "TFVARS_ROOT": str(tmp_path)},
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode != 0
    assert "missing" in result.stderr
    # A rerun must not refuse, and blue-green.sh must not adopt blue's server_name.
    assert sorted(path.name for path in folder.iterdir()) == ["prod.tfvars"]

    (folder / "prod.tfvars").write_text('server_name = "blue"\nzone = "de-fra1"\n')
    created = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts/new-cohort.sh"), "spare", "fi-hel1"],
        env=os.environ | {"PROVIDER": "upcloud", "SOURCE_ENV": "prod", "TFVARS_ROOT": str(tmp_path)},
        capture_output=True, text=True, timeout=10,
    )
    assert created.returncode == 0, created.stderr
    assert (folder / "spare.tfvars").read_text() == 'server_name = "blue-spare"\nzone = "fi-hel1"\n'
    assert sorted(path.name for path in folder.iterdir()) == ["prod.tfvars", "spare.tfvars"]


@pytest.mark.parametrize("external", [False, True])
def test_plan_reads_selected_tfvars_file(tmp_path: Path, external: bool) -> None:
    repo = tmp_path / "repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "Makefile", repo)
    shutil.copy2(REPO_ROOT / "scripts/tofu_tfvars.py", scripts)
    log = tmp_path / "calls"
    wrapper = scripts / "terraform-env.sh"
    wrapper.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$LOG"\n')
    wrapper.chmod(0o755)
    policy = scripts / "policy-plan.sh"
    policy.write_text('#!/bin/sh\ntest "$1" = check\n')
    policy.chmod(0o755)
    tfvars_root = tmp_path / 'private ops' if external else None
    folder = tfvars_root / "upcloud" if external else repo / "terraform/providers/upcloud/environments"
    folder.mkdir(parents=True)
    tfvars = folder / "prod.tfvars"
    tfvars.touch()
    environment = {k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "MAKEFILES")}
    environment.update(LOG=str(log), TFVARS_ROOT=str(tfvars_root or ""))
    plan_path = tmp_path / "private $(shell false) reviewed plan.tfplan"
    selection = ["TF_PLAN_FILE=" + str(plan_path)] if external else []
    subprocess.run(["make", "plan", "PROVIDER=upcloud", "ENV=prod", *selection], cwd=repo,
                   env=environment, check=True, capture_output=True)
    arguments = log.read_text().splitlines()
    assert "-var-file=" + str(tfvars) in arguments
    assert "-out=" + (str(plan_path) if external else "prod.tfplan") in arguments


@pytest.mark.parametrize("root", ["egress-proxy", "porkbun"])
def test_ops_tfvars_resolve_under_the_operations_root(root: str) -> None:
    env = {k: v for k, v in os.environ.items() if k != "TFVARS_ROOT"}
    result = subprocess.run([sys.executable, "scripts/tofu_tfvars.py", root, "prod"], cwd=REPO_ROOT,
                            env=env, text=True, capture_output=True, check=True)
    assert result.stdout.strip() == str(REPO_ROOT / f"terraform/ops/{root}/environments/prod.tfvars")


@pytest.mark.parametrize("root", ["egress-proxy", "porkbun"])
def test_policy_plan_reads_the_ops_plan_from_the_operations_root(tmp_path: Path, root: str) -> None:
    plan = REPO_ROOT / f"terraform/ops/{root}/policy-plan-fixture.tfplan"
    env = {k: v for k, v in os.environ.items() if k != "TF_PLAN_FILE"} | {"PROVIDER": root, "ENV": "policy-plan-fixture"}
    missing = subprocess.run(["bash", "scripts/policy-plan.sh", "check"], cwd=REPO_ROOT, env=env,
                             text=True, capture_output=True, check=False)
    assert missing.returncode == 1
    assert "saved plan is missing" in missing.stderr
    unknown = subprocess.run(["bash", "scripts/policy-plan.sh", "check"], cwd=REPO_ROOT, env=env | {"PROVIDER": "unknown"},
                             text=True, capture_output=True, check=False)
    assert unknown.returncode == 2
    assert not plan.exists()


def test_relative_tfvars_root_is_refused() -> None:
    result = subprocess.run(["make", "-n", "--no-print-directory", "plan", "TFVARS_ROOT=config/tfvars"], cwd=REPO_ROOT,
                            env={k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "MAKEFILES")},
                            text=True, capture_output=True, check=False)
    assert result.returncode != 0
    assert "TFVARS_ROOT must be an absolute path" in result.stderr


@pytest.mark.parametrize("backend_root", ["", "relative/backend"])
def test_init_refuses_without_an_absolute_backend_root(tmp_path: Path, backend_root: str) -> None:
    result = _run(tmp_path, env_name="green-2026", args=["init"], backend_root=backend_root)
    assert result.returncode == 2
    assert "TF_BACKEND_ROOT must be the absolute directory of upcloud.s3.tfbackend" in result.stderr
    assert not (tmp_path / "terraform.log").exists()


def test_init_refuses_a_missing_backend_file(tmp_path: Path) -> None:
    result = _run(tmp_path, env_name="green-2026", args=["init"], backend_root=str(tmp_path))
    assert result.returncode == 2
    assert "missing backend file" in result.stderr


def test_backend_change_selects_a_different_cache_before_output(tmp_path: Path):
    backend = tmp_path / "backend"
    backend.mkdir()
    config = backend / "upcloud.s3.tfbackend"
    for bucket in ("first", "replacement"):
        config.write_text(SETTINGS.replace("fixture", bucket))
        result = _run(tmp_path, env_name="prod", args=["output"], backend_root=str(backend))
        assert result.returncode == 0
    first, _, second, _ = (tmp_path / "terraform.log").read_text().splitlines()
    assert first.split()[0] != second.split()[0]


@pytest.mark.parametrize(("settings", "error"), [
    (SETTINGS + 'sse_customer_key = "sensitive-fixture"\n', "credential in backend file"),
    (SETTINGS.replace("upcloud", "vultr"), "backend requires key"),
    (SETTINGS.replace("state/workspaces", "env:"), "backend requires workspace_key_prefix"),
    ("use_lockfile = false\n", "use_lockfile"),
    ('use_lockfile = true\n/* old account */ access_key = "sensitive-fixture"\n', "credential in backend file"),
])
def test_wrapper_refuses_unsafe_backend_before_tofu(tmp_path: Path, settings, error):
    (tmp_path / "upcloud.s3.tfbackend").write_text(settings)
    result = _run(tmp_path, env_name="prod", args=["apply"], backend_root=str(tmp_path))
    assert result.returncode == 2 and error in result.stderr
    assert "sensitive-fixture" not in result.stderr
    assert not (tmp_path / "terraform.log").exists()
