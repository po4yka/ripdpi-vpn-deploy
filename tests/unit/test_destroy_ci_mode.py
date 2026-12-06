"""Regression coverage for fail-closed CI destruction."""

from __future__ import annotations

import fcntl
import json
import hashlib
import os
import shlex
import shutil
import stat
import sys
import staging_lifecycle
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytestmark = pytest.mark.usefixtures("stub_tofu_backend")

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_UUID = "00112233-4455-4677-8899-aabbccddeeff"
STORAGE_UUID = "ffeeddcc-bbaa-4988-8766-554433221100"


@pytest.fixture(autouse=True)
def _isolated_controller_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "controller-home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("HOME", str(home))


def _test_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    for name in (
        "check-vultr-control-plane.py",
        "destroy.sh",
        "private-operator-lock.py",
        "staging-cleanup-guard.py",
        "staging_lifecycle.py",
        "tofu_state.py",
        "tofu_tfvars.py",
        "vultr-staging-cleanup-guard.py",
        "terraform-env.sh",
        "tofu_backend.py",
    ):
        shutil.copy2(REPO_ROOT / "scripts" / name, scripts / name)
    shutil.copytree(REPO_ROOT / "scripts" / "opslib", scripts / "opslib")
    for provider in ("upcloud", "hetzner", "vultr", "scaleway"):
        (root / f"terraform/providers/{provider}/environments").mkdir(parents=True)
    _audit_stub(root)
    return root


def _terraform_stub(tmp_path: Path, *, fail_apply: bool = False) -> Path:
    stub = tmp_path / "tofu"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'printf \'%s\\n\' "$*" >> "$STUB_LOG"\n'
        'TF_CHDIR=""\n'
        'while [[ "${1:-}" == -chdir=* ]]; do TF_CHDIR="${1#-chdir=}"; shift; done\n'
        'if [[ "${1:-}" == plan ]]; then for arg in "$@"; do if [[ "$arg" == -out=* ]]; then PLAN_PATH="${arg#-out=}"; [[ "$PLAN_PATH" == /* ]] || PLAN_PATH="${TF_CHDIR}/${PLAN_PATH}"; printf \'%s\\n\' guarded-plan > "$PLAN_PATH"; PLAN_MODE="$(/usr/bin/python3 -c \'import os,stat,sys; print(format(stat.S_IMODE(os.stat(sys.argv[1]).st_mode), "o"))\' "$PLAN_PATH")"; printf \'plan-mode=%s\\n\' "$PLAN_MODE" >> "$STUB_LOG"; if [[ -n "${RACE_PLAN_LOG:-}" ]]; then printf \'%s\\n\' "$PLAN_PATH" > "$RACE_PLAN_LOG"; fi; fi; done; fi\n'
        'if [[ "${1:-}" == plan && -n "${OVERRIDE_PATH:-}" ]]; then cat "$OVERRIDE_PATH" >> "$STUB_LOG"; fi\n'
        'if [[ "${1:-}" == show ]]; then if [[ -n "${RACE_PLAN_LOG:-}" ]]; then printf \'%s\\n\' substituted-plan > "$(cat "$RACE_PLAN_LOG")"; fi; printf \'show-plan-content=%s\\n\' "$(cat "$3")" >> "$STUB_LOG"; printf \'{"resource_changes":[{"address":"%s","change":{"actions":["delete"]}}%s]}\\n\' "$PLAN_RESOURCE" "${EXTRA_CHANGE:-}"; exit 0; fi\n'
        'if [[ "${1:-}" == apply ]]; then printf \'apply-plan-content=%s\\n\' "$(cat "$2")" >> "$STUB_LOG"; fi\n'
        'if [[ "${1:-}" == apply && "${FAIL_APPLY:-false}" == true ]]; then exit 1; fi\n'
    )
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    python = tmp_path / "python3"
    python.write_text(
        "#!/usr/bin/env bash\n"
        f'if [[ "${{1##*/}}" == staging_lifecycle.py || "${{1##*/}}" == tofu_backend.py || "${{1##*/}}" == tofu_tfvars.py || "${{1##*/}}" == private-operator-lock.py ]]; then exec {shlex.quote(sys.executable)} "$@"; fi\n'
        '[[ -n "${PYTHON_STUB_LOG:-}" ]] && printf \'%s\\n\' "$*" >> "$PYTHON_STUB_LOG"\n'
        'if [[ "${FAIL_CONTROL_PLANE:-false}" == true ]]; then\n'
        '  count=0; [[ ! -f "$CONTROL_PLANE_COUNT" ]] || read -r count < "$CONTROL_PLANE_COUNT"\n'
        '  count=$((count + 1)); printf \'%s\\n\' "$count" > "$CONTROL_PLANE_COUNT"\n'
        '  [[ "$count" -lt "${FAIL_CONTROL_PLANE_CALL:-1}" ]] || exit 9\n'
        "fi\n"
        "exit 0\n"
    )
    python.chmod(python.stat().st_mode | stat.S_IXUSR)
    return stub


def _guard_stub(root: Path, *, fail_command: str = "") -> Path:
    guard = root / "scripts/staging-cleanup-guard.py"
    guard.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        '{ printf \'%q\' "$1"; for arg in "${@:2}"; do printf \' %q\' "$arg"; done; printf \'\\n\'; } >> "$GUARD_LOG"\n'
        'if [[ "$1" == "${GUARD_FAIL_COMMAND:-}" ]]; then exit 9; fi\n'
        'if [[ "$1" == reserve-evidence || "$1" == authorize-reserve-evidence ]]; then\n'
        "  while [[ $# -gt 0 ]]; do\n"
        '    if [[ "$1" == --evidence-output ]]; then shift; printf \'%s\\n\' reserved > "$1"; chmod 600 "$1"; break; fi\n'
        "    shift\n"
        "  done\n"
        "fi\n"
        'if [[ "$1" == mark-apply-started ]]; then\n'
        "  while [[ $# -gt 0 ]]; do\n"
        '    if [[ "$1" == --evidence-output ]]; then shift; printf \'%s\\n\' apply_started > "$1"; chmod 600 "$1"; break; fi\n'
        "    shift\n"
        "  done\n"
        "fi\n"
        'if [[ "$1" == rewind-plan-fd ]]; then\n'
        "  shift\n"
        '  [[ "$1" == --fd-number ]]\n'
        "  shift\n"
        "  /usr/bin/python3 -c 'import os,sys; os.lseek(int(sys.argv[1]),0,os.SEEK_SET)' \"$1\"\n"
        "fi\n"
        'if [[ "$1" == release-evidence ]]; then\n'
        "  while [[ $# -gt 0 ]]; do\n"
        '    if [[ "$1" == --evidence-output ]]; then shift; rm -f "$1"; break; fi\n'
        "    shift\n"
        "  done\n"
        "fi\n"
    )
    guard.chmod(0o755)
    return guard


def _vultr_guard_stub(root: Path) -> Path:
    guard = root / "scripts/vultr-staging-cleanup-guard.py"
    guard.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        '{ printf \'%q\' "$1"; for arg in "${@:2}"; do printf \' %q\' "$arg"; done; printf \'\\n\'; } >> "$GUARD_LOG"\n'
        'if [[ "$1" == "${GUARD_FAIL_COMMAND:-}" ]]; then exit 9; fi\n'
        'if [[ "$1" == authorize-reserve-evidence ]]; then\n'
        '  while [[ $# -gt 0 ]]; do if [[ "$1" == --evidence-output ]]; then shift; printf reserved > "$1"; chmod 600 "$1"; break; fi; shift; done\n'
        "fi\n"
        'if [[ "$1" == validate-plan || "$1" == mark-apply-started ]]; then\n'
        '  fd=""; prev=""; for arg in "$@"; do [[ "$prev" == --fd-number ]] && fd="$arg"; prev="$arg"; done\n'
        '  printf "%s:%s\\n" "$1" "$(cat "/dev/fd/$fd")" >> "$GUARD_FD_LOG"\n'
        '  /usr/bin/python3 -c "import os,sys; os.lseek(int(sys.argv[1]),0,os.SEEK_SET)" "$fd"\n'
        '  if [[ "$1" == mark-apply-started ]]; then while [[ $# -gt 0 ]]; do if [[ "$1" == --evidence-output ]]; then shift; printf apply_started > "$1"; chmod 600 "$1"; break; fi; shift; done; fi\n'
        "fi\n"
        'if [[ "$1" == rewind-plan-fd ]]; then shift; shift; /usr/bin/python3 -c "import os,sys; os.lseek(int(sys.argv[1]),0,os.SEEK_SET)" "$1"; fi\n'
        'if [[ "$1" == release-evidence ]]; then while [[ $# -gt 0 ]]; do if [[ "$1" == --evidence-output ]]; then shift; [[ ! -f "$1" || "$(cat "$1")" != apply_started ]] || exit 9; rm -f "$1"; break; fi; shift; done; fi\n'
    )
    guard.chmod(0o755)
    return guard


