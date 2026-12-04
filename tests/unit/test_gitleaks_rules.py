"""Lock the custom gitleaks rules against code-identifier false positives."""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import yaml
import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]


def _custom_rule(rule_id: str) -> dict:
    config = tomllib.loads((REPO_ROOT / ".gitleaks.toml").read_text())
    return next(rule for rule in config["rules"] if rule["id"] == rule_id)


def test_unit_test_job_installs_checksum_verified_gitleaks() -> None:
    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    )
    steps = workflow["jobs"]["unit-tests"]["steps"]
    install_index = next(
        index for index, step in enumerate(steps) if step.get("name") == "Install checksum-verified gitleaks"
    )
    pytest_index = next(
        index for index, step in enumerate(steps) if step.get("name") == "pytest tests/unit/"
    )
    install_command = steps[install_index]["run"]

    assert install_index < pytest_index
    # The leak-detection tool itself must be supply-chain verified, matching
    # the zizmor install pattern: pinned release archive + sha256 check.
    assert "gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" in install_command
    assert "${GITLEAKS_SHA256}  ${archive}" in install_command
    assert "go install" not in install_command


def test_snell_credential_rule_ignores_python_psk_identifiers() -> None:
    regex = re.compile(_custom_rule("snell-credential")["regex"])

    assert regex.search("_client_psk = _client_config_credentials(config)") is None
    assert regex.search("_rotated_psk = rotate_credentials(config)") is None


def test_snell_credential_rule_still_detects_credential_assignment() -> None:
    regex = re.compile(_custom_rule("snell-credential")["regex"])

    assert regex.search("psk: AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA") is not None
    assert regex.search("snell userkey = BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB") is not None
    assert regex.search("snell_psk = CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC") is not None


