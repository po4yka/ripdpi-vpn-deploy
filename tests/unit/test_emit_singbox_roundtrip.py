"""Round-trip test for scripts/emit-singbox.sh.

Runs the script against test fixtures (stub terraform + stub sops on PATH,
real jq/python3) and asserts the emitted JSON has the expected structure.

The sops stub copies secrets-sample.yml (YAML) to the target file but
emit-singbox.sh calls `sops --decrypt --output-type json`.  The stub ignores
--output-type, so we supply a JSON-format copy of the fixture and point
SOPS_FILE at it directly.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from vpn_maps import complete_vpn

pytestmark = pytest.mark.usefixtures("stub_tofu_backend")

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
STUBS_BIN = REPO_ROOT / "tests" / "stubs" / "bin"
SCRIPT = REPO_ROOT / "scripts" / "emit-singbox.sh"
BUNDLE_SCRIPT = REPO_ROOT / "scripts" / "emit-bundle.sh"
BUNDLE_VALIDATOR = REPO_ROOT / "scripts" / "validate-bundle.py"
KILLSWITCH_SCRIPT = REPO_ROOT / "scripts" / "check-singbox-killswitch.py"



def _require_tool(name: str) -> None:
    if not shutil.which(name):
        pytest.skip(f"required binary not found on PATH: {name}")


def _secrets_as_json(tmp_path: Path) -> Path:
    """Return path to a JSON copy of secrets-sample.yml, with laptop in all client lists."""
    raw = yaml.safe_load(FIXTURES.joinpath("secrets-sample.yml").read_text())

    hy_clients = raw.get("hysteria", {}).get("clients", [])
    if not any(c.get("name") == "laptop" for c in hy_clients):
        hy_clients.append(
            {"name": "laptop", "password": "fixture-hysteria-password-laptop-001"}
        )
        raw["hysteria"]["clients"] = hy_clients

    out = tmp_path / "secrets-fixture.json"
    out.write_text(json.dumps(raw))
    out.chmod(0o600)
    return out


def _make_sops_stub(bin_dir: Path, sops_file: Path) -> None:
    """Create a sops stub that decrypts by printing $SOPS_FILE to stdout.

    emit-singbox.sh calls:
        sops --decrypt --output-type json "$sops_file" > "$secrets_tmp"

    The positional arg ($sops_file) is the source file to decrypt; the
    output is redirected via shell to $secrets_tmp.  We just cat $SOPS_FILE
    (which is the JSON fixture) to stdout — the shell redirect does the rest.
    We never need to copy because the caller always redirects stdout.
    """
    stub = bin_dir / "sops"
    stub.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "# Custom test sops stub: prints SOPS_FILE to stdout on --decrypt.\n"
        "decrypt=0\n"
        'for arg in "$@"; do\n'
        '  case "$arg" in\n'
        "    --decrypt|-d) decrypt=1 ;;\n"
        "  esac\n"
        "done\n"
        'if [ "$decrypt" -eq 1 ]; then\n'
        "  cat >/dev/null\n"
        f'  cat "${{SOPS_FILE:-{sops_file}}}"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    stub.chmod(stub.stat().st_mode | 0o111)


def _build_env(tmp_path: Path, sops_file: Path) -> dict[str, str]:
    """Build subprocess env: custom sops stub on PATH, SOPS_FILE set."""
    sops_file.chmod(0o600)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _make_sops_stub(bin_dir, sops_file)

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{STUBS_BIN}:{env['PATH']}"
    env["SOPS_FILE"] = str(sops_file)
    env["STUB_LOG"] = str(tmp_path / "stub.log")
    for var in (
        "HOSTS",
        "SOPS_FILES",
        "COHORTS",
        "PROVIDER",
        "ENV",
        "VPN_SECRETS_FILE",
    ):
        env.pop(var, None)
    return env


def _run_script(
    client: str,
    tmp_path: Path,
    extra_env: dict[str, str] | None = None,
    extra_args: list[str] | None = None,
) -> subprocess.CompletedProcess:
    secrets_json = _secrets_as_json(tmp_path)
    env = _build_env(tmp_path, secrets_json)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(SCRIPT), client, *(extra_args or [])],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(REPO_ROOT),
    )


def _run_bundle(
    client: str,
    tmp_path: Path,
    extra_env: dict[str, str] | None = None,
    extra_args: list[str] | None = None,
    hysteria_version: str = "v2.13.0",
) -> subprocess.CompletedProcess:
    secrets_json = _secrets_as_json(tmp_path)
    secrets = json.loads(secrets_json.read_text())
    secrets["hysteria"]["salamander_enabled"] = True
    secrets["hysteria"]["version"] = hysteria_version
    secrets_json.write_text(json.dumps(secrets))

    env = _build_env(tmp_path, secrets_json)
    bin_dir = tmp_path / "bin"
    for tool in ("awg", "wg"):
        stub = bin_dir / tool
        stub.write_text("#!/bin/sh\nprintf 'server-public-fixture'\n")
        stub.chmod(0o700)
    if extra_env:
        env.update(extra_env)

    return subprocess.run(
        ["bash", str(BUNDLE_SCRIPT), client, *(extra_args or [])],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(REPO_ROOT),
    )


def _run_snell_only_script(
    tmp_path: Path, *, omit_variant: str | None = None, empty_credential: str | None = None
) -> subprocess.CompletedProcess:
    repo = tmp_path / "snell-repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "ansible/group_vars").mkdir(parents=True)
    (repo / "ansible/roles/snell/defaults").mkdir(parents=True)
    (repo / "terraform/providers/upcloud").mkdir(parents=True)
    shutil.copy2(SCRIPT, repo / "scripts/emit-singbox.sh")
    for module in ("tofu_backend.py", "client_payload.py", "client_delivery_identity.py", "payload_failover_policy.py", "bundle_health.py", "address_admission.py", "fleet_inspection.py", "awg_client.py", "awg_device_binding.py", "encrypted_client_document.py", "ripdpi_cohort_fingerprint.py"):
        shutil.copy2(REPO_ROOT / "scripts" / module, repo / "scripts" / module)
    shutil.copy2(REPO_ROOT / "scripts/transport_semantics.py", repo / "scripts/transport_semantics.py")
    shutil.copytree(REPO_ROOT / "scripts/opslib", repo / "scripts/opslib")
    shutil.copy2(
        REPO_ROOT / "scripts/terraform-env.sh", repo / "scripts/terraform-env.sh"
    )
    shutil.copy2(
        REPO_ROOT / "ansible/roles/snell/defaults/main.yml",
        repo / "ansible/roles/snell/defaults/main.yml",
    )
    shutil.copy2(REPO_ROOT / "ansible/role-tiers.yml", repo / "ansible/role-tiers.yml")
    (repo / "ansible/group_vars/all.yml").write_text(
        yaml.safe_dump(
            {
                "vpn": complete_vpn(**{
                    "enable_xray_reality": False,
                    "enable_nginx_xhttp": False,
                    "enable_hysteria": False,
                    "enable_snell": True,
                })
            }
        )
    )
    variants = [
        {
            "id": "v4-stream",
            "psk": "v4-key",
            "users": [{"name": "laptop", "userkey": "v4-user-key-123"}],
        },
        {
            "id": "v6-default",
            "psk": "v6-default-key",
            "users": [{"name": "laptop", "userkey": "v6-default-user"}],
        },
        {
            "id": "v6-unshaped",
            "psk": "v6-unshaped-key",
            "users": [{"name": "laptop", "userkey": "v6-unshaped-user"}],
        },
    ]
    if empty_credential == 'psk':
        variants[0]['psk'] = ''
    elif empty_credential == 'userkey':
        variants[0]['users'][0]['userkey'] = ''
    if omit_variant:
        variants = [variant for variant in variants if variant["id"] != omit_variant]
    secrets = tmp_path / "snell-secrets.json"
    secrets.write_text(json.dumps({"snell_secrets": {"variants": variants}}))
    secrets.chmod(0o600)
    fake_bin = tmp_path / "snell-bin"
    fake_bin.mkdir()
    (fake_bin / "sops").write_text('#!/bin/sh\ncat >/dev/null\ncat "$SOPS_FILE"\n')
    (fake_bin / "tofu").write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        "  *'workspace select'*) exit 0 ;;\n"
        "  *'server_ipv4'*) printf '203.0.113.10' ;;\n"
        "  *'server_hostname'*) printf 'snell-test-node' ;;\n"
        "  *) exit 0 ;;\n"
        "esac\n"
    )
    (fake_bin / "sops").chmod(0o700)
    (fake_bin / "tofu").chmod(0o700)
    environment = os.environ.copy()
    for var in ("HOSTS", "SOPS_FILES", "COHORTS", "VPN_SECRETS_FILE"):
        environment.pop(var, None)
    environment.update(
        {
            "PATH": f"{fake_bin}:{environment['PATH']}",
            "SOPS_FILE": str(secrets),
            "PROVIDER": "upcloud",
            "ENV": "staging",
        }
    )
    return subprocess.run(
        ["bash", str(repo / "scripts/emit-singbox.sh"), "laptop"],
        capture_output=True,
        text=True,
        env=environment,
        cwd=repo,
    )


def _run_shape_only_emitter(
    tmp_path: Path,
    *,
    flow: str,
    finalmask: bool = False,
    cohort_finalmask: bool | None = None,
    profile_format: str = "sing-box",
) -> subprocess.CompletedProcess:
    """Exercise the emitted P0 client shape from a self-contained group-vars tree."""
    repo = tmp_path / "shape-repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "ansible/group_vars").mkdir(parents=True)
    (repo / "ansible/roles/snell/defaults").mkdir(parents=True)
    (repo / "terraform/providers/upcloud").mkdir(parents=True)
    shutil.copy2(SCRIPT, repo / "scripts/emit-singbox.sh")
    for module in ("tofu_backend.py", "client_payload.py", "client_delivery_identity.py", "payload_failover_policy.py", "bundle_health.py", "address_admission.py", "fleet_inspection.py", "awg_client.py", "awg_device_binding.py", "encrypted_client_document.py", "ripdpi_cohort_fingerprint.py"):
        shutil.copy2(REPO_ROOT / "scripts" / module, repo / "scripts" / module)
    shutil.copy2(REPO_ROOT / "scripts/transport_semantics.py", repo / "scripts/transport_semantics.py")
    shutil.copytree(REPO_ROOT / "scripts/opslib", repo / "scripts/opslib")
    shutil.copy2(
        REPO_ROOT / "scripts/terraform-env.sh", repo / "scripts/terraform-env.sh"
    )
    shutil.copy2(
        REPO_ROOT / "ansible/roles/snell/defaults/main.yml",
        repo / "ansible/roles/snell/defaults/main.yml",
    )
    shutil.copy2(REPO_ROOT / "ansible/role-tiers.yml", repo / "ansible/role-tiers.yml")
    (repo / "ansible/group_vars/all.yml").write_text(
        yaml.safe_dump(
            {
                "vpn": complete_vpn(**{
                    "enable_xray_reality": True,
                    "enable_nginx_xhttp": False,
                    "enable_hysteria": False,
                    "enable_snell": False,
                    "xray_flow_mode": flow,
                }),
                "p0_reality_flow_mode": "vision",
                "p0_reality_shapes": {
                    "vision": {
                        "client_flow": "xtls-rprx-vision",
                        "client_mux": False,
                        "finalmask": False,
                    },
                    "mux": {"client_flow": "", "client_mux": True, "finalmask": False},
                },
                "xray_port": 1443,
                "xray_fallback_port": 0,
                "nginx_xhttp_public_port": 8443,
                "hysteria_port": 443,
                "hysteria_port_range": "",
                "hysteria_hop_interval": "30s",
                "xray_utls_fingerprint": "chrome",
            }
        )
    )
    secrets = _secrets_as_json(tmp_path)
    payload = json.loads(secrets.read_text())
    payload["xray"].pop("cohorts", None)
    if finalmask:
        (repo / "ansible/group_vars/all.yml").write_text(
            yaml.safe_dump(
                {
                    **yaml.safe_load((repo / "ansible/group_vars/all.yml").read_text()),
                    "vpn": complete_vpn(**{
                        "enable_xray_reality": True,
                        "enable_nginx_xhttp": False,
                        "enable_hysteria": False,
                        "enable_snell": False,
                        "xray_flow_mode": flow,
                        "xray_finalmask": True,
                    }),
                }
            )
        )
    if cohort_finalmask is not None:
        payload["xray"]["cohorts"] = [
            {
                "name": "explicit-shape",
                "port": 1443,
                "flow_mode": flow,
                "finalmask": cohort_finalmask,
                "clients": ["laptop"],
            }
        ]
    secrets.write_text(json.dumps(payload))
    bin_dir = tmp_path / "shape-bin"
    bin_dir.mkdir()
    (bin_dir / "sops").write_text('#!/bin/sh\ncat >/dev/null\ncat "$SOPS_FILE"\n')
    (bin_dir / "tofu").write_text(
        '#!/bin/sh\ncase "$*" in\n'
        "  *'workspace select'*) exit 0 ;;\n"
        "  *'server_ipv4'*) printf '203.0.113.10' ;;\n"
        "  *'server_hostname'*) printf 'shape-test-node' ;;\n"
        "  *) exit 0 ;;\nesac\n"
    )
    for command in (bin_dir / "sops", bin_dir / "tofu"):
        command.chmod(0o700)
    environment = os.environ.copy()
    for var in ("HOSTS", "SOPS_FILES", "COHORTS", "VPN_SECRETS_FILE"):
        environment.pop(var, None)
    environment.update(
        {
            "PATH": f"{bin_dir}:{environment['PATH']}",
            "SOPS_FILE": str(secrets),
            "PROVIDER": "upcloud",
            "ENV": "staging",
        }
    )
    return subprocess.run(
        ["bash", str(repo / "scripts/emit-singbox.sh"), "laptop", "--profile-format", profile_format],
        capture_output=True,
        text=True,
        env=environment,
        cwd=repo,
    )


def _utls_fingerprints(bundle: dict) -> list[str]:
    """Every uTLS fingerprint emitted across the protocol outbounds."""
    fps = []
    for ob in bundle["outbounds"]:
        utls = ob.get("tls", {}).get("utls")
        if isinstance(utls, dict) and "fingerprint" in utls:
            fps.append(utls["fingerprint"])
    return fps



def _plaintext_emitter(tmp_path, *, mode=0o600):
    source = _secrets_as_json(tmp_path)
    secrets = json.loads(source.read_text())
    secrets["hysteria"]["clients"][-1]["password"] = "authoritative-plaintext-password"
    plaintext = tmp_path / "private-runtime-secrets.yaml"
    plaintext.write_text(yaml.safe_dump(secrets))
    plaintext.chmod(mode)
    env = _build_env(tmp_path, source)
    env["VPN_SECRETS_FILE"] = str(plaintext)
    (tmp_path / "bin/sops").write_text(
        '#!/bin/sh\nprintf "unexpected decrypt\\n" >> "$STUB_LOG"\nexit 71\n'
    )
    work = tmp_path / "runtime"
    work.mkdir()
    env["TMPDIR"] = str(work)
    return plaintext, env


def _run_plaintext_emitter(env):
    return subprocess.run(
        ["bash", str(SCRIPT), "laptop"],
        capture_output=True,
        text=True,
        env=env,
        cwd=REPO_ROOT,
        timeout=20,
    )


def test_emit_profile_for_bound_endpoint_without_state_access(tmp_path):
    _, env = _plaintext_emitter(tmp_path)
    env.update(HOSTS="upcloud:prod", COHORTS="p0")
    (tmp_path / "bin/tofu").write_text("#!/bin/sh\nexit 70\n")
    args = ["bash", str(SCRIPT), "laptop", "--server-ipv4", "192.0.2.230"]
    result = subprocess.run(args, capture_output=True, text=True, env=env, cwd=REPO_ROOT, timeout=20)
    assert result.returncode == 0, result.stderr
    servers = [row["server"] for row in json.loads(result.stdout)["outbounds"] if "server" in row]
    assert servers and set(servers) == {"192.0.2.230"}
    env.update(HOSTS="upcloud:prod,hetzner:prod", COHORTS="p0,p0")
    ambiguous = subprocess.run(args, capture_output=True, env=env, cwd=REPO_ROOT, timeout=20)
    assert ambiguous.returncode and not ambiguous.stdout


@pytest.mark.parametrize("mode", [0o600, 0o400])
@pytest.mark.parametrize("hosts", ["upcloud:prod", "upcloud:prod,hetzner:prod"])
def test_emit_singbox_uses_explicit_plaintext_without_sops(tmp_path, mode, hosts):
    plaintext, env = _plaintext_emitter(tmp_path, mode=mode)
    env["HOSTS"] = hosts
    before = plaintext.read_bytes()
    result = _run_plaintext_emitter(env)
    assert result.returncode == 0, result.stderr
    outbounds = json.loads(result.stdout)["outbounds"]
    passwords = [
        item["password"] for item in outbounds if item.get("type") == "hysteria2"
    ]
    assert passwords == ["laptop:authoritative-plaintext-password"] * len(
        hosts.split(",")
    )
    assert "unexpected decrypt" not in Path(env["STUB_LOG"]).read_text()
    assert plaintext.read_bytes() == before
    assert plaintext.stat().st_mode & 0o777 == mode
    assert not list(Path(env["TMPDIR"]).iterdir())


@pytest.mark.parametrize(
    "kind", ["missing", "symlink", "directory", "fifo", "loose", "yaml", "empty"]
)
def test_emit_singbox_rejects_invalid_plaintext_without_fallback(tmp_path, kind):
    plaintext, env = _plaintext_emitter(tmp_path)
    if kind in {"missing", "symlink", "directory", "fifo"}:
        plaintext.unlink()
    if kind == "symlink":
        target = tmp_path / "symlink-target.yaml"
        target.write_text("{}")
        target.chmod(0o600)
        plaintext.symlink_to(target)
    elif kind == "directory":
        plaintext.mkdir()
    elif kind == "fifo":
        os.mkfifo(plaintext, 0o600)
    elif kind == "loose":
        plaintext.chmod(0o644)
    elif kind == "yaml":
        plaintext.write_text("private-value: [secret-content-marker")
    elif kind == "empty":
        env["VPN_SECRETS_FILE"] = ""
    result = _run_plaintext_emitter(env)
    assert result.returncode != 0
    assert "plaintext secrets" in result.stderr
    assert str(plaintext) not in result.stdout + result.stderr
    assert "secret-content-marker" not in result.stdout + result.stderr
    assert not Path(env["STUB_LOG"]).exists(), "must fail before decrypt or terraform"
    assert not list(Path(env["TMPDIR"]).iterdir())


def test_emit_singbox_rejects_plaintext_and_per_host_sops_sources(tmp_path):
    _, env = _plaintext_emitter(tmp_path)
    env["SOPS_FILES"] = env["SOPS_FILE"]
    result = _run_plaintext_emitter(env)
    assert result.returncode != 0
    assert "SOPS_FILES" in result.stderr
    assert not Path(env["STUB_LOG"]).exists()


def _make_fleet_pins(sops_file):
    return ["HOSTS=", "COHORTS=", "SOPS_FILES=", f"SOPS_FILE={sops_file}"]


def test_make_decrypt_then_emit_singbox_decrypts_exactly_once(tmp_path):
    plaintext, env = _plaintext_emitter(tmp_path)
    source = tmp_path / "source.yaml"
    source.write_bytes(plaintext.read_bytes())
    plaintext.unlink()
    env.pop("VPN_SECRETS_FILE")
    (tmp_path / "bin/sops").write_text(
        '#!/bin/sh\nprintf "decrypt\\n" >> "$STUB_LOG"\ncat "$SOPS_FILE"\n'
    )
    args = [
        "make",
        "--no-print-directory",
        f"SECRETS_FILE={plaintext}",
        *_make_fleet_pins(source),
        "CLIENT=laptop",
    ]
    decrypt = subprocess.run(
        [*args, "decrypt"],
        env=env,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert decrypt.returncode == 0, decrypt.stderr
    source.unlink()
    emitted = subprocess.run(
        [*args, "emit-singbox"],
        env=env,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert emitted.returncode == 0, emitted.stderr
    assert json.loads(emitted.stdout)["outbounds"]
    assert Path(env["STUB_LOG"]).read_text().splitlines().count("decrypt") == 1


def test_make_emit_singbox_rejects_missing_explicit_plaintext(tmp_path):
    plaintext, env = _plaintext_emitter(tmp_path)
    plaintext.unlink()
    env.pop("VPN_SECRETS_FILE")
    result = subprocess.run(
        [
            "make",
            "--no-print-directory",
            "emit-singbox",
            "CLIENT=laptop",
            f"SECRETS_FILE={plaintext}",
            *_make_fleet_pins(env["SOPS_FILE"]),
        ],
        env=env,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode != 0
    assert "plaintext secrets" in result.stderr
    assert str(plaintext) not in result.stdout + result.stderr
    assert not Path(env["STUB_LOG"]).exists()


def test_emit_singbox_json_structure(tmp_path):
    """emit-singbox.sh laptop emits valid JSON with outbounds, route, dns."""
    _require_tool("jq")

    result = _run_script("laptop", tmp_path)
    if result.returncode != 0:
        pytest.fail(
            f"emit-singbox.sh exited {result.returncode}:\n"
            f"stdout: {result.stdout[:2000]}\n"
            f"stderr: {result.stderr[:2000]}"
        )

    bundle = json.loads(result.stdout)

    for key in ("outbounds", "route", "dns"):
        assert key in bundle, f"missing top-level key: {key!r}"

    outbounds = bundle["outbounds"]
    assert len(outbounds) > 0, "outbounds list is empty"

    tags = {ob.get("tag") for ob in outbounds}
    assert "select" in tags, "'select' outbound missing"
    assert "auto" in tags, "'auto' (urltest) outbound missing"
    auto = next(ob for ob in outbounds if ob.get("tag") == "auto")
    assert auto["interval"] == "30m", "latency probing must stay a half-hour cadence"
    assert "direct" in tags, "'direct' outbound missing"
    assert "block" in tags, "'block' outbound missing"

    assert not any(
        outbound.get("transport", {}).get("type") == "xhttp" for outbound in outbounds
    )

    proto_obs = [
        ob for ob in outbounds if ob.get("tag", "").startswith(("p0-", "p1-", "p2-"))
    ]
    assert proto_obs, "no protocol outbounds (p0/p1/p2) found"


@pytest.mark.parametrize("profile_format", ["sing-box", "ripdpi"])
@pytest.mark.parametrize("explicit_cohort", [False, True])
def test_emit_singbox_p0_mux_refuses_before_publication(tmp_path: Path, profile_format: str, explicit_cohort: bool) -> None:
    _require_tool("jq")
    result = _run_shape_only_emitter(tmp_path, flow="mux", profile_format=profile_format,
                                     cohort_finalmask=False if explicit_cohort else None)
    assert result.returncode != 0
    assert not result.stdout
    assert "Mux.Cool requires an Xray client" in result.stderr


def test_emit_singbox_refuses_finalmask_without_an_official_client_mapping(
    tmp_path: Path,
) -> None:
    _require_tool("jq")
    result = _run_shape_only_emitter(tmp_path, flow="vision", finalmask=True)
    assert result.returncode != 0
    assert "finalmask requires an Xray client" in result.stderr


def test_emit_singbox_preserves_explicit_false_cohort_finalmask(tmp_path: Path) -> None:
    """A cohort-level false must override a true global finalmask default."""
    _require_tool("jq")
    result = _run_shape_only_emitter(
        tmp_path, flow="vision", finalmask=True, cohort_finalmask=False
    )
    assert result.returncode == 0, result.stderr


def test_emit_singbox_is_accepted_by_official_parser(tmp_path):
    """The standard profile must pass the pinned official sing-box parser."""
    _require_tool("jq")
    _require_tool("sing-box")

    result = _run_script("laptop", tmp_path)
    assert result.returncode == 0, result.stderr

    config = tmp_path / "client.sing-box.json"
    config.write_text(result.stdout)
    check = subprocess.run(
        ["sing-box", "check", "-c", str(config)],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
    )
    assert check.returncode == 0, check.stderr


def test_emit_singbox_hysteria_uses_server_userpass_contract(tmp_path):
    _require_tool("jq")

    result = _run_script("laptop", tmp_path)
    assert result.returncode == 0, result.stderr
    bundle = json.loads(result.stdout)
    hysteria = next(
        outbound
        for outbound in bundle["outbounds"]
        if outbound.get("type") == "hysteria2"
    )

    assert hysteria["password"] == ("laptop:fixture-hysteria-password-laptop-001")
    assert (hysteria["up_mbps"], hysteria["down_mbps"]) == (200, 100)


def test_emit_awg_make_target_script_is_executable():
    assert os.access(REPO_ROOT / "scripts" / "emit-awg.sh", os.X_OK)


def test_emit_singbox_snell_matrix_is_manual_only(tmp_path):
    _require_tool("jq")
    result = _run_snell_only_script(tmp_path)
    assert result.returncode == 0, result.stderr
    bundle = json.loads(result.stdout)
    candidates = [
        outbound for outbound in bundle["outbounds"] if outbound.get("type") == "snell"
    ]
    assert len(candidates) == 6
    assert {outbound["reuse"] for outbound in candidates} == {False, True}
    v4 = [outbound for outbound in candidates if "v4-stream" in outbound["tag"]]
    assert len(v4) == 2 and all(
        outbound["version"] == 4 and outbound["obfs_mode"] == "none" for outbound in v4
    )
    v6_default = [
        outbound for outbound in candidates if "v6-default" in outbound["tag"]
    ]
    assert len(v6_default) == 2 and all(
        outbound["version"] == 6 and outbound["mode"] == "default"
        for outbound in v6_default
    )
    v6_unshaped = [
        outbound for outbound in candidates if "v6-unshaped" in outbound["tag"]
    ]
    assert len(v6_unshaped) == 2 and all(
        outbound["version"] == 6 and outbound["mode"] == "unshaped"
        for outbound in v6_unshaped
    )
    nested = next(
        outbound
        for outbound in bundle["outbounds"]
        if outbound.get("tag") == "snell-evaluation"
    )
    assert set(nested["outbounds"]) == {outbound["tag"] for outbound in candidates}
    selector = next(
        outbound for outbound in bundle["outbounds"] if outbound.get("tag") == "select"
    )
    assert selector["default"] == "direct"
    assert "snell-evaluation" in selector["outbounds"]
    assert not any(
        outbound.get("type") == "urltest" for outbound in bundle["outbounds"]
    )


def test_emit_singbox_snell_missing_variant_credentials_fails(tmp_path):
    _require_tool("jq")
    result = _run_snell_only_script(tmp_path, omit_variant="v6-unshaped")
    assert result.returncode != 0
    assert "missing-snell-variant" in result.stderr


def test_emit_singbox_dns_non_empty_and_detour(tmp_path):
    """dns.servers must be non-empty and remote server must detour via tunnel."""
    _require_tool("jq")

    result = _run_script("laptop", tmp_path)
    if result.returncode != 0:
        pytest.fail(f"emit-singbox.sh failed: {result.stderr[:400]}")

    bundle = json.loads(result.stdout)
    servers = bundle.get("dns", {}).get("servers", [])
    assert len(servers) >= 1, "dns.servers is empty"

    remote = next((s for s in servers if s.get("tag") == "remote"), None)
    assert remote is not None, "dns.servers has no 'remote' entry"
    assert remote["type"] == "https"
    assert remote["server"] == "1.1.1.1"
    assert "address" not in remote
    detour = remote.get("detour", "")
    assert detour not in (
        "",
        "direct",
    ), f"remote DNS detour is {detour!r} — leaks DNS traffic to ISP"


def test_emit_singbox_default_is_strict_dual_stack_killswitch(tmp_path):
    _require_tool("jq")

    result = _run_script("laptop", tmp_path)
    if result.returncode != 0:
        pytest.fail(f"emit-singbox.sh failed: {result.stderr[:400]}")

    bundle = json.loads(result.stdout)
    tun = next(inbound for inbound in bundle["inbounds"] if inbound["type"] == "tun")
    assert tun["address"] == ["172.19.0.1/30", "fdfe:dcba:9876::1/126"]
    assert "inet4_address" not in tun
    assert "inet6_address" not in tun
    assert "sniff" not in tun
    assert any(rule.get("action") == "sniff" for rule in bundle["route"]["rules"])
    assert any(rule.get("action") == "hijack-dns" for rule in bundle["route"]["rules"])

    check = subprocess.run(
        ["python3", str(KILLSWITCH_SCRIPT), "-"],
        input=result.stdout,
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
    )
    assert check.returncode == 0, check.stdout


def test_emit_singbox_per_app_bypass_fails_strict_killswitch(tmp_path):
    _require_tool("jq")

    result = _run_script(
        "laptop",
        tmp_path,
        extra_args=["--per-app-bypass", "example.app"],
    )
    if result.returncode != 0:
        pytest.fail(f"emit-singbox.sh failed: {result.stderr[:400]}")

    check = subprocess.run(
        ["python3", str(KILLSWITCH_SCRIPT), "-"],
        input=result.stdout,
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
    )
    assert check.returncode == 1
    assert "route.rules[0]" in check.stdout


@pytest.mark.parametrize("hysteria_version", ["v2.13.0", "v2.14.1"])
def test_emit_bundle_roundtrip_preserves_singbox_args_and_extension(tmp_path, hysteria_version):
    _require_tool("jq")

    result = _run_bundle(
        "phone",
        tmp_path,
        hysteria_version=hysteria_version,
        extra_env={"BUNDLE_EXPIRES": "2026-12-31T23:59:59Z"},
        extra_args=[
            "--per-app-bypass",
            "example.bypass",
            "--per-app-via-tun",
            "example.tunnel",
        ],
    )
    assert result.returncode == 0, result.stderr

    bundle_file = tmp_path / "emitted-bundle.json"
    bundle_file.write_text(result.stdout)
    validation = subprocess.run(
        [sys.executable, str(BUNDLE_VALIDATOR), str(bundle_file)],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
    )
    assert validation.returncode == 0, validation.stderr

    bundle = json.loads(result.stdout)
    assert any(
        outbound.get("transport", {}).get("type") == "xhttp"
        for outbound in bundle["outbounds"]
    )
    package_routes = {
        tuple(rule["package_name"]): rule["outbound"]
        for rule in bundle["route"]["rules"]
        if "package_name" in rule
    }
    assert package_routes == {
        ("example.bypass",): "direct",
        ("example.tunnel",): "select",
    }

    ripdpi = bundle["ripdpi"]
    assert ripdpi["schema_version"] == 3
    assert len(ripdpi["amneziawg"]) == 1
    assert ripdpi["amneziawg"][0]["cohort_fingerprint"].startswith("sha256:")
    assert ripdpi["hysteria_extras"] == {
        "p2-hysteria2-upcloud-prod": {
            "insecure": False,
            "obfs": {
                "type": "salamander",
                "password": "fixture-salamander-password-not-real",
            },
            "salamander_upstream_tag": hysteria_version,
        }
    }
    assert ripdpi["topology"] == {
        "split_hop_egress": False,
        "hysteria_realm": None,
    }
    assert ripdpi["expires"] == "2026-12-31T23:59:59Z"


def test_emit_bundle_rejects_unknown_singbox_arg(tmp_path):
    _require_tool("jq")

    result = _run_bundle(
        "phone",
        tmp_path,
        extra_args=["--not-a-singbox-option"],
    )

    assert result.returncode != 0
    assert "unrecognized arguments: --not-a-singbox-option" in result.stderr


def test_emit_singbox_no_placeholder_leaks(tmp_path):
    """Emitted JSON must not contain literal TODO/REPLACE/PLACEHOLDER strings."""
    _require_tool("jq")

    result = _run_script("laptop", tmp_path)
    if result.returncode != 0:
        pytest.fail(f"emit-singbox.sh failed: {result.stderr[:400]}")

    serialised = result.stdout
    for bad in ("TODO", "REPLACE", "PLACEHOLDER"):
        assert bad not in serialised, f"placeholder string {bad!r} found in output"


def test_emit_singbox_default_utls_fingerprint_is_chrome(tmp_path):
    """Default behaviour is unchanged: every uTLS outbound emits 'chrome'."""
    _require_tool("jq")

    result = _run_script("laptop", tmp_path)
    if result.returncode != 0:
        pytest.fail(f"emit-singbox.sh failed: {result.stderr[:400]}")

    fps = _utls_fingerprints(json.loads(result.stdout))
    assert fps, "no uTLS fingerprints found (REALITY/XHTTP outbound expected)"
    assert set(fps) == {"chrome"}, f"default fingerprint drifted: {fps}"


def test_emit_singbox_utls_fingerprint_env_override(tmp_path):
    """UTLS_FINGERPRINT overrides the fingerprint on every uTLS outbound."""
    _require_tool("jq")

    result = _run_script("laptop", tmp_path, extra_env={"UTLS_FINGERPRINT": "firefox"})
    if result.returncode != 0:
        pytest.skip(f"emit-singbox.sh failed: {result.stderr[:400]}")

    fps = _utls_fingerprints(json.loads(result.stdout))
    assert fps, "no uTLS fingerprints found"
    assert set(fps) == {"firefox"}, f"override not applied: {fps}"


def test_emit_singbox_missing_client_exits_nonzero(tmp_path):
    """Script must exit non-zero when the client name is not in secrets."""
    _require_tool("jq")

    result = _run_script("nonexistent-client-xyz", tmp_path)
    assert (
        result.returncode != 0
    ), "script should exit non-zero for an unknown client name"


@pytest.mark.parametrize("plaintext", [False, True], ids=["sops", "plaintext"])
def test_unavailable_terraform_endpoint_reports_its_fixed_category(tmp_path, plaintext):
    secrets_json = _secrets_as_json(tmp_path)
    env = _build_env(tmp_path, secrets_json)
    failing = tmp_path / "bin" / "tofu"
    failing.write_text("#!/bin/sh\necho 'workspace missing at /private/path' >&2\nexit 1\n")
    failing.chmod(0o700)
    if plaintext:
        env.pop("SOPS_FILE")
        env["VPN_SECRETS_FILE"] = str(secrets_json)

    result = subprocess.run(["bash", str(SCRIPT), "laptop"], capture_output=True, text=True, env=env,
                            cwd=str(REPO_ROOT))

    assert result.returncode == 2
    assert not result.stdout
    assert result.stderr == "client-payload: payload-input-unavailable\n"


@pytest.mark.parametrize('credential', ['psk', 'userkey'])
def test_snell_empty_consumed_credentials_refuse_without_partial_output(tmp_path, credential):
    result = _run_snell_only_script(tmp_path, empty_credential=credential)
    assert result.returncode != 0
    assert not result.stdout
    assert 'materialization refused' in result.stderr


@pytest.mark.parametrize("hosts", ["", "upcloud:prod,vultr:prod"], ids=["one-endpoint", "ambiguous"])
def test_uri_qr_encodes_one_complete_share_uri_without_changing_secrets(tmp_path, hosts):
    secrets_json = _secrets_as_json(tmp_path)
    env = _build_env(tmp_path, secrets_json)
    if hosts:
        env["HOSTS"] = hosts
    before = secrets_json.read_bytes()
    encoder = tmp_path / "bin" / "qrencode"
    encoder.write_text('#!/bin/sh\ncat > "$QR_PAYLOAD"\n')
    encoder.chmod(0o700)
    env["QR_PAYLOAD"] = str(tmp_path / "payload")

    result = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts/emit-qr.sh"), "laptop", "--type", "uri", "--stdout"],
        capture_output=True, text=True, env=env, cwd=str(REPO_ROOT),
    )

    assert secrets_json.read_bytes() == before
    if hosts:
        assert result.returncode != 0
        assert "exactly one REALITY endpoint" in result.stderr
        assert not (tmp_path / "payload").exists()
        return
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "payload").read_text() == (
        "vless://abcdef12-3456-4789-8abc-def012345678@198.51.100.10:443"
        "?encryption=none&security=reality&type=tcp&sni=cdn.example.com&fp=chrome"
        "&pbk=j0DFrbaPJWJK5bIU6nZ6bslNgp09e14a0bpvPiE4KF8&sid=11223344&flow=xtls-rprx-vision"
        "#p0-reality-upcloud-prod\n"
    )


@pytest.mark.parametrize("argument", ["--per-app-bypass", "--per-app-via-tun"])
@pytest.mark.parametrize("packages", ["", ",", ",com.app", "com.app,", "bad name", "com.app,com.app", "com..app", "*"])
def test_invalid_per_app_selection_never_emits_a_route(argument, packages, tmp_path):
    result = _run_script("laptop", tmp_path, extra_args=[argument, packages])
    assert result.returncode != 0 and not result.stdout
    assert "invalid-per-app-routing" in result.stderr


def test_per_app_route_sets_are_disjoint_and_nonempty(tmp_path):
    import client_payload
    selected = client_payload.options("singbox", hosts=["upcloud:prod"], cohorts=["p0-minimal"])
    with pytest.raises(ValueError, match="invalid-per-app-routing"):
        client_payload.materialize("phone", selected, source_paths=[], per_app_bypass="com.chat",
                                   per_app_via_tun="com.chat,com.other")
    result = _run_script("laptop", tmp_path, extra_args=["--per-app-bypass", "com.chat,android",
                                                        "--per-app-via-tun", "com.other"])
    assert result.returncode == 0
    assert json.loads(result.stdout)["route"]["rules"][:2] == [
        {"action": "route", "outbound": "direct", "package_name": ["com.chat", "android"]},
        {"action": "route", "outbound": "select", "package_name": ["com.other"]}]


def test_inventory_cohort_skips_management_groups_and_refuses_ambiguity(tmp_path, monkeypatch):
    import client_payload
    monkeypatch.setattr(client_payload, "ROOT", tmp_path)
    inventory = tmp_path / "ansible/inventory/generated.ini"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("[vpn-observability-control]\nnode-a\n[vpn-core:children]\nnode-a\n[vpn-p1-web]\nnode-a\n")
    assert client_payload.inventory_cohort("node-a") == "p1-web"
    assert client_payload.inventory_cohort("node-b") == ""
    inventory.write_text(inventory.read_text() + "[vpn-p2-udp]\nnode-a\n")
    with pytest.raises(ValueError, match="ambiguous-vpn-cohort"):
        client_payload.inventory_cohort("node-a")