def _audit_stub(root: Path) -> Path:
    audit = root / "scripts/audit-log.sh"
    audit.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'printf \'%s\\n\' "$*" >> "$AUDIT_LOG_STUB"\n'
    )
    audit.chmod(0o755)
    return audit


def _make_staging_repo(tmp_path: Path) -> Path:
    root = tmp_path / "make-repo"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "Makefile", root / "Makefile")
    logger = (
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "with open(os.environ['MAKE_STAGING_LOG'], 'a') as stream:\n"
        "    stream.write(json.dumps({'program': os.path.basename(sys.argv[0]), "
        "'argv': sys.argv[1:], 'env': {key: os.environ.get(key) for key in "
        "['ENV', 'PROVIDER', 'STAGING_CLEANUP_MANIFEST', "
        "'STAGING_CLEANUP_HOSTNAME', "
        "'STAGING_POST_DESTROY_EVIDENCE', 'DEPLOY_SOURCE_REVISION', "
        "'DEPLOYABLE_SOURCE_DIGEST', 'UPCLOUD_USERNAME', 'UPCLOUD_PASSWORD', "
        "'UPCLOUD_API_USERNAME', 'UPCLOUD_API_PASSWORD', 'UPCLOUD_TOKEN', "
        "'VULTR_API_KEY', 'TF_VAR_vultr_api_key']}}) + '\\n')\n"
    )
    for name in (
        "staging-cleanup-guard.py",
        "vultr-staging-cleanup-guard.py",
        "destroy.sh",
    ):
        path = scripts / name
        path.write_text(logger)
        path.chmod(0o755)
    identity = scripts / "deploy-source-identity.sh"
    identity.write_text(
        "#!/usr/bin/env bash\nprintf '%s\\n' called >> \"$MAKE_GIT_SPY\"\n"
    )
    identity.chmod(0o755)
    return root