def test_preshared_key_rule_detects_client_and_secrets_forms() -> None:
    regex = re.compile(_custom_rule("wireguard-preshared-key")["regex"])
    value = "A" * 43 + "="

    assert regex.search(f"PresharedKey = {value}") is not None
    assert regex.search(f'preshared_key: "{value}"') is not None
    assert regex.search("PresharedKey = <PSK>") is None


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _gitleaks(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("gitleaks")
    assert executable is not None, "gitleaks is a required repository prerequisite"
    return subprocess.run(
        [
            executable,
            "git",
            *args,
            "--config",
            str(REPO_ROOT / ".gitleaks.toml"),
            "--redact",
            "--no-banner",
            ".",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
    )


def _temporary_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test")
    (repo / ".gitignore").write_text("secrets/local/\n")
    (repo / "code.py").write_text("_client_psk = load_credentials(config)\n")
    _git(repo, "add", ".gitignore", "code.py")
    _git(repo, "commit", "-qm", "initial")
    return repo


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_gitleaks_history_ignores_code_identifier_false_positive(tmp_path: Path) -> None:
    repo = _temporary_repo(tmp_path)

    assert _gitleaks(repo).returncode == 0


@pytest.mark.parametrize("case", ["public-pin", "different-value", "different-path", "different-key"])
@pytest.mark.parametrize("digest", [
    "23cd9af937744d97776ee35ecad4972cf4b2109d1e0fe6be9930467608f7c8ae",
    "e4bd9119f50ae7c41658b1abd0679ae06f98bd864a2907ff33f2f2cf7081b214",
])
@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_xray_public_digest_exception_is_exact(tmp_path: Path, case: str, digest: str) -> None:
    repo = _temporary_repo(tmp_path)
    if case == "different-value":
        digest = digest[:-1] + ("a" if digest[-1] != "a" else "b")
    path = ".github/actions/install-xray/action.yml" if case != "different-path" else "other.yml"
    key = "XRAY_SHA256" if case != "different-key" else "JFROG_TOKEN"
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"        {key}: {digest}\n")
    _git(repo, "add", path)
    _git(repo, "commit", "-qm", "public digest boundary")
    assert (_gitleaks(repo).returncode == 0) == (case == "public-pin")


def test_per_device_credential_rules_detect_client_material() -> None:
    uuid = re.compile(_custom_rule("xray-client-uuid")["regex"])
    short_id = re.compile(_custom_rule("reality-short-id")["regex"])

    assert uuid.search('"uuid": "0f8fad5b-d9cb-469f-a165-70867728950e"') is not None
    assert uuid.search("uuid: 0f8fad5b-d9cb-469f-a165-70867728950e") is not None
    assert uuid.search("filesystem_uuid = 0f8fad5b-d9cb-469f-a165-70867728950e") is None
    assert uuid.search("uuid: <CLIENT_UUID>") is None
    assert short_id.search('"short_id": "0123456789abcdef"') is not None
    assert short_id.search("shortIds: [\"a1b2c3d4\"]") is not None
    assert short_id.search("shortIds: [\"\", \"a1b2c3d4\"]") is not None
    assert short_id.search("short_id: <SHORT_ID>") is None


@pytest.mark.parametrize("path", [
    "ansible/roles/example/molecule/default/host_vars.yml",
    # Only reviewed example files are exempt; ".example." in a name is not.
    "secrets/staging.example.secrets.yaml",
])
@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_a_new_molecule_or_example_file_is_scanned(tmp_path: Path, path: str) -> None:
    repo = _temporary_repo(tmp_path)
    target = repo / path
    target.parent.mkdir(parents=True)
    secret = "B" * 32
    target.write_text(f"psk: {secret}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "add molecule input")

    result = _gitleaks(repo)

    assert result.returncode == 1
    assert secret not in result.stdout + result.stderr


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_gitleaks_history_detects_committed_hybrid_age_identity(tmp_path: Path) -> None:
    repo = _temporary_repo(tmp_path)
    subprocess.run(["age-keygen", "-pq", "-o", str(tmp_path / "identity.txt")], check=True, capture_output=True)
    # Only the secret line: the public key comment would trip the unrelated generic-api-key rule.
    secret = next(line for line in (tmp_path / "identity.txt").read_text().splitlines() if line.startswith("AGE-"))
    (repo / "identity.txt").write_text(secret + "\n")
    _git(repo, "add", "identity.txt")
    _git(repo, "commit", "-qm", "add identity")

    result = _gitleaks(repo)

    assert result.returncode == 1
    assert secret not in result.stdout + result.stderr


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_gitleaks_history_detects_committed_secret(tmp_path: Path) -> None:
    repo = _temporary_repo(tmp_path)
    secret = "A" * 32
    (repo / "credential.conf").write_text(f"psk: {secret}\n")
    _git(repo, "add", "credential.conf")
    _git(repo, "commit", "-qm", "add credential")

    result = _gitleaks(repo)

    assert result.returncode == 1
    assert secret not in result.stdout + result.stderr


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_gitleaks_ignores_untracked_local_operator_secret(tmp_path: Path) -> None:
    repo = _temporary_repo(tmp_path)
    secret_file = repo / "secrets" / "local" / "client.conf"
    secret_file.parent.mkdir(parents=True)
    secret_file.write_text("snell_psk = AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n")

    assert _gitleaks(repo).returncode == 0
    assert _gitleaks(repo, "--staged").returncode == 0


@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_gitleaks_staged_scan_detects_force_added_local_secret(tmp_path: Path) -> None:
    repo = _temporary_repo(tmp_path)
    secret_file = repo / "secrets" / "local" / "client.conf"
    secret_file.parent.mkdir(parents=True)
    secret_file.write_text("snell_psk = AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n")
    _git(repo, "add", "-f", "secrets/local/client.conf")

    assert _gitleaks(repo).returncode == 0
    staged = _gitleaks(repo, "--staged")
    assert staged.returncode == 1
    assert "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA" not in staged.stdout + staged.stderr


def test_actionlint_is_checksum_verified_not_go_installed() -> None:
    import yaml as _yaml

    workflow = _yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    )
    job_name = next(
        name for name, job in workflow["jobs"].items()
        if any(step.get("name", "").startswith("Install") and "actionlint" in step.get("name", "") for step in job.get("steps", []))
    )
    steps = workflow["jobs"][job_name]["steps"]
    install = next(step["run"] for step in steps if "actionlint" in step.get("name", ""))
    assert "ACTIONLINT_SHA256}  ${archive}" in install
    assert "go install" not in install


@pytest.mark.parametrize("case", ["generator", "literal", "different-path", "appended-secret"])
@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_snell_generator_exception_is_exact(tmp_path: Path, case: str) -> None:
    repo = _temporary_repo(tmp_path)
    source = "variant['users'].append({'name': name, 'userkey': secrets.token_urlsafe(32)})"
    if case == "literal":
        source = source.replace("secrets.token_urlsafe(32)", "'" + "Z" * 32 + "'")
    if case == "appended-secret":
        source += "; psk = '" + "Z" * 32 + "'"
    path = "scripts/device_lifecycle_credentials.py" if case != "different-path" else "other.py"
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source + "\n")
    _git(repo, "add", path)
    _git(repo, "commit", "-qm", "credential generation boundary")
    assert (_gitleaks(repo).returncode == 0) == (case == "generator")


@pytest.mark.parametrize("case", ["example", "different-value", "different-path"])
@pytest.mark.usefixtures("isolated_synthetic_git_config")
def test_vpnd_redaction_test_uuid_exception_is_exact(tmp_path: Path, case: str) -> None:
    repo = _temporary_repo(tmp_path)
    value = "123e4567-e89b-12d3-a456-426614174000"
    if case == "different-value":
        value = value[:-1] + "1"
    path = "vpnd/tests/test_runner.py" if case != "different-path" else "vpnd/tests/other.py"
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f'    uuid = "{value}"\n')
    _git(repo, "add", path)
    _git(repo, "commit", "-qm", "synthetic uuid boundary")
    assert (_gitleaks(repo).returncode == 0) == (case == "example")