def _run_staging_make(
    root: Path,
    tmp_path: Path,
    goal: str,
    *assignments: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    for field in (
        "UPCLOUD_USERNAME",
        "UPCLOUD_PASSWORD",
        "UPCLOUD_API_USERNAME",
        "UPCLOUD_API_PASSWORD",
        "UPCLOUD_TOKEN",
    ):
        env.pop(field, None)
    supplied_env = extra_env or {}
    if extra_env is None:
        env.update(
            {
                "UPCLOUD_USERNAME": "staging-test-user",
                "UPCLOUD_PASSWORD": "staging-test-password",
            }
        )
    env.update(supplied_env)
    env.update(
        {
            "MAKE_STAGING_LOG": str(tmp_path / "make-staging.jsonl"),
            "MAKE_GIT_SPY": str(tmp_path / "make-git-spy.log"),
        }
    )
    return subprocess.run(
        ["make", goal, *assignments],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
    )


@pytest.mark.parametrize(
    "goal", ["staging-cleanup-manifest", "staging-cleanup-reissue", "staging-destroy"]
)
@pytest.mark.parametrize(
    "credential",
    [
        "UPCLOUD_USERNAME",
        "UPCLOUD_PASSWORD",
        "UPCLOUD_API_USERNAME",
        "UPCLOUD_API_PASSWORD",
        "UPCLOUD_TOKEN",
        "VULTR_API_KEY",
        "TF_VAR_vultr_api_key",
    ],
)
def test_staging_make_refuses_command_line_credentials_before_expansion(
    tmp_path: Path, goal: str, credential: str
) -> None:
    root = _make_staging_repo(tmp_path)
    marker = tmp_path / f"{goal}-{credential}.marker"

    result = _run_staging_make(
        root,
        tmp_path,
        goal,
        f"{credential}=$(shell touch {marker})",
    )

    assert result.returncode != 0
    assert "credentials must come from the environment" in result.stderr
    assert not marker.exists()
    assert not (tmp_path / "make-staging.jsonl").exists()
    assert not (tmp_path / "make-git-spy.log").exists()


@pytest.mark.parametrize(
    "goal", ["staging-cleanup-manifest", "staging-cleanup-reissue", "staging-destroy"]
)
@pytest.mark.parametrize("mode", ["primary", "alias", "token"])
def test_staging_make_canonicalizes_one_literal_ambient_credential_mode(
    tmp_path: Path, goal: str, mode: str
) -> None:
    root = _make_staging_repo(tmp_path)
    marker = tmp_path / f"{goal}-{mode}.marker"
    literal_secret = f"uct_$(shell touch {marker})_'spaced\nsecond-line_123456"
    credential_env = (
        {
            "UPCLOUD_USERNAME": "staging-test-user",
            "UPCLOUD_PASSWORD": literal_secret,
        }
        if mode == "primary"
        else (
            {
                "UPCLOUD_API_USERNAME": "staging-test-user",
                "UPCLOUD_API_PASSWORD": literal_secret,
            }
            if mode == "alias"
            else {"UPCLOUD_TOKEN": literal_secret}
        )
    )

    result = _run_staging_make(
        root,
        tmp_path,
        goal,
        "ENV=ci-staging-make",
        "PROVIDER=upcloud",
        "STAGING_CLEANUP_MANIFEST=/private/manifest.json",
        "STAGING_CLEANUP_HOSTNAME=vpn-ci-staging.test",
        "STAGING_POST_DESTROY_EVIDENCE=/private/evidence.json",
        extra_env=credential_env,
    )

    assert result.returncode == 0, result.stderr
    assert not marker.exists()
    record = json.loads((tmp_path / "make-staging.jsonl").read_text())
    assert record["env"]["UPCLOUD_USERNAME"] == (
        None if mode == "token" else "staging-test-user"
    )
    assert record["env"]["UPCLOUD_PASSWORD"] == (
        None if mode == "token" else literal_secret
    )
    assert record["env"]["UPCLOUD_API_USERNAME"] is None
    assert record["env"]["UPCLOUD_API_PASSWORD"] is None
    assert record["env"]["UPCLOUD_TOKEN"] == (
        literal_secret if mode == "token" else None
    )


def test_staging_make_exports_only_the_selected_provider_credential(
    tmp_path: Path,
) -> None:
    root = _make_staging_repo(tmp_path)
    common = [
        "ENV=ci-staging-make",
        "STAGING_CLEANUP_MANIFEST=/private/manifest.json",
        "STAGING_CLEANUP_HOSTNAME=vpn-ci-staging.test",
    ]
    result = _run_staging_make(
        root,
        tmp_path,
        "staging-cleanup-manifest",
        *common,
        "PROVIDER=upcloud",
        extra_env={
            "UPCLOUD_TOKEN": "upcloud-secret",
            "VULTR_API_KEY": "vultr-secret",
            "TF_VAR_vultr_api_key": "alternate-vultr-secret",
        },
    )
    assert result.returncode == 0, result.stderr
    first = json.loads((tmp_path / "make-staging.jsonl").read_text().splitlines()[0])
    assert first["env"]["UPCLOUD_TOKEN"] == "upcloud-secret"
    assert first["env"]["VULTR_API_KEY"] is None
    assert first["env"]["TF_VAR_vultr_api_key"] is None

    result = _run_staging_make(
        root,
        tmp_path,
        "staging-cleanup-manifest",
        *common,
        "PROVIDER=vultr",
        extra_env={
            "UPCLOUD_TOKEN": "upcloud-secret",
            "VULTR_API_KEY": "vultr-secret",
            "TF_VAR_vultr_api_key": "alternate-vultr-secret",
        },
    )
    assert result.returncode == 0, result.stderr
    second = json.loads((tmp_path / "make-staging.jsonl").read_text().splitlines()[1])
    assert second["program"] == "vultr-staging-cleanup-guard.py"
    assert second["env"]["VULTR_API_KEY"] == "vultr-secret"
    assert second["env"]["TF_VAR_vultr_api_key"] is None
    assert all(
        second["env"][name] is None
        for name in (
            "UPCLOUD_USERNAME",
            "UPCLOUD_PASSWORD",
            "UPCLOUD_API_USERNAME",
            "UPCLOUD_API_PASSWORD",
            "UPCLOUD_TOKEN",
        )
    )


@pytest.mark.parametrize(
    "goal", ["staging-cleanup-manifest", "staging-cleanup-reissue", "staging-destroy"]
)
@pytest.mark.parametrize(
    "credential_env",
    [
        {},
        {"UPCLOUD_USERNAME": "user-only"},
        {"UPCLOUD_PASSWORD": "password-only"},
        {"UPCLOUD_API_USERNAME": "alias-user-only"},
        {"UPCLOUD_API_PASSWORD": "alias-password-only"},
        {"UPCLOUD_USERNAME": "primary", "UPCLOUD_API_PASSWORD": "cross"},
        {
            "UPCLOUD_USERNAME": "primary",
            "UPCLOUD_PASSWORD": "primary-password",
            "UPCLOUD_API_USERNAME": "alias",
            "UPCLOUD_API_PASSWORD": "alias-password",
        },
        {
            "UPCLOUD_USERNAME": "primary",
            "UPCLOUD_PASSWORD": "primary-password",
            "UPCLOUD_TOKEN": "uct_ambiguous_token_123456",
        },
        {
            "UPCLOUD_API_USERNAME": "alias",
            "UPCLOUD_API_PASSWORD": "alias-password",
            "UPCLOUD_TOKEN": "uct_ambiguous_token_123456",
        },
    ],
)
def test_staging_make_refuses_missing_partial_cross_or_ambiguous_credentials(
    tmp_path: Path, goal: str, credential_env: dict[str, str]
) -> None:
    root = _make_staging_repo(tmp_path)

    result = _run_staging_make(
        root,
        tmp_path,
        goal,
        extra_env=credential_env,
    )

    assert result.returncode != 0
    assert "requires exactly one UpCloud credential mode" in result.stderr
    assert not (tmp_path / "make-staging.jsonl").exists()
    assert not (tmp_path / "make-git-spy.log").exists()


def _run(
    root: Path,
    stub_dir: Path,
    env_name: str,
    *,
    provider: str = "upcloud",
    fail_apply: bool = False,
    plan_resource: str | None = None,
    destroy_args: list[str] | None = None,
    extra_env: dict[str, str] | None = None,
    non_interactive: bool = True,
    input_text: str | None = None,
    ambient_umask: str | None = None,
) -> subprocess.CompletedProcess[str]:
    resource = {
        "upcloud": "upcloud_server.vpn",
        "hetzner": "hcloud_server.vpn",
        "vultr": "vultr_instance.vpn",
        "scaleway": "scaleway_instance_server.vpn",
    }[provider]
    env = os.environ | {
        "PATH": f"{stub_dir}:{os.environ['PATH']}",
        "PROVIDER": provider,
        "ENV": env_name,
        "STUB_LOG": str(stub_dir / "terraform.log"),
        "AUDIT_LOG_STUB": str(stub_dir / "audit.log"),
        "OVERRIDE_PATH": str(
            root / f"terraform/providers/{provider}/_destroy_override.tf"
        ),
        "EXPECTED_RESOURCE": resource,
        "PLAN_RESOURCE": plan_resource or resource,
        "FAIL_APPLY": str(fail_apply).lower(),
        "UPCLOUD_USERNAME": "staging-test-user",
        "UPCLOUD_PASSWORD": "staging-test-password",
    }
    env.update(extra_env or {})
    command = ["bash", str(root / "scripts/destroy.sh")]
    if non_interactive:
        command.append("--non-interactive")
    command.extend(destroy_args or [])
    if ambient_umask is not None:
        command = ["bash", "-c", f'umask {ambient_umask}; exec "$@"', "bash", *command]
    guard_name = (
        "vultr-staging-cleanup-guard.py"
        if provider == "vultr"
        else "staging-cleanup-guard.py"
    )
    guard_is_stub = (
        (root / "scripts" / guard_name).read_text().startswith("#!/usr/bin/env bash")
    )
    if guard_is_stub and env_name.startswith("ci-staging-"):
        fixture = (
            {
                "provider": "vultr",
                "provider_account_binding": "fixture-account",
                "resources": {"server_id": SERVER_UUID},
            }
            if provider == "vultr"
            else {
                "provider": "upcloud",
                "provider_account_username": "fixture-account",
                "server_uuid": SERVER_UUID,
            }
        )
        with staging_lifecycle.locked(fixture) as journal:
            env["VPN_STAGING_LOCK_FD"] = str(journal.lock_fd)
            return subprocess.run(
                command,
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                input=input_text,
                pass_fds=(journal.lock_fd,),
            )
    return subprocess.run(
        command,
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
        input=input_text,
    )


@pytest.mark.parametrize(
    "goal", ["staging-cleanup-manifest", "staging-cleanup-reissue", "staging-destroy"]
)
@pytest.mark.parametrize("field", ["ENV", "PROVIDER"])
def test_staging_make_captures_labels_before_eager_path_expansion(
    tmp_path: Path, goal: str, field: str
) -> None:
    root = _make_staging_repo(tmp_path)
    marker = tmp_path / f"{goal}-{field}.marker"
    result = subprocess.run(
        ["make", "-n", goal, f"{field}=$(shell touch {marker})"],
        cwd=root,
        env=os.environ
        | {
            "UPCLOUD_USERNAME": "staging-test-user",
            "UPCLOUD_PASSWORD": "staging-test-password",
        },
        text=True,
        capture_output=True,
    )

    assert not marker.exists(), result.stderr
    assert str(marker) not in result.stdout


@pytest.mark.parametrize(
    ("goal", "field"),
    [
        ("staging-cleanup-manifest", "STAGING_CLEANUP_MANIFEST"),
        ("staging-cleanup-manifest", "STAGING_CLEANUP_HOSTNAME"),
        ("staging-destroy", "STAGING_CLEANUP_MANIFEST"),
        ("staging-destroy", "STAGING_POST_DESTROY_EVIDENCE"),
    ],
)
def test_staging_make_never_executes_operator_field_as_make_or_shell_syntax(
    tmp_path: Path, goal: str, field: str
) -> None:
    root = _make_staging_repo(tmp_path)
    marker = tmp_path / f"{field}.marker"
    malicious = f"$(shell touch {marker}) ' quoted $() value\nsecond-line"
    assignments = {
        "ENV": "ci-staging-make",
        "PROVIDER": "upcloud",
        "STAGING_CLEANUP_MANIFEST": "/private/manifest.json",
        "STAGING_CLEANUP_HOSTNAME": "vpn-ci-staging.test",
        "STAGING_POST_DESTROY_EVIDENCE": "/private/evidence.json",
    }
    assignments[field] = malicious

    result = _run_staging_make(
        root,
        tmp_path,
        goal,
        *(f"{name}={value}" for name, value in assignments.items()),
    )

    assert result.returncode == 0, result.stderr
    assert not marker.exists()
    record = json.loads((tmp_path / "make-staging.jsonl").read_text())
    assert record["env"][field] == malicious


def test_staging_manifest_make_passes_only_literal_operator_fields(
    tmp_path: Path,
) -> None:
    root = _make_staging_repo(tmp_path)
    marker = tmp_path / "manifest-field.marker"
    literal = f"$(shell touch {marker}) ' spaced value"
    assignments = [
        "ENV=ci-staging-make",
        "PROVIDER=upcloud",
        f"STAGING_CLEANUP_MANIFEST={literal}",
        "STAGING_CLEANUP_HOSTNAME=vpn-ci-staging.test",
    ]

    result = _run_staging_make(root, tmp_path, "staging-cleanup-manifest", *assignments)

    assert result.returncode == 0, result.stderr
    assert not marker.exists()
    record = json.loads((tmp_path / "make-staging.jsonl").read_text())
    assert record["program"] == "staging-cleanup-guard.py"
    assert record["argv"] == [
        "create-manifest",
        "--output",
        literal,
        "--provider",
        "upcloud",
        "--environment",
        "ci-staging-make",
        "--workspace",
        "ci-staging-make",
        "--hostname",
        "vpn-ci-staging.test",
    ]
    assert record["env"]["STAGING_CLEANUP_MANIFEST"] == literal
    assert record["env"]["DEPLOY_SOURCE_REVISION"] == ""
    assert record["env"]["DEPLOYABLE_SOURCE_DIGEST"] == ""
    assert not (tmp_path / "make-git-spy.log").exists()


def test_staging_destroy_make_ignores_free_form_destroy_args(tmp_path: Path) -> None:
    root = _make_staging_repo(tmp_path)
    marker = tmp_path / "destroy-field.marker"
    manifest = f"$(shell touch {marker}) manifest path"
    result = _run_staging_make(
        root,
        tmp_path,
        "staging-destroy",
        "ENV=ci-staging-make",
        "PROVIDER=upcloud",
        f"STAGING_CLEANUP_MANIFEST={manifest}",
        "STAGING_POST_DESTROY_EVIDENCE=/private/evidence path",
        "DESTROY_ARGS=$(shell touch should-not-run) --foreign",
    )

    assert result.returncode == 0, result.stderr
    assert not marker.exists()
    record = json.loads((tmp_path / "make-staging.jsonl").read_text())
    assert record["argv"] == [
        "--non-interactive",
        "--staging-manifest",
        manifest,
        "--post-destroy-evidence",
        "/private/evidence path",
    ]
    assert "--foreign" not in record["argv"]
    assert not (tmp_path / "make-git-spy.log").exists()


@pytest.mark.parametrize(
    "goals",
    [
        ["staging-destroy", "help"],
        ["staging-cleanup-manifest", "staging-cleanup-reissue", "staging-destroy"],
        ["staging-destroy", "staging-destroy"],
    ],
)
def test_staging_make_refuses_mixed_or_repeated_goals_before_any_child(
    tmp_path: Path, goals: list[str]
) -> None:
    root = _make_staging_repo(tmp_path)
    result = subprocess.run(
        ["make", *goals],
        cwd=root,
        env=os.environ
        | {
            "MAKE_STAGING_LOG": str(tmp_path / "make-staging.jsonl"),
            "MAKE_GIT_SPY": str(tmp_path / "make-git-spy.log"),
            "UPCLOUD_USERNAME": "staging-test-user",
            "UPCLOUD_PASSWORD": "staging-test-password",
        },
        text=True,
        capture_output=True,
    )

    assert result.returncode != 0
    assert "requires exactly one Make goal" in result.stderr
    assert not (tmp_path / "make-staging.jsonl").exists()
    assert not (tmp_path / "make-git-spy.log").exists()


def _real_staging_manifest(root: Path, private: Path, environment: str) -> Path:
    private.mkdir(parents=True, mode=0o700)
    private.chmod(0o700)
    state = {
        "version": 4,
        "terraform_version": "1.14.5",
        "serial": 1,
        "lineage": "12345678-1234-4234-8234-123456789abc",
        "resources": [
            {
                "mode": "managed",
                "type": "terraform_data",
                "name": "ssh_port",
                "instances": [{"attributes": {"id": "local-only"}}],
            },
            {
                "mode": "managed",
                "type": "upcloud_server",
                "name": "vpn",
                "instances": [
                    {
                        "attributes": {
                            "id": SERVER_UUID,
                            "hostname": "vpn-ci-staging.test",
                            "template": [{"id": STORAGE_UUID}],
                            "network_interface": [
                                {"type": "public", "ip_address_family": "IPv4"},
                                {"type": "public", "ip_address_family": "IPv6"},
                                {"type": "utility", "ip_address_family": "IPv4"},
                            ],
                        }
                    }
                ],
            },
            {
                "mode": "managed",
                "type": "upcloud_firewall_rules",
                "name": "vpn",
                "instances": [
                    {"attributes": {"id": SERVER_UUID, "server_id": SERVER_UUID}}
                ],
            },
        ],
    }
    state_bytes = (
        json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    created = datetime.now(timezone.utc).replace(microsecond=0)
    manifest = private / "manifest.json"
    payload = {
        "schema_version": 4,
        "provider": "upcloud",
        "environment": environment,
        "workspace": environment,
        "state": {"sha256": hashlib.sha256(state_bytes).hexdigest()},
        "hostname": "vpn-ci-staging.test",
        "provider_account_username": "staging-owner",
        "server_uuid": SERVER_UUID,
        "root_storage_uuid": STORAGE_UUID,
        "created_at": created.isoformat().replace("+00:00", "Z"),
        "target_at": (created + timedelta(hours=36)).isoformat().replace("+00:00", "Z"),
        "escalation_at": (created + timedelta(hours=44))
        .isoformat()
        .replace("+00:00", "Z"),
        "expiry_at": (created + timedelta(hours=47)).isoformat().replace("+00:00", "Z"),
    }
    staging_lifecycle.publish(payload, manifest)
    return manifest


def test_ci_destroy_skips_prompts_and_cleans_inventory_after_apply(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-123-cleanup"
    external = tmp_path / "private ops"
    (external / "upcloud").mkdir(parents=True)
    tfvars = external / "upcloud" / f"{env_name}.tfvars"
    tfvars.write_text(
        'server_name = "vpn-ci.test"\n'
    )
    inventory = root / "ansible/inventory/generated.ini"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("[vpn]\n")
    stub = _terraform_stub(tmp_path)

    result = _run(root, stub.parent, env_name, extra_env={"TFVARS_ROOT": str(external)})

    assert result.returncode == 0, result.stderr
    assert "CI destroy authorization accepted" in result.stdout
    assert not inventory.exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()
    assert f"plan -destroy -var-file={tfvars}" in (stub.parent / "terraform.log").read_text()
    assert "apply" in (stub.parent / "terraform.log").read_text()


def test_noninteractive_destroy_rejects_non_ci_environment(tmp_path: Path) -> None:
    root = _test_repo(tmp_path)
    (root / "terraform/providers/upcloud/environments/prod.tfvars").write_text(
        'server_name = "vpn-prod.test"\n'
    )
    stub = _terraform_stub(tmp_path)

    result = _run(root, stub.parent, "prod")

    assert result.returncode == 2
    assert "restricted to validated ci-* environments" in result.stderr
    assert not (stub.parent / "terraform.log").exists()


def test_destroy_refuses_to_run_over_a_stale_override(tmp_path: Path) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-123-stale"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci.test"\n'
    )
    stale = root / "terraform/providers/upcloud/_destroy_override.tf"
    stale.write_text("# leftover from a crashed destroy\n")
    stub = _terraform_stub(tmp_path)

    result = _run(root, stub.parent, env_name)

    assert result.returncode == 1
    assert "already exists" in result.stderr
    assert "prevent_destroy" in result.stderr
    assert stale.exists()
    assert not (stub.parent / "terraform.log").exists()


@pytest.mark.parametrize("live_override", [True, False], ids=["override-written", "before-override"])
def test_destroy_refuses_while_another_destroy_holds_the_provider_root(
    tmp_path: Path, live_override: bool
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-123-second"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci.test"\n'
    )
    provider_root = root / "terraform/providers/upcloud"
    override = provider_root / "_destroy_override.tf"
    if live_override:
        override.write_text("# owned by the running destroy\n")
    stub = _terraform_stub(tmp_path)
    descriptor = os.open(provider_root / "_destroy_override.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        refused = _run(root, stub.parent, env_name)
    finally:
        os.close(descriptor)

    assert refused.returncode == 1
    assert "another destroy of a upcloud environment is in progress" in refused.stderr
    assert "rm " not in refused.stderr
    assert override.exists() is live_override
    if live_override:
        assert override.read_text() == "# owned by the running destroy\n"
    assert not (stub.parent / "terraform.log").exists()

    override.unlink(missing_ok=True)
    after = _run(root, stub.parent, env_name)

    assert after.returncode == 0, after.stderr
    assert "apply" in (stub.parent / "terraform.log").read_text()
    assert not override.exists()


@pytest.mark.parametrize("override", ["_destroy_override.tf", "_observability_cleanup_override.tf"])
@pytest.mark.parametrize("command", ["plan", "apply", "destroy"])
def test_terraform_wrapper_refuses_changes_while_a_destroy_override_exists(
    tmp_path: Path, command: str, override: str
) -> None:
    root = _test_repo(tmp_path)
    stub = _terraform_stub(tmp_path)
    (root / "terraform/providers/upcloud" / override).write_text("# another destroy\n")
    env = os.environ | {
        "PATH": f"{stub.parent}:{os.environ['PATH']}",
        "PROVIDER": "upcloud",
        "ENV": "prod",
        "STUB_LOG": str(tmp_path / "terraform.log"),
    }
    wrapper = ["bash", str(root / "scripts/terraform-env.sh")]

    refused = subprocess.run([*wrapper, command], env=env, text=True, capture_output=True)
    read_only = subprocess.run([*wrapper, "output", "-raw", "server_ipv4"], env=env, text=True, capture_output=True)

    assert refused.returncode == 1
    assert override + " disables prevent_destroy" in refused.stderr
    assert read_only.returncode == 0, read_only.stderr
    owner = subprocess.run([*wrapper, command], env=env | {"VPN_DESTROY_OVERRIDE_OWNER": "1"},
                           text=True, capture_output=True)
    assert owner.returncode == 0, owner.stderr


@pytest.mark.parametrize("goal", ["check", "apply"])
def test_saved_plan_policy_refuses_while_a_destroy_override_exists(tmp_path: Path, goal: str) -> None:
    root = _test_repo(tmp_path)
    shutil.copy2(REPO_ROOT / "scripts/policy-plan.sh", root / "scripts/policy-plan.sh")
    stub = _terraform_stub(tmp_path)
    provider_root = root / "terraform/providers/upcloud"
    (provider_root / "prod.tfplan").write_text("saved plan\n")
    (provider_root / "_destroy_override.tf").write_text("# another destroy\n")
    env = os.environ | {
        "PATH": f"{stub.parent}:{os.environ['PATH']}",
        "PROVIDER": "upcloud",
        "ENV": "prod",
        "STUB_LOG": str(tmp_path / "terraform.log"),
    }

    result = subprocess.run(
        ["bash", str(root / "scripts/policy-plan.sh"), goal], env=env, text=True, capture_output=True
    )

    assert result.returncode == 1
    assert "_destroy_override.tf disables prevent_destroy" in result.stderr
    assert not (tmp_path / "terraform.log").exists()
    assert (provider_root / "prod.tfplan").exists()


@pytest.mark.parametrize(
    "other_host,kept",
    [
        ("", False),
        ("vpn-b ansible_host=192.0.2.2 provider=upcloud env=prod-b ansible_port=22\n", True),
        ("vpn-b ansible_host=192.0.2.2 provider=upcloud env=ci-123-shared-2 ansible_port=22\n", True),
        ("vpn-b ansible_host=192.0.2.2 provider=hetzner env=ci-123-shared\n", True),
    ],
    ids=["only-this-node", "another-node", "environment-with-this-prefix", "same-environment-other-provider"],
)
def test_destroy_keeps_an_inventory_that_lists_another_node(tmp_path: Path, other_host: str, kept: bool) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-123-shared"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci.test"\n'
    )
    inventory = root / "ansible/inventory/generated.ini"
    inventory.parent.mkdir(parents=True)
    content = (
        "[vpn]\n"
        f"vpn-ci.test ansible_host=192.0.2.1 provider=upcloud env={env_name} ansible_port=22\n"
        + other_host
        + "\n[vpn:vars]\nansible_python_interpreter=/usr/bin/python3\n"
    )
    inventory.write_text(content)
    stub = _terraform_stub(tmp_path)

    result = _run(root, stub.parent, env_name)

    assert result.returncode == 0, result.stderr
    assert inventory.exists() is kept
    if kept:
        assert inventory.read_text() == content
        assert "1 other host(s)" in result.stdout


def test_completed_destroy_appends_an_audit_record(tmp_path: Path) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-123-audit"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci.test"\n'
    )
    stub = _terraform_stub(tmp_path)

    failed = _run(root, stub.parent, env_name, fail_apply=True)
    assert failed.returncode != 0
    assert not (stub.parent / "audit.log").exists()

    result = _run(root, stub.parent, env_name)

    assert result.returncode == 0, result.stderr
    assert (stub.parent / "audit.log").read_text().splitlines() == [
        f"append-best-effort --action destroy --env {env_name} --provider upcloud"
        " --note hostname=vpn-ci.test resource=upcloud_server.vpn"
    ]


def test_failed_ci_destroy_keeps_inventory_for_diagnosis(tmp_path: Path) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-123-failure"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci.test"\n'
    )
    inventory = root / "ansible/inventory/generated.ini"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("[vpn]\n")
    stub = _terraform_stub(tmp_path)

    result = _run(root, stub.parent, env_name, fail_apply=True)

    assert result.returncode != 0
    assert inventory.exists()


def test_destroy_uses_the_provider_specific_server_resource(tmp_path: Path) -> None:
    for provider, resource in {
        "upcloud": "upcloud_server.vpn",
        "hetzner": "hcloud_server.vpn",
        "vultr": "vultr_instance.vpn",
        "scaleway": "scaleway_instance_server.vpn",
    }.items():
        root = _test_repo(tmp_path / provider)
        env_name = f"ci-123-{provider}"
        (
            root / f"terraform/providers/{provider}/environments/{env_name}.tfvars"
        ).write_text('server_name = "vpn-ci.test"\n')
        stub = _terraform_stub(tmp_path / provider)

        result = _run(root, stub.parent, env_name, provider=provider)

        assert result.returncode == 0, result.stderr
        assert (
            f'resource "{resource.split(".")[0]}" "vpn"'
            in (stub.parent / "terraform.log").read_text()
        )


def test_destroy_rejects_unknown_provider_before_writing_override(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    stub = _terraform_stub(tmp_path)
    env = os.environ | {
        "PATH": f"{stub.parent}:{os.environ['PATH']}",
        "PROVIDER": "unknown",
        "ENV": "ci-123-unknown",
    }

    result = subprocess.run(
        ["bash", str(root / "scripts/destroy.sh"), "--non-interactive"],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
    )

    assert result.returncode == 2
    assert "unsupported PROVIDER for destroy" in result.stderr


def test_destroy_refuses_apply_when_plan_lacks_expected_server_address(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-123-plan-mismatch"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci.test"\n'
    )
    stub = _terraform_stub(tmp_path)

    result = _run(
        root, stub.parent, env_name, plan_resource="upcloud_firewall_rules.vpn"
    )

    assert result.returncode != 0
    assert "does not delete expected resource upcloud_server.vpn" in result.stderr
    assert not any(
        line.split()[-2:] == ["apply", f"{env_name}.destroy.tfplan"]
        for line in (stub.parent / "terraform.log").read_text().splitlines()
        if line.startswith("-chdir=")
    )


def test_staging_destroy_requires_uuid_guard_before_override_or_terraform(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-missing-guard"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    stub = _terraform_stub(tmp_path)

    result = _run(root, stub.parent, env_name)

    assert result.returncode == 2
    assert "requires --staging-manifest and --post-destroy-evidence" in result.stderr
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()
    assert not (stub.parent / "terraform.log").exists()


def test_staging_destroy_refuses_foreign_account_before_override_or_terraform(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-foreign-account"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_bytes(b"{}\n")
    manifest.chmod(0o600)
    evidence = private / "evidence.json"
    guard_log = private / "guard.log"
    _guard_stub(root)
    stub = _terraform_stub(tmp_path)

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "GUARD_LOG": str(guard_log),
            "GUARD_FAIL_COMMAND": "authorize-reserve-evidence",
        },
    )

    assert result.returncode == 9
    assert guard_log.read_text().splitlines() == [
        f"recover-evidence --manifest {manifest} "
        f"--evidence-output {evidence} --expected-provider upcloud "
        f"--expected-environment {env_name}",
        f"authorize-reserve-evidence --manifest {manifest} "
        f"--evidence-output {evidence} --expected-provider upcloud "
        f"--expected-environment {env_name}",
    ]
    assert not evidence.exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()
    assert not (stub.parent / "terraform.log").exists()


def test_interactive_staging_abort_before_authorization_creates_nothing(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-interactive-abort"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    _guard_stub(root)
    stub = _terraform_stub(tmp_path)

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={"GUARD_LOG": str(private / "guard.log")},
        non_interactive=False,
        input_text="wrong-hostname\n",
    )

    assert result.returncode == 1
    assert not evidence.exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()
    assert not (stub.parent / "terraform.log").exists()


def test_interactive_staging_abort_after_plan_releases_reservation(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-final-abort"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    _guard_stub(root)
    _audit_stub(root)
    stub = _terraform_stub(tmp_path)
    audit_log = private / "audit.log"

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "GUARD_LOG": str(private / "guard.log"),
            "AUDIT_LOG_STUB": str(audit_log),
        },
        non_interactive=False,
        input_text="vpn-ci-staging.test\nDESTROY\nno\n",
    )

    assert result.returncode == 1
    assert not evidence.exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()
    calls = (stub.parent / "terraform.log").read_text().splitlines()
    assert any(" plan " in f" {line} " for line in calls)
    assert not any(" apply " in f" {line} " for line in calls)
    assert not audit_log.exists()


def test_staging_destroy_refuses_cross_environment_manifest_before_override_or_terraform(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    manifest_env = "ci-staging-one"
    destroy_env = "ci-staging-two"
    (
        root / f"terraform/providers/upcloud/environments/{destroy_env}.tfvars"
    ).write_text('server_name = "vpn-ci-staging.test"\n')
    private = tmp_path / "private-real"
    manifest = _real_staging_manifest(root, private, manifest_env)
    evidence = private / "post-destroy.json"
    stub = _terraform_stub(tmp_path)
    (tmp_path / "python3").unlink()

    result = _run(
        root,
        stub.parent,
        destroy_env,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
    )

    assert result.returncode == 1
    assert "environment does not match destroy target" in result.stderr
    assert not evidence.exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()
    assert not (stub.parent / "terraform.log").exists()


@pytest.mark.parametrize("kind", ["existing", "symlink", "unsafe-parent"])
def test_staging_destroy_refuses_unsafe_evidence_before_override_or_terraform(
    tmp_path: Path,
    kind: str,
) -> None:
    case = tmp_path / kind
    root = _test_repo(case)
    env_name = f"ci-staging-{kind}"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = case / "private-real"
    manifest = _real_staging_manifest(root, private, env_name)
    if kind == "unsafe-parent":
        evidence_parent = case / "unsafe-evidence"
        evidence_parent.mkdir(mode=0o755)
        evidence_parent.chmod(0o755)
        evidence = evidence_parent / "post-destroy.json"
    else:
        evidence = private / "post-destroy.json"
        if kind == "existing":
            evidence.write_text("existing\n")
            evidence.chmod(0o600)
        else:
            target = private / "target.json"
            target.write_text("target\n")
            target.chmod(0o600)
            evidence.symlink_to(target.name)
    stub = _terraform_stub(case)
    (case / "python3").unlink()

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
    )

    assert result.returncode == 1, (kind, result.stderr)
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()
    assert not (stub.parent / "terraform.log").exists()


def test_staging_destroy_validates_manifest_and_plan_before_apply_then_verifies_absence(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-guarded"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    inventory = root / "ansible/inventory/generated.ini"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("[vpn]\nvpn-p0 ansible_host=192.0.2.10\n")
    inventory_before = inventory.read_bytes()
    guard_log = private / "guard.log"
    audit_log = private / "audit.log"
    race_plan_log = private / "race-plan.log"
    _guard_stub(root)
    _audit_stub(root)
    stub = _terraform_stub(tmp_path)

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "GUARD_LOG": str(guard_log),
            "AUDIT_LOG_STUB": str(audit_log),
            "RACE_PLAN_LOG": str(race_plan_log),
        },
        ambient_umask="022",
    )

    assert result.returncode == 0, result.stderr
    guard_calls = guard_log.read_text().splitlines()
    target = f"--expected-provider upcloud --expected-environment {env_name}"
    assert guard_calls[0] == (
        f"recover-evidence --manifest {manifest} --evidence-output {evidence} {target}"
    )
    guard_calls = guard_calls[1:]
    assert guard_calls[0] == (
        f"authorize-reserve-evidence --manifest {manifest} "
        f"--evidence-output {evidence} {target}"
    )
    assert guard_calls[1].startswith(
        f"validate-plan --manifest {manifest} --plan-view "
    )
    assert f"--evidence-output {evidence}" in guard_calls[1]
    assert guard_calls[1].endswith(target)
    assert guard_calls[2].startswith("rewind-plan-fd --fd-number ")
    assert guard_calls[3] == (
        f"mark-apply-started --manifest {manifest} "
        f"--evidence-output {evidence} {target}"
    )
    assert guard_calls[4] == (
        f"verify-upcloud-absence --manifest {manifest} --evidence-output {evidence} {target}"
    )
    terraform_calls = (stub.parent / "terraform.log").read_text().splitlines()
    apply_index = next(
        i for i, line in enumerate(terraform_calls) if " apply " in f" {line} "
    )
    show_call = next(line for line in terraform_calls if " show " in f" {line} ")
    apply_call = next(line for line in terraform_calls if " apply " in f" {line} ")
    show_input = show_call.split()[-1]
    apply_input = apply_call.split()[-1]
    assert show_input == apply_input
    assert show_input.startswith("/dev/fd/")
    assert "plan-mode=600" in terraform_calls
    assert "show-plan-content=guarded-plan" in terraform_calls
    assert "apply-plan-content=guarded-plan" in terraform_calls
    assert not Path(race_plan_log.read_text().strip()).exists()
    assert evidence.exists()
    assert inventory.read_bytes() == inventory_before
    audit_call = audit_log.read_text().strip()
    assert audit_call == (
        f"append-best-effort --action staging-destroy --env {env_name} "
        "--provider upcloud --note exact-owned-resources-absent"
    )
    assert SERVER_UUID not in audit_call
    assert STORAGE_UUID not in audit_call
    assert apply_index > 0


def test_vultr_staging_destroy_keeps_one_fd_and_preserves_inventory(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-vultr"
    (root / f"terraform/providers/vultr/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    inventory = root / "ansible/inventory/generated.ini"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("[vpn]\nvpn-staging\n")
    before = inventory.read_bytes()
    _vultr_guard_stub(root)
    _audit_stub(root)
    stub = _terraform_stub(tmp_path)
    guard_log = private / "guard.log"
    fd_log = private / "guard-fd.log"
    audit_log = private / "audit.log"

    result = _run(
        root,
        stub.parent,
        env_name,
        provider="vultr",
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "VULTR_API_KEY": "never-log-this-token",
            "GUARD_LOG": str(guard_log),
            "GUARD_FD_LOG": str(fd_log),
            "AUDIT_LOG_STUB": str(audit_log),
        },
    )
    assert result.returncode == 0, result.stderr
    calls = guard_log.read_text().splitlines()
    assert [line.split()[0] for line in calls] == [
        "recover-evidence",
        "authorize-reserve-evidence",
        "validate-plan",
        "rewind-plan-fd",
        "mark-apply-started",
        "verify-vultr-absence",
    ]
    assert fd_log.read_text().splitlines() == [
        "validate-plan:guarded-plan",
        "mark-apply-started:guarded-plan",
    ]
    parsed_calls = [shlex.split(call) for call in calls]

    def fd_number(call: list[str]) -> str:
        return call[call.index("--fd-number") + 1]

    plan_fd = fd_number(parsed_calls[2])
    assert plan_fd.isdecimal()
    assert fd_number(parsed_calls[3]) == plan_fd
    assert fd_number(parsed_calls[4]) == plan_fd
    terraform_call_lines = (stub.parent / "terraform.log").read_text().splitlines()
    apply_call = next(
        shlex.split(line)
        for line in terraform_call_lines
        if "apply" in shlex.split(line)
    )
    assert apply_call[apply_call.index("apply") :] == ["apply", f"/dev/fd/{plan_fd}"]
    assert "apply-plan-content=guarded-plan" in "\n".join(terraform_call_lines)
    assert inventory.read_bytes() == before
    assert audit_log.read_text().strip() == (
        f"append-best-effort --action staging-destroy --env {env_name} "
        "--provider vultr --note exact-owned-resources-absent"
    )
    assert "never-log-this-token" not in (
        result.stdout + result.stderr + guard_log.read_text() + audit_log.read_text()
    )


@pytest.mark.parametrize("failed_command", ["validate-plan", "mark-apply-started"])
def test_vultr_staging_preapply_failure_releases_evidence(
    tmp_path: Path, failed_command: str
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-vultr-failure"
    (root / f"terraform/providers/vultr/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    inventory = root / "ansible/inventory/generated.ini"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("[vpn]\nvpn-staging\n")
    before = inventory.read_bytes()
    _vultr_guard_stub(root)
    stub = _terraform_stub(tmp_path)
    result = _run(
        root,
        stub.parent,
        env_name,
        provider="vultr",
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "VULTR_API_KEY": "never-log-this-token",
            "GUARD_LOG": str(private / "guard.log"),
            "GUARD_FD_LOG": str(private / "guard-fd.log"),
            "GUARD_FAIL_COMMAND": failed_command,
        },
    )
    assert result.returncode == 9
    assert not evidence.exists()
    guard_calls = (private / "guard.log").read_text().splitlines()
    expected = [
        "recover-evidence",
        "authorize-reserve-evidence",
        "validate-plan",
    ]
    if failed_command == "mark-apply-started":
        expected.extend(["rewind-plan-fd", "mark-apply-started"])
    expected.append("release-evidence")
    assert [line.split()[0] for line in guard_calls] == expected
    assert " apply " not in f" {(stub.parent / 'terraform.log').read_text()} "
    assert inventory.read_bytes() == before
    assert "never-log-this-token" not in result.stdout + result.stderr + "\n".join(
        guard_calls
    )


def test_vultr_control_plane_failure_precedes_apply_started_receipt(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-vultr-preflight"
    (root / f"terraform/providers/vultr/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_bytes(b"{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    _vultr_guard_stub(root)
    stub = _terraform_stub(tmp_path)
    guard_log = private / "guard.log"

    result = _run(
        root,
        stub.parent,
        env_name,
        provider="vultr",
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "VULTR_API_KEY": "never-log-this-token",
            "GUARD_LOG": str(guard_log),
            "GUARD_FD_LOG": str(private / "guard-fd.log"),
            "FAIL_CONTROL_PLANE": "true",
            "FAIL_CONTROL_PLANE_CALL": "2",
            "CONTROL_PLANE_COUNT": str(private / "control-plane-count"),
        },
    )

    assert result.returncode == 9
    calls = [line.split()[0] for line in guard_log.read_text().splitlines()]
    assert calls == [
        "recover-evidence",
        "authorize-reserve-evidence",
        "validate-plan",
        "rewind-plan-fd",
        "release-evidence",
    ]
    assert " apply " not in f" {(stub.parent / 'terraform.log').read_text()} "
    assert not evidence.exists()


def test_vultr_apply_failure_retains_apply_started_receipt(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-vultr-apply-failure"
    (root / f"terraform/providers/vultr/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_bytes(b"{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    _vultr_guard_stub(root)
    stub = _terraform_stub(tmp_path)
    guard_log = private / "guard.log"

    result = _run(
        root,
        stub.parent,
        env_name,
        provider="vultr",
        fail_apply=True,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "VULTR_API_KEY": "never-log-this-token",
            "GUARD_LOG": str(guard_log),
            "GUARD_FD_LOG": str(private / "guard-fd.log"),
        },
    )

    assert result.returncode == 1
    calls = [line.split()[0] for line in guard_log.read_text().splitlines()]
    assert calls == [
        "recover-evidence",
        "authorize-reserve-evidence",
        "validate-plan",
        "rewind-plan-fd",
        "mark-apply-started",
        "release-evidence",
    ]
    assert evidence.read_text() == "apply_started"
    assert "requires manual inspection" in result.stderr


def test_staging_destroy_physicalizes_symlinked_tmpdir_before_plan_validation(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-symlinked-tmpdir"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    guard_log = private / "guard.log"
    audit_log = private / "audit.log"
    physical_tmp = tmp_path / "physical tmp"
    physical_tmp.mkdir(mode=0o700)
    symlinked_tmp = tmp_path / "symlinked tmp"
    symlinked_tmp.symlink_to(physical_tmp, target_is_directory=True)
    _guard_stub(root)
    _audit_stub(root)
    stub = _terraform_stub(tmp_path)

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "GUARD_LOG": str(guard_log),
            "AUDIT_LOG_STUB": str(audit_log),
            "TMPDIR": str(symlinked_tmp),
        },
    )

    assert result.returncode == 0, result.stderr
    validate_call = next(
        shlex.split(line)
        for line in guard_log.read_text().splitlines()
        if line.startswith("validate-plan ")
    )
    plan_view = Path(validate_call[validate_call.index("--plan-view") + 1])
    assert plan_view.is_absolute()
    assert plan_view.parent.parent == physical_tmp
    assert symlinked_tmp not in plan_view.parents


def test_staging_destroy_neutralizes_cdpath_for_relative_tmpdir(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-relative-tmpdir"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    guard_log = private / "guard.log"
    audit_log = private / "audit.log"
    relative_tmp = root / "relative-tmp"
    relative_tmp.mkdir(mode=0o700)
    _guard_stub(root)
    _audit_stub(root)
    stub = _terraform_stub(tmp_path)

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "CDPATH": ".",
            "GUARD_LOG": str(guard_log),
            "AUDIT_LOG_STUB": str(audit_log),
            "TMPDIR": "relative-tmp",
        },
    )

    assert result.returncode == 0, result.stderr
    validate_call = next(
        shlex.split(line)
        for line in guard_log.read_text().splitlines()
        if line.startswith("validate-plan ")
    )
    plan_view = Path(validate_call[validate_call.index("--plan-view") + 1])
    assert plan_view.is_absolute()
    assert plan_view.parent.parent == relative_tmp


def test_staging_destroy_refuses_apply_when_exact_plan_guard_fails(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-plan-refusal"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    _guard_stub(root)
    _audit_stub(root)
    stub = _terraform_stub(tmp_path)
    audit_log = private / "audit.log"

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "GUARD_LOG": str(private / "guard.log"),
            "GUARD_FAIL_COMMAND": "validate-plan",
            "AUDIT_LOG_STUB": str(audit_log),
        },
    )

    assert result.returncode == 9
    assert not evidence.exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()
    assert not any(
        " apply " in f" {line} "
        for line in (stub.parent / "terraform.log").read_text().splitlines()
    )
    assert not audit_log.exists()


def test_staging_destroy_does_not_audit_failed_apply(tmp_path: Path) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-apply-failure"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    audit_log = private / "audit.log"
    _guard_stub(root)
    _audit_stub(root)
    stub = _terraform_stub(tmp_path, fail_apply=True)

    result = _run(
        root,
        stub.parent,
        env_name,
        fail_apply=True,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "GUARD_LOG": str(private / "guard.log"),
            "AUDIT_LOG_STUB": str(audit_log),
        },
    )

    assert result.returncode != 0
    assert not audit_log.exists()


def test_staging_destroy_keeps_inventory_and_plan_when_provider_absence_is_unverified(
    tmp_path: Path,
) -> None:
    root = _test_repo(tmp_path)
    env_name = "ci-staging-absence-refusal"
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(
        'server_name = "vpn-ci-staging.test"\n'
    )
    inventory = root / "ansible/inventory/generated.ini"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("[vpn]\n")
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    manifest = private / "manifest.json"
    manifest.write_text("{}\n")
    manifest.chmod(0o600)
    evidence = private / "post-destroy.json"
    _guard_stub(root)
    _audit_stub(root)
    stub = _terraform_stub(tmp_path)
    audit_log = private / "audit.log"

    result = _run(
        root,
        stub.parent,
        env_name,
        destroy_args=[
            "--staging-manifest",
            str(manifest),
            "--post-destroy-evidence",
            str(evidence),
        ],
        extra_env={
            "GUARD_LOG": str(private / "guard.log"),
            "GUARD_FAIL_COMMAND": "verify-upcloud-absence",
            "AUDIT_LOG_STUB": str(audit_log),
        },
    )

    assert result.returncode == 9
    assert inventory.exists()
    assert not (
        root / f"terraform/providers/upcloud/{env_name}.destroy.tfplan"
    ).exists()
    assert evidence.read_text() == "apply_started\n"
    assert not audit_log.exists()


def test_ci_workflows_delegate_destroy_to_the_controller_without_suppressing_failure() -> None:
    for workflow in ("real-vps-deploy.yml", "transport-reachability-matrix.yml"):
        source = (REPO_ROOT / ".github/workflows" / workflow).read_text()
        assert "./.github/workflows/ci-disposable-deploy.yml" in source
        assert "continue-on-error" not in source
    shared = (REPO_ROOT / ".github/workflows/ci-disposable-deploy.yml").read_text()
    assert "scripts/ci-real-deploy.py" in shared


@pytest.mark.parametrize("provider", ["upcloud", "vultr"])
def test_staging_reissue_passes_previous_manifest_as_literal_argv(
    tmp_path: Path, provider: str
) -> None:
    root = _make_staging_repo(tmp_path)
    marker = tmp_path / "must-not-execute"
    previous = (
        f"/private/previous $$(touch {marker}) `touch {marker}` $(shell touch {marker})"
    )
    credentials = {"VULTR_API_KEY": "vultr-secret"} if provider == "vultr" else None
    result = _run_staging_make(
        root,
        tmp_path,
        "staging-cleanup-reissue",
        f"PROVIDER={provider}",
        "ENV=ci-staging-reissue",
        "STAGING_CLEANUP_MANIFEST=/private/new.json",
        f"STAGING_CLEANUP_PREVIOUS_MANIFEST={previous}",
        "STAGING_CLEANUP_HOSTNAME=vpn-ci-staging.test",
        extra_env=credentials,
    )
    assert result.returncode == 0, result.stderr
    record = json.loads((tmp_path / "make-staging.jsonl").read_text())
    assert record["argv"][:3] == ["reissue-manifest", "--previous-manifest", previous]
    assert not marker.exists()


def test_staging_make_refuses_alternate_home_command_field(tmp_path: Path) -> None:
    root = _make_staging_repo(tmp_path)
    result = _run_staging_make(
        root,
        tmp_path,
        "staging-cleanup-reissue",
        f"HOME={tmp_path / 'another-home'}",
        "PROVIDER=upcloud",
        "ENV=ci-staging-home",
    )
    assert result.returncode != 0
    assert "trusted controller environment" in result.stderr
    assert not (tmp_path / "make-staging.jsonl").exists()


@pytest.mark.parametrize("server_name", ['zone = "fi-hel1"\n', 'server_name = ""\n', "server_name = var.name\n"])
@pytest.mark.parametrize(("env_name", "non_interactive"), [("prod", False), ("ci-123-cleanup", True)])
def test_destroy_refuses_without_a_quoted_hostname_to_confirm(
    tmp_path: Path, server_name: str, env_name: str, non_interactive: bool
) -> None:
    root = _test_repo(tmp_path)
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text(server_name)
    stub = _terraform_stub(tmp_path)

    result = _run(root, stub.parent, env_name, non_interactive=non_interactive,
                  input_text=server_name + "DESTROY\nyes\n")

    assert result.returncode == 1
    assert "refusing destroy without a hostname to confirm" in result.stderr
    assert not (stub.parent / "terraform.log").exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()


@pytest.mark.parametrize(("answer", "fail_apply"), [("no\n", False), ("yes\n", True)])
def test_interactive_destroy_removes_its_saved_plan_on_every_exit(
    tmp_path: Path, answer: str, fail_apply: bool
) -> None:
    root = _test_repo(tmp_path)
    (root / "terraform/providers/upcloud/environments/prod.tfvars").write_text(
        'server_name = "vpn-prod.test"\n'
    )
    stub = _terraform_stub(tmp_path, fail_apply=fail_apply)

    result = _run(
        root,
        stub.parent,
        "prod",
        fail_apply=fail_apply,
        non_interactive=False,
        input_text="vpn-prod.test\nDESTROY\n" + answer,
    )

    log = (stub.parent / "terraform.log").read_text()
    assert result.returncode != 0
    assert "plan -destroy" in log
    assert ("apply-plan-content" in log) is fail_apply
    assert not (root / "terraform/providers/upcloud/prod.destroy.tfplan").exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()


def test_a_merged_destroy_request_saves_its_plan_and_later_applies_only_that_plan(tmp_path: Path) -> None:
    root = _test_repo(tmp_path)
    (root / "terraform/providers/upcloud/environments/prod.tfvars").write_text('server_name = "vpn-prod.test"\n')
    stub = _terraform_stub(tmp_path)
    saved = tmp_path / "review/destroy.tfplan"
    saved.parent.mkdir()

    preview = _run(root, stub.parent, "prod", non_interactive=False, destroy_args=["--save-plan", str(saved)])

    assert preview.returncode == 0, preview.stderr
    assert saved.read_text() == "guarded-plan\n"
    log = (stub.parent / "terraform.log").read_text()
    assert "plan -destroy -lock=false" in log and "apply-plan-content" not in log
    assert not (stub.parent / "audit.log").exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()

    (stub.parent / "terraform.log").unlink()
    saved.write_text("reviewed-plan\n")
    merged = _run(root, stub.parent, "prod", non_interactive=False, destroy_args=["--apply-saved-plan", str(saved)])

    assert merged.returncode == 0, merged.stderr
    log = (stub.parent / "terraform.log").read_text()
    assert "plan -destroy" not in log
    assert "apply-plan-content=reviewed-plan" in log
    assert (stub.parent / "audit.log").read_text().splitlines() == [
        "append-best-effort --action destroy --env prod --provider upcloud"
        " --note hostname=vpn-prod.test resource=upcloud_server.vpn"
    ]
    assert saved.exists()
    assert not (root / "terraform/providers/upcloud/_destroy_override.tf").exists()


@pytest.mark.parametrize(("plan_resource", "extra_change", "message"), [
    ("upcloud_firewall_rules.vpn", "", "does not delete expected resource"),
    (None, ',{"address":"upcloud_firewall_rules.vpn","mode":"managed","change":{"actions":["update"]}}',
     "refusing a non-destroy plan"),
])
def test_an_applied_saved_destroy_plan_must_only_delete_and_include_the_server(
    tmp_path: Path, plan_resource: str | None, extra_change: str, message: str
) -> None:
    root = _test_repo(tmp_path)
    (root / "terraform/providers/upcloud/environments/prod.tfvars").write_text('server_name = "vpn-prod.test"\n')
    stub = _terraform_stub(tmp_path)
    saved = tmp_path / "destroy.tfplan"
    saved.write_text("reviewed-plan\n")

    result = _run(root, stub.parent, "prod", plan_resource=plan_resource, non_interactive=False,
                  destroy_args=["--apply-saved-plan", str(saved)], extra_env={"EXTRA_CHANGE": extra_change})

    assert result.returncode == 1
    assert message in result.stderr
    assert "apply-plan-content" not in (stub.parent / "terraform.log").read_text()


@pytest.mark.parametrize(("env_name", "args", "message"), [
    ("prod", ["--save-plan", "relative.tfplan"], "requires an absolute path"),
    ("prod", ["--apply-saved-plan", "/nonexistent/destroy.tfplan"], "is not a regular file"),
    ("prod", ["--save-plan", "/tmp/a", "--apply-saved-plan", "/tmp/b"], "exclude each other"),
    ("prod", ["--non-interactive", "--save-plan", "/tmp/a"], "restricted to validated ci-* environments"),
    ("ci-staging-1", ["--save-plan", "/tmp/a"], "not available for ci-staging-* environments"),
])
def test_saved_destroy_plan_modes_refuse_before_terraform(tmp_path: Path, env_name: str, args: list[str],
                                                          message: str) -> None:
    root = _test_repo(tmp_path)
    (root / f"terraform/providers/upcloud/environments/{env_name}.tfvars").write_text('server_name = "vpn.test"\n')
    stub = _terraform_stub(tmp_path)
    env = os.environ | {"PATH": f"{stub.parent}:{os.environ['PATH']}", "PROVIDER": "upcloud", "ENV": env_name}
    if env_name.startswith("ci-staging-"):
        args = [*args, "--staging-manifest", "/tmp/m", "--post-destroy-evidence", "/tmp/e"]

    result = subprocess.run(["bash", str(root / "scripts/destroy.sh"), *args], cwd=root, env=env,
                            text=True, capture_output=True)

    assert result.returncode != 0
    assert message in result.stderr
    assert not (stub.parent / "terraform.log").exists()
