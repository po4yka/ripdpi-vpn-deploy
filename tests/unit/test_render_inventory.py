"""Test for scripts/render-inventory.sh.

Feeds tf-output-sample.json through the script via a custom terraform stub
that handles the `console` subcommand (needed for allowed_ssh_cidrs) and
asserts the stdout matches inventory-sample.ini byte-for-byte.

render-inventory.sh writes to ansible/inventory/generated.ini AND cats it to
stdout.  We capture stdout for the comparison.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.usefixtures("stub_tofu_backend")

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
STUBS_BIN = REPO_ROOT / "tests" / "stubs" / "bin"
SCRIPT = REPO_ROOT / "scripts" / "render-inventory.sh"
WAIT_SCRIPT = REPO_ROOT / "scripts" / "wait-cloud-init.sh"
EXPECTED_INVENTORY = FIXTURES / "inventory-sample.ini"


def _make_stub(bin_dir: Path, name: str, body: str) -> None:
    p = bin_dir / name
    p.write_text("#!/bin/sh\n" + body + "\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _build_terraform_stub(bin_dir: Path, fixture: Path) -> None:
    """Write a terraform stub that handles all subcommands used by render-inventory.sh.

    The standard stub handles `output -raw <key>` and `output -json` but
    returns nothing for `console`.  render-inventory.sh calls:

        terraform -chdir=<dir> console -lock=false -no-color -var-file=<f> <<< "jsonencode(var.allowed_ssh_cidrs)"

    and pipes the result through `jq -r .` then `jq -c .`.
    We return `"[\\"203.0.113.0/24\\"]"` (a JSON-encoded JSON string) so that
    the two jq calls decode it to `["203.0.113.0/24"]`.

    We hardcode the fixture path so the stub works from any directory.
    """
    fixture_path = str(fixture)
    body = f"""
STUB_LOG="${{STUB_LOG:-/dev/null}}"
printf 'STUB: tofu %s\\n' "$*" >> "${{STUB_LOG}}"

FIXTURE="{fixture_path}"

# Consume all leading -chdir=... flags (terraform allows them anywhere).
while true; do
  case "${{1:-}}" in
    -chdir=*) shift ;;
    *) break ;;
  esac
done

case "${{1:-}}" in
  output)
    shift
    if [ "${{1:-}}" = "-json" ]; then
      if [ -n "${{2:-}}" ]; then
        jq -c --arg key "${{2}}" '.[$key].value' "${{FIXTURE}}"
      else
        cat "${{FIXTURE}}"
      fi
      exit 0
    fi
    if [ "${{1:-}}" = "-raw" ]; then
      key="${{2:-}}"
      jq -jr --arg key "$key" \
        'if has($key) then .[$key].value else halt_error(1) end' \
        "${{FIXTURE}}"
      exit $?
    fi
    exit 0
    ;;
  console)
    expression="$(cat)"
    case "$expression" in
      *var.enable_provider_firewall*) printf '%s\\n' "${{STUB_PROVIDER_FIREWALL:-false}}"; exit 0 ;;
      *var.build_env*) printf '"\\\\"prod\\\\""\\n'; exit 0 ;;
      *admin_ssh_public_keys*) printf '"[\\\\"ssh-ed25519 AAAAOPERATOR op@fixture\\\\"]"\\n'; exit 0 ;;
    esac
    # Return a JSON-encoded JSON array for allowed_ssh_cidrs.
    # jq -r . decodes the outer quotes → ["203.0.113.0/24"]
    # jq -c . compacts it  → ["203.0.113.0/24"]
    printf '"[\\\\"203.0.113.0/24\\\\"]"\\n'
    exit 0
    ;;
  *)
    exit 0
    ;;
esac
"""
    _make_stub(bin_dir, "tofu", body)


def test_external_tfvars_root_and_inventory_output_stay_in_the_ops_checkout(tmp_path):
    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    _build_terraform_stub(stub_bin, FIXTURES / "tf-output-sample.json")
    ops = tmp_path / "ops"
    tfvars = ops / "config/tfvars/upcloud/prod.tfvars"
    tfvars.parent.mkdir(parents=True)
    tfvars.write_text("# ops tfvars\n")
    output = ops / "config/inventories/prod.ini"
    output.parent.mkdir(parents=True)
    local_inventory = REPO_ROOT / "ansible/inventory/generated.ini"
    local_before = local_inventory.read_bytes() if local_inventory.exists() else None
    env = {**os.environ, "PATH": f"{stub_bin}:{os.environ['PATH']}", "PROVIDER": "upcloud", "ENV": "prod",
           "ANSIBLE_SSH_PRIVATE_KEY_FILE": "/tmp/test-ssh-key", "STUB_LOG": str(tmp_path / "stub.log"),
           "TFVARS_ROOT": str(ops / "config/tfvars"), "INVENTORY_OUTPUT": str(output)}
    for name in ("HOSTS", "COHORTS", "AWG_EVIDENCE_MODES"):
        env.pop(name, None)

    result = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=env, cwd=str(REPO_ROOT))

    assert result.returncode == 0, result.stderr
    consoles = [line for line in (tmp_path / "stub.log").read_text().splitlines() if " console " in line]
    assert consoles and all(f"-var-file={tfvars}" in line for line in consoles)
    assert all("-lock=false" in line.split() for line in consoles)
    assert "[vpn]" in output.read_text()
    assert (local_inventory.read_bytes() if local_inventory.exists() else None) == local_before

    env["TFVARS_ROOT"] = "config/tfvars"
    refused = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=env, cwd=str(REPO_ROOT))
    assert refused.returncode != 0
    assert "TFVARS_ROOT must be an absolute path" in refused.stderr


@pytest.mark.parametrize("provider_firewall,nat_range,valid", [
    (False, "", True),
    (True, "", True),
    (False, "32768-60999", True),
    (False, None, False),
    (True, "32768-60999", True),
    (True, "40000-45000", True),
    (True, None, False),
    (True, "1023-65535", False),
    (True, "1024-65535", False),
    (True, "2222-60999", False),
    (True, "1024-2222", False),
    (True, "32768-65536", False),
    (True, "45000-40000", False),
    (True, "true", False),
    (True, "01-65535", False),
    (True, "32768-60999 extra=unsafe", False),
])
def test_render_inventory_matches_fixture(tmp_path, provider_firewall, nat_range, valid):
    """render-inventory.sh output must match inventory-sample.ini exactly.

    The script requires:
      - terraform binary (stubbed via PATH)
      - jq binary (real)
      - terraform/providers/upcloud/environments/prod.tfvars to exist (file
        presence check in shell, before terraform is invoked)
      - ansible/inventory/ directory to exist (for generated.ini)

    We create prod.tfvars temporarily and restore all touched files on exit.
    """
    import shutil as _shutil
    if not _shutil.which("jq"):
        pytest.skip("jq not found on PATH")

    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    data = json.loads((FIXTURES / "tf-output-sample.json").read_text())
    if nat_range is None:
        data.pop("nat_source_port_range", None)
    else:
        data["nat_source_port_range"] = {"value": nat_range}
    fixture = tmp_path / "tf-output.json"
    fixture.write_text(json.dumps(data))
    _build_terraform_stub(stub_bin, fixture)

    # The script checks for the tfvars file before invoking terraform.
    # Create a minimal placeholder (content is irrelevant — only existence matters
    # because our terraform stub ignores it).
    tfvars_path = REPO_ROOT / "terraform" / "providers" / "upcloud" / "environments" / "prod.tfvars"
    tfvars_existed = tfvars_path.exists()
    tfvars_original = tfvars_path.read_bytes() if tfvars_existed else None
    if not tfvars_existed:
        tfvars_path.write_text("# test fixture placeholder\n")

    generated_ini = REPO_ROOT / "ansible" / "inventory" / "generated.ini"
    had_generated = generated_ini.exists()
    original_content = generated_ini.read_bytes() if had_generated else None

    env = os.environ.copy()
    env["PATH"] = f"{stub_bin}:{env['PATH']}"
    env["ANSIBLE_SSH_PRIVATE_KEY_FILE"] = "/tmp/test-ssh-key"
    env["PROVIDER"] = "upcloud"
    env["ENV"] = "prod"
    env.pop("HOSTS", None)
    env.pop("COHORTS", None)
    env.pop("AWG_EVIDENCE_MODES", None)
    env["STUB_LOG"] = str(tmp_path / "stub.log")
    env["STUB_PROVIDER_FIREWALL"] = str(provider_firewall).lower()

    try:
        result = subprocess.run(
            ["bash", str(SCRIPT)],
            capture_output=True,
            text=True,
            env=env,
            cwd=str(REPO_ROOT),
        )
    finally:
        # Restore generated.ini.
        if had_generated and original_content is not None:
            generated_ini.write_bytes(original_content)
        elif not had_generated and generated_ini.exists():
            generated_ini.unlink()
        # Restore prod.tfvars.
        if not tfvars_existed and tfvars_path.exists():
            tfvars_path.unlink()
        elif tfvars_existed and tfvars_original is not None:
            tfvars_path.write_bytes(tfvars_original)

    if not valid:
        assert result.returncode != 0
        assert "wrote " not in result.stdout
        return
    if result.returncode != 0:
        pytest.fail(
            f"render-inventory.sh exited {result.returncode}:\n"
            f"stdout: {result.stdout[:1000]}\nstderr: {result.stderr[:500]}"
        )

    # The script prints "wrote ...\n--\n" before the inventory content.
    # Extract just the inventory portion (everything after "--\n").
    stdout = result.stdout
    separator = "--\n"
    if separator in stdout:
        inventory_out = stdout[stdout.index(separator) + len(separator):]
    else:
        inventory_out = stdout

    expected = EXPECTED_INVENTORY.read_text()
    if nat_range:
        lines = expected.splitlines()
        lines[1] = lines[1].replace(" server_ipv6=", f" terraform_nat_source_port_range={nat_range} server_ipv6=")
        expected = "\n".join(lines) + "\n"
    assert inventory_out == expected, (
        f"Inventory output does not match fixture.\n"
        f"--- expected ---\n{expected}\n"
        f"--- got ---\n{inventory_out}"
    )


def test_vultr_inventory_waits_for_secondary_ipv4_guest_convergence(tmp_path):
    """Never publish the Vultr honeypot address before the guest owns it."""
    import shutil as _shutil

    if not _shutil.which("jq"):
        pytest.skip("jq not found on PATH")

    fixture_data = json.loads((FIXTURES / "tf-output-sample.json").read_text())
    fixture_data["honeypot_ipv4"]["value"] = "198.51.100.20"
    fixture = tmp_path / "vultr-output.json"
    fixture.write_text(json.dumps(fixture_data), encoding="utf-8")

    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    _build_terraform_stub(stub_bin, fixture)
    _make_stub(
        stub_bin,
        "ssh",
        'printf "STUB: ssh %s\\n" "$*" >> "${STUB_LOG}"\n'
        'exit "${SSH_GUEST_HAS_IP:-1}"',
    )

    tfvars_path = REPO_ROOT / "terraform" / "providers" / "vultr" / "environments" / "prod.tfvars"
    tfvars_existed = tfvars_path.exists()
    tfvars_original = tfvars_path.read_bytes() if tfvars_existed else None
    if not tfvars_existed:
        tfvars_path.write_text("# test fixture placeholder\n")

    generated_ini = REPO_ROOT / "ansible" / "inventory" / "generated.ini"
    had_generated = generated_ini.exists()
    original_content = generated_ini.read_bytes() if had_generated else None

    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{stub_bin}:{env['PATH']}",
            "ANSIBLE_SSH_PRIVATE_KEY_FILE": "/tmp/test-ssh-key",
            "PROVIDER": "vultr",
            "ENV": "prod",
            "STUB_LOG": str(tmp_path / "stub.log"),
            "VULTR_GUEST_IPV4_ATTEMPTS": "1",
            "VULTR_GUEST_IPV4_DELAY_SECONDS": "0",
            "SSH_GUEST_HAS_IP": "1",
        }
    )
    env.pop("HOSTS", None)
    env.pop("COHORTS", None)
    env.pop("AWG_EVIDENCE_MODES", None)

    try:
        not_converged = subprocess.run(
            ["bash", str(SCRIPT)],
            capture_output=True,
            text=True,
            env=env,
            cwd=str(REPO_ROOT),
        )
        assert not_converged.returncode != 0
        assert "secondary IPv4 is not configured in the guest" in not_converged.stderr
        ssh_calls = Path(env["STUB_LOG"]).read_text()
        assert "StrictHostKeyChecking=yes" in ssh_calls
        assert "StrictHostKeyChecking=accept-new" not in ssh_calls

        env["SSH_GUEST_HAS_IP"] = "0"
        converged = subprocess.run(
            ["bash", str(SCRIPT)],
            capture_output=True,
            text=True,
            env=env,
            cwd=str(REPO_ROOT),
        )
        assert converged.returncode == 0, converged.stderr
        assert "honeypot_listen_addr=198.51.100.20" in converged.stdout
        ssh_log = (tmp_path / "stub.log").read_text()
        assert "198.51.100.20" in ssh_log
        assert "-p 2222" in ssh_log
    finally:
        if had_generated and original_content is not None:
            generated_ini.write_bytes(original_content)
        elif not had_generated and generated_ini.exists():
            generated_ini.unlink()
        if not tfvars_existed and tfvars_path.exists():
            tfvars_path.unlink()
        elif tfvars_existed and tfvars_original is not None:
            tfvars_path.write_bytes(tfvars_original)


def test_wait_cloud_init_uses_terraform_ssh_port() -> None:
    source = WAIT_SCRIPT.read_text()

    assert "output -raw ssh_port" in source
    assert '"$IP" "$SSH_USER" "$SSH_PORT"' in source
    assert "bootstrap_readiness.py" in source


def _isolated_wait_script(tmp_path):
    """Run the real wait and remote shell; substitute only TF, SSH and the marker path."""
    import shutil
    import sys

    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copyfile(WAIT_SCRIPT, root / "scripts/wait-cloud-init.sh")
    controller = root / "scripts/bootstrap_readiness.py"
    shutil.copyfile(REPO_ROOT / "scripts/bootstrap_readiness.py", controller)
    controller.write_text(
        controller.read_text().replace(
            "import time\n",
            'import time\n\nwith open(os.environ["WAIT_CONTROLLER_LOG"], "a", encoding="utf-8") as stream:\n'
            '    stream.write("controller\\n")\n',
            1,
        )
    )
    _make_stub(root / "scripts", "terraform-env.sh",
               'case "$3" in server_ipv4) printf 192.0.2.1;; '
               'admin_user) printf deploy;; ssh_port) printf 2222;; *) exit 99;; esac')
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _make_stub(bindir, "cloud-init",
               'printf "called\\n" >> "$WAIT_CLOUD_LOG"; '
               'printf "synthetic-cloud-private-output\\n"; '
               'printf "synthetic-cloud-private-error\\n" >&2; '
               'if [ "$WAIT_CLOUD_CODE" = hang-once ]; then '
               'if [ "$(wc -l < "$WAIT_CLOUD_LOG")" -eq 1 ]; then sleep 30; fi; exit 0; fi; '
               'exit "$WAIT_CLOUD_CODE"')
    ssh = bindir / "ssh"
    ssh.write_text("#!" + sys.executable + "\n" + '''
import json, os, subprocess, sys, time
from pathlib import Path
with open(os.environ["WAIT_SSH_LOG"], "a") as stream:
    stream.write(json.dumps(sys.argv[1:]) + "\\n")
if os.environ.get("WAIT_REQUIRE_IDENTITIES_ONLY") == "1":
    if sys.argv[1:3] != ["-F", "/dev/null"] or "IdentitiesOnly=yes" not in sys.argv[1:] or "IdentityAgent=none" not in sys.argv[1:]:
        sys.exit(255)
if sys.argv[-1] == "true":
    sys.exit(0)
if os.environ.get("WAIT_SSH_FAULT") == "hang":
    child = subprocess.Popen(["sleep", "60"])
    pids = Path(os.environ["WAIT_SSH_PIDS"])
    pids.with_suffix(".tmp").write_text(json.dumps([os.getpid(), child.pid, os.getpgrp()]))
    pids.with_suffix(".tmp").replace(pids)
    time.sleep(60)
if os.environ.get("WAIT_SSH_FAULT") == "disconnect":
    sys.exit(255)
marker_boundary = 'test() { if [ "$1" = -f ] && [ "$2" = /var/lib/cloud-init-vpn-bootstrap.done ]; then builtin test -f "$WAIT_MARKER"; else builtin test "$@"; fi; }; '
sys.exit(subprocess.run(["bash", "-c", marker_boundary + sys.argv[-1]]).returncode)
''')
    ssh.chmod(0o700)
    assert shutil.which("timeout"), "GNU timeout is required for the remote wait regression"
    environment = {**os.environ, "PATH": str(bindir) + os.pathsep + os.environ["PATH"],
                   "PROVIDER": "upcloud", "ENV": "test", "ANSIBLE_SSH_PRIVATE_KEY_FILE": "fixture-key",
                   "WAIT_CLOUD_CODE": "0", "WAIT_MARKER": str(tmp_path / "bootstrap.done"),
                   "WAIT_CLOUD_LOG": str(tmp_path / "cloud.log"), "WAIT_SSH_PIDS": str(tmp_path / "pids.json"),
                   "WAIT_SSH_LOG": str(tmp_path / "ssh.jsonl"),
                   "WAIT_CONTROLLER_LOG": str(tmp_path / "controllers.log")}
    return root / "scripts/wait-cloud-init.sh", environment


@pytest.mark.parametrize("cloud_code,expected", [(0, None), (1, "cloud-init error"),
                                                 (2, "cloud-init recoverable error")])
def test_wait_requires_error_free_cloud_init_even_with_marker(tmp_path, cloud_code, expected):
    script, environment = _isolated_wait_script(tmp_path)
    environment["WAIT_CLOUD_CODE"] = str(cloud_code)
    Path(environment["WAIT_MARKER"]).touch()
    result = subprocess.run(["bash", str(script)], env=environment, capture_output=True, text=True, timeout=10)
    assert (result.returncode == 0) == (expected is None), result.stdout + result.stderr
    if expected:
        assert expected in result.stderr
    assert "synthetic-cloud-private" not in result.stdout + result.stderr
    calls = [json.loads(line) for line in Path(environment["WAIT_SSH_LOG"]).read_text().splitlines()]
    assert len(calls) == 2
    assert all("BatchMode=yes" in call for call in calls)
    assert all(call[call.index("-p") + 1] == "2222" for call in calls)
    assert all("StrictHostKeyChecking=accept-new" in call for call in calls)
    assert Path(environment["WAIT_CONTROLLER_LOG"]).read_text().splitlines() == ["controller"]


def test_wait_uses_only_the_selected_key_when_an_agent_is_present(tmp_path):
    script, environment = _isolated_wait_script(tmp_path)
    environment["SSH_AUTH_SOCK"] = str(tmp_path / "agent.sock")
    environment["WAIT_REQUIRE_IDENTITIES_ONLY"] = "1"
    Path(environment["WAIT_MARKER"]).touch()

    result = subprocess.run(["bash", str(script)], env=environment, capture_output=True, text=True, timeout=10)

    assert result.returncode == 0, result.stdout + result.stderr
    calls = [json.loads(line) for line in Path(environment["WAIT_SSH_LOG"]).read_text().splitlines()]
    assert len(calls) == 2
    assert all("IdentitiesOnly=yes" in call for call in calls)
    assert all(call[:2] == ["-F", "/dev/null"] for call in calls)
    assert all("IdentityAgent=none" in call for call in calls)


@pytest.mark.parametrize("cloud_code", [124, 137])
def test_wait_retries_remote_deadline_then_reports_cloud_timeout(tmp_path, cloud_code):
    script, environment = _isolated_wait_script(tmp_path)
    environment["WAIT_CLOUD_CODE"] = str(cloud_code)
    Path(environment["WAIT_MARKER"]).touch()
    result = subprocess.run(["bash", str(script)], env=environment, capture_output=True, text=True, timeout=15)
    assert result.returncode != 0
    assert "cloud-init timeout" in result.stderr
    assert "SSH session timeout" not in result.stderr
    assert len(Path(environment["WAIT_CLOUD_LOG"]).read_text().splitlines()) == 30
    assert "synthetic-cloud-private" not in result.stdout + result.stderr


def test_wait_retries_a_real_remote_timeout_then_accepts_completed_bootstrap(tmp_path):
    script, environment = _isolated_wait_script(tmp_path)
    environment["WAIT_CLOUD_CODE"] = "hang-once"
    Path(environment["WAIT_MARKER"]).touch()
    result = subprocess.run(["bash", str(script)], env=environment, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(Path(environment["WAIT_CLOUD_LOG"]).read_text().splitlines()) == 2
    assert "bootstrap ready" in result.stdout
    assert "synthetic-cloud-private" not in result.stdout + result.stderr


@pytest.mark.parametrize("fault,expected", [("marker", "bootstrap marker missing"),
                                           ("disconnect", "SSH transport failure"),
                                           ("unavailable", "cloud-init status unavailable")])
def test_wait_failure_categories_do_not_claim_readiness(tmp_path, fault, expected):
    script, environment = _isolated_wait_script(tmp_path)
    environment["WAIT_SSH_FAULT"] = fault
    if fault == "unavailable":
        environment["WAIT_CLOUD_CODE"] = "127"
    result = subprocess.run(["bash", str(script)], env=environment, capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert expected in result.stderr
    assert "bootstrap ready" not in result.stdout
    assert "synthetic-cloud-private" not in result.stdout + result.stderr


def test_wait_bounds_connected_ssh_and_kills_its_descendants(tmp_path):
    import signal

    script, environment = _isolated_wait_script(tmp_path)
    environment["WAIT_SSH_FAULT"] = "hang"
    process = subprocess.Popen(["bash", str(script)], env=environment, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, start_new_session=True)
    pids_file = Path(environment["WAIT_SSH_PIDS"])
    try:
        try:
            stdout, stderr = process.communicate(timeout=13)
        except subprocess.TimeoutExpired:
            pytest.fail("connected SSH exceeded its production session deadline")
        assert process.returncode != 0
        assert "SSH session timeout" in stderr
        assert "cloud-init timeout" not in stderr
        assert "synthetic-cloud-private" not in stdout + stderr
        for pid in json.loads(pids_file.read_text())[:2]:
            state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
            assert not state.stdout.strip() or state.stdout.strip().startswith("Z"), "SSH descendant still running"
    finally:
        groups = {process.pid}
        if pids_file.exists():
            groups.add(json.loads(pids_file.read_text())[2])
        for group in groups:
            assert group != os.getpgrp()
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                # Deadline/cancellation cleanup may already have removed this group.
                pass
        process.communicate()


@pytest.mark.parametrize("interrupt", ["SIGTERM", "SIGINT"])
def test_wait_interruption_kills_only_its_ssh_process_group(tmp_path, interrupt):
    import signal
    import time

    script, environment = _isolated_wait_script(tmp_path)
    environment["WAIT_SSH_FAULT"] = "hang"
    process = subprocess.Popen(["bash", str(script)], env=environment, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, start_new_session=True)
    pids_file = Path(environment["WAIT_SSH_PIDS"])
    try:
        # Synchronize at the SSH boundary; setup may use the 15s readiness budget.
        # The actual interruption-to-cleanup bound below remains three seconds.
        deadline = time.monotonic() + 20
        while not pids_file.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert pids_file.exists(), "SSH fixture did not start"
        process.send_signal(getattr(signal, interrupt))
        stdout, stderr = process.communicate(timeout=3)
        assert process.returncode == 128 + getattr(signal, interrupt)
        assert "bootstrap ready" not in stdout + stderr
        for pid in json.loads(pids_file.read_text())[:2]:
            state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
            assert not state.stdout.strip() or state.stdout.strip().startswith("Z"), "SSH descendant still running"
    finally:
        groups = {process.pid}
        if pids_file.exists():
            groups.add(json.loads(pids_file.read_text())[2])
        for group in groups:
            assert group != os.getpgrp()
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                # Deadline/cancellation cleanup may already have removed this group.
                pass
        process.communicate()


def test_wait_cancellation_during_spawn_cleans_the_real_child(tmp_path):
    """Inject SIGTERM at Popen return before production code can assign its child."""
    import signal
    import sys

    script, environment = _isolated_wait_script(tmp_path)
    environment["WAIT_SSH_FAULT"] = "hang"
    spawned = tmp_path / "spawned.pid"
    environment["WAIT_SPAWNED_PID"] = str(spawned)
    runtime = tmp_path / "bin/python3"
    runtime.write_text(f'''#!{sys.executable}
import os, runpy, signal, subprocess, sys
from pathlib import Path
if not sys.argv[1].endswith("bootstrap_readiness.py"):
    os.execv({sys.executable!r}, [{sys.executable!r}, *sys.argv[1:]])
sys.argv = sys.argv[1:]
original = subprocess.Popen
def interrupted_spawn(command, **kwargs):
    child = original(command, **kwargs)
    if command[-1] != "true":
        Path(os.environ["WAIT_SPAWNED_PID"]).write_text(str(child.pid))
        os.kill(os.getpid(), signal.SIGTERM)
    return child
subprocess.Popen = interrupted_spawn
runpy.run_path(sys.argv[0], run_name="__main__")
''')
    runtime.chmod(0o700)
    process = subprocess.Popen(["bash", str(script)], env=environment, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        process.communicate(timeout=5)
        assert process.returncode != 0
        child_pid = int(spawned.read_text())
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(child_pid)], capture_output=True, text=True)
        assert not state.stdout.strip() or state.stdout.strip().startswith("Z"), "spawned SSH escaped cleanup"
    finally:
        groups = {process.pid}
        if spawned.exists():
            groups.add(int(spawned.read_text()))
        for group in groups:
            assert group != os.getpgrp()
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                # Deadline/cancellation cleanup may already have removed this group.
                pass
        process.communicate()


def _isolated_inventory_repo(tmp_path):
    import shutil

    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    for script in ("render-inventory.sh", "terraform-env.sh", "tofu_backend.py", "validate-secrets.py",
                   "transport_semantics.py", "awg_device_binding.py"):
        shutil.copy(REPO_ROOT / "scripts" / script, root / "scripts" / script)
    for provider in ("upcloud", "hetzner"):
        envdir = root / "terraform" / "providers" / provider / "environments"
        envdir.mkdir(parents=True)
        (envdir / "test.tfvars").write_text("")
    (root / "ansible" / "inventory").mkdir(parents=True)
    (root / "ansible" / "inventory" / "generated.ini").write_text("last-good\n")
    (root / "ansible" / "group_vars").mkdir()
    (root / "ansible" / "group_vars" / "vpn-p0.yml").write_text("---\n")
    (root / "ansible" / "group_vars" / "all.yml").write_text(
        "---\nobservability_contract:\n  enabled_environments: []\n"
        "  schema_version: 1\n  credential_mode: systemd\n"
    )
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _build_terraform_stub(bindir, FIXTURES / "tf-output-sample.json")
    _make_stub(bindir, "ssh", "echo unexpected SSH call >&2; exit 99")
    env = {
        **os.environ,
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "ANSIBLE_SSH_PRIVATE_KEY_FILE": "/tmp/test-key",
        "PROVIDER": "upcloud",
        "ENV": "test",
        "HOSTS": "upcloud:test",
        "COHORTS": "",
        "AWG_EVIDENCE_MODES": "",
        "STUB_LOG": str(tmp_path / "terraform.log"),
    }
    for key in (
        "OBSERVABILITY_HOST_CLASSES",
        "OBSERVABILITY_FAILURE_DOMAINS",
        "OBSERVABILITY_SENTINELS_JSON",
        "VPN_SECRETS_FILE",
    ):
        env.pop(key, None)
    return root, env


@pytest.mark.parametrize("topology", [False, True], ids=["public-listeners", "topology"])
def test_inventory_base64_crlf_wrapping_preserves_payload(tmp_path, topology):
    """Keep real encoder output on one INI line, including CRLF implementations."""
    if topology:
        from tests.unit.test_observability_topology import _inventory_repo

        root, env = _inventory_repo(tmp_path)
    else:
        root, env = _isolated_inventory_repo(tmp_path)
    encoder = shutil.which("base64")
    assert encoder, "a real Base64 encoder is required"
    captured = tmp_path / "encoded"
    captured.mkdir()
    wrapper = tmp_path / "bin" / "base64"
    wrapper.write_text(f'''#!{sys.executable}
import subprocess, sys
from pathlib import Path
captured = Path({str(captured)!r})
payload = sys.stdin.buffer.read()
encoded = subprocess.run([{encoder!r}], input=payload, capture_output=True, check=True).stdout
encoded = b"".join(encoded.splitlines())
wrapped = b"\\r\\n".join(encoded[i:i + 64] for i in range(0, len(encoded), 64)) + b"\\r\\n"
index = len(list(captured.glob("*.input")))
(captured / f"{{index}}.input").write_bytes(payload)
(captured / f"{{index}}.output").write_bytes(wrapped)
sys.stdout.buffer.write(wrapped)
''')
    wrapper.chmod(0o700)

    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        cwd=root, env=env, capture_output=True, timeout=20,
    )

    assert result.returncode == 0, result.stderr
    inventory = (root / "ansible/inventory/generated.ini").read_bytes()
    field = b"observability_topology_b64" if topology else b"terraform_public_listeners_b64"
    encoded = re.search(rb"(?:^|[ \n])" + field + rb"=([^ \n]+)", inventory).group(1)
    index = 3 if topology else 0
    wrapped = (captured / f"{index}.output").read_bytes()
    assert wrapped.count(b"\r\n") > 1
    assert b"\r" not in encoded
    assert base64.b64decode(encoded, validate=True) == (captured / f"{index}.input").read_bytes()
    assert b"\r" not in inventory


def _tailnet_handoff(tmp_path, *, alias="vpn-test.example.com",
                     public_address="198.51.100.10", ssh_port=2222,
                     management_address="100.64.0.42"):
    management_source = "100.64.0.10" if ":" not in management_address else "fd7a:115c:a1e0::10"
    binding = {
        "inventory_alias": alias,
        "public_address": public_address,
        "ssh_port": ssh_port,
        "public_sources": ["192.0.2.10"],
        "approved_sources": [management_source],
        "host_key_sha256": "a" * 64,
        "source_revision": "b" * 40,
        "deployable_digest": "c" * 64,
    }
    canonical = (json.dumps(binding, sort_keys=True, separators=(",", ":")) + "\n").encode()
    nonce = "d" * 32
    handoff = {
        "schema_version": 1,
        "status": "configured",
        "binding": binding,
        "confirmation": {
            "status": "configured",
            "changed": False,
            "nonce": nonce,
            "generation": "tailnet-recovery-v4",
            "binding_sha256": hashlib.sha256(canonical).hexdigest(),
            "lease": {
                "boot_id": "12345678-1234-4234-9234-123456789abc",
                "started_ms": 1000,
                "deadline_ms": 301000,
            },
            "node": {
                "id": "node-id",
                "hostname": "vpn-enroll-" + nonce,
                "ipv4": "100.64.0.42",
                "ipv6": "fd7a:115c:a1e0::42",
            },
        },
        "contexts": [
            {
                "user": "deploy",
                "host": "192.0.2.10",
                "addr": "192.0.2.10",
                "laddr": public_address,
                "lport": ssh_port,
            },
            {
                "user": "deploy",
                "host": management_source,
                "addr": management_source,
                "laddr": management_address,
                "lport": ssh_port,
            },
        ],
    }
    path = tmp_path / "tailnet-handoff.json"
    path.write_text(json.dumps(handoff), encoding="utf-8")
    path.chmod(0o600)
    return path


@pytest.mark.parametrize("cohort", ["missing", "../p0", "p0]"])
def test_unknown_cohort_fails_before_terraform_and_preserves_inventory(tmp_path, cohort):
    root, env = _isolated_inventory_repo(tmp_path)
    env["COHORTS"] = cohort
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode != 0
    assert "unknown or invalid cohort" in result.stderr
    assert not Path(env["STUB_LOG"]).exists()
    assert (root / "ansible/inventory/generated.ini").read_text() == "last-good\n"


def test_inventory_replacement_never_exposes_a_partial_file(tmp_path):
    """A reader of the old inventory sees it whole; the new one keeps its mode."""
    root, env = _isolated_inventory_repo(tmp_path)
    inventory = root / "ansible/inventory/generated.ini"
    inventory.chmod(0o640)
    with inventory.open() as reader:
        result = subprocess.run(
            ["bash", str(root / "scripts/render-inventory.sh")],
            env=env, capture_output=True, text=True, timeout=20,
        )
        assert result.returncode == 0, result.stderr
        assert reader.read() == "last-good\n"
    assert inventory.read_text().startswith("[vpn]\n")
    assert inventory.stat().st_mode & 0o777 == 0o640
    assert [path.name for path in inventory.parent.iterdir()] == ["generated.ini"]


def test_failed_optional_address_read_stops_before_the_inventory_changes(tmp_path):
    root, env = _isolated_inventory_repo(tmp_path)
    bindir = tmp_path / "bin"
    (bindir / "tofu").rename(bindir / "terraform.real")
    # Only the full output listing fails, as it does for an unreadable state.
    _make_stub(bindir, "tofu",
               'case "$*" in *"output -json") echo "state lock failed" >&2; exit 1 ;; esac\n'
               f'exec "{bindir}/terraform.real" "$@"')
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 1
    assert "cannot read Terraform outputs for upcloud:test" in result.stderr
    assert (root / "ansible/inventory/generated.ini").read_text() == "last-good\n"


@pytest.mark.parametrize("response", ["exit 37", "exit 0", "echo invalid-json"])
def test_failed_console_read_preserves_last_inventory(tmp_path, response):
    root, env = _isolated_inventory_repo(tmp_path)
    bindir = tmp_path / "bin"
    (bindir / "tofu").rename(bindir / "tofu.real")
    _make_stub(bindir, "tofu", f'case "$*" in *" console "*) {response} ;; esac\n'
               f'exec "{bindir}/tofu.real" "$@"')
    result = subprocess.run(["bash", str(root / "scripts/render-inventory.sh")],
                            env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode != 0
    assert (root / "ansible/inventory/generated.ini").read_text() == "last-good\n"


def test_duplicate_host_alias_preserves_last_inventory(tmp_path):
    root, env = _isolated_inventory_repo(tmp_path)
    env["HOSTS"] = "upcloud:test,hetzner:test"
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode != 0
    assert "duplicate inventory alias" in result.stderr
    assert "upcloud:test" in result.stderr and "hetzner:test" in result.stderr
    assert (root / "ansible/inventory/generated.ini").read_text() == "last-good\n"


def test_tailnet_transport_keeps_terraform_public_service_address(tmp_path):
    root, env = _isolated_inventory_repo(tmp_path)
    key = tmp_path / "identity"
    key.write_text("test-only-key")
    key.chmod(0o600)
    env["ANSIBLE_SSH_PRIVATE_KEY_FILE"] = str(key)
    env["TAILNET_HANDOFFS"] = str(_tailnet_handoff(tmp_path))
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    inventory = (root / "ansible/inventory/generated.ini").read_text()
    assert "ansible_host=100.64.0.42" in inventory
    assert "vpn_service_address=198.51.100.10" in inventory
    spec = importlib.util.spec_from_file_location("fleet_inspection", REPO_ROOT / "scripts/fleet_inspection.py")
    inspection = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inspection)
    host = inspection.select_hosts(root / "ansible/inventory/generated.ini", ["vpn-test.example.com"])[0]
    assert host["address"] == "198.51.100.10"
    assert host["transport"] == "100.64.0.42"
    assert host["alias"] == "198.51.100.10"

    env["TAILNET_HANDOFFS"] = "-"
    public = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=20,
    )
    assert public.returncode == 0, public.stderr
    assert "ansible_host=198.51.100.10" in (root / "ansible/inventory/generated.ini").read_text()


def _render_with_outputs(tmp_path, mutate):
    root, env = _isolated_inventory_repo(tmp_path)
    data = json.loads((FIXTURES / "tf-output-sample.json").read_text())
    mutate(data)
    fixture = tmp_path / "service-output.json"
    fixture.write_text(json.dumps(data))
    _build_terraform_stub(tmp_path / "bin", fixture)
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=20,
    )
    return result, (root / "ansible/inventory/generated.ini").read_text()


def test_service_generations_move_only_the_client_endpoint(tmp_path):
    def rotated(data):
        data["service_ipv4_addresses"]["value"] = ["203.0.113.21", "203.0.113.22"]
        data["service_ipv4"]["value"] = "203.0.113.22"

    result, inventory = _render_with_outputs(tmp_path, rotated)

    assert result.returncode == 0, result.stderr
    line = next(item for item in inventory.splitlines() if item.startswith("vpn-test.example.com "))
    assert " ansible_host=198.51.100.10 " in line
    assert " vpn_host_address=198.51.100.10 " in line
    assert " vpn_service_address=203.0.113.22 " in line
    assert " vpn_service_addresses='[\"203.0.113.21\",\"203.0.113.22\"]' " in line


@pytest.mark.parametrize("mutate", [
    pytest.param(lambda data: data.pop("service_ipv4_addresses"), id="missing-addresses"),
    pytest.param(lambda data: data.pop("service_ipv4"), id="missing-endpoint"),
    pytest.param(lambda data: data["service_ipv4_addresses"].update(value=["203.0.113.21"]), id="endpoint-not-newest"),
    pytest.param(lambda data: data.update(service_ipv4={"value": "203.0.113.21"}), id="endpoint-without-addresses"),
    pytest.param(lambda data: (data["service_ipv4_addresses"].update(value=["198.51.100.10"]),
                               data["service_ipv4"].update(value="198.51.100.10")), id="primary-reused"),
    pytest.param(lambda data: (data["service_ipv4_addresses"].update(value=["203.0.113.1", "203.0.113.2", "203.0.113.3"]),
                               data["service_ipv4"].update(value="203.0.113.3")), id="three-generations"),
    pytest.param(lambda data: (data["service_ipv4_addresses"].update(value=["203.0.113.300"]),
                               data["service_ipv4"].update(value="203.0.113.300")), id="malformed"),
    pytest.param(lambda data: (data["service_ipv4_addresses"].update(value=["203.0.113.01"]),
                               data["service_ipv4"].update(value="203.0.113.01")), id="leading-zero"),
])
def test_inconsistent_service_outputs_preserve_inventory(tmp_path, mutate):
    result, inventory = _render_with_outputs(tmp_path, mutate)

    assert result.returncode != 0
    assert "service address outputs" in result.stderr
    assert inventory == "last-good\n"


def test_tailnet_ipv6_proof_selects_confirmed_management_transport(tmp_path):
    root, env = _isolated_inventory_repo(tmp_path)
    handoff = _tailnet_handoff(tmp_path, management_address="fd7a:115c:a1e0::42")
    env["TAILNET_HANDOFFS"] = str(handoff)
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    inventory = (root / "ansible/inventory/generated.ini").read_text()
    assert "ansible_host=fd7a:115c:a1e0::42" in inventory
    assert "vpn_service_address=198.51.100.10" in inventory


@pytest.mark.parametrize("handoff", [
    "relative.json", "relative path.json", "/one.json,/two.json", "/one.json,",
])
def test_invalid_tailnet_handoff_list_preserves_inventory_before_terraform(tmp_path, handoff):
    root, env = _isolated_inventory_repo(tmp_path)
    env["TAILNET_HANDOFFS"] = handoff
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode != 0
    assert "TAILNET_HANDOFFS" in result.stderr
    assert not Path(env["STUB_LOG"]).exists()
    assert (root / "ansible/inventory/generated.ini").read_text() == "last-good\n"


@pytest.mark.parametrize(("field", "value"), [
    ("alias", "other.example.com"),
    ("public_address", "198.51.100.11"),
    ("ssh_port", 22),
    ("management_address", "100.128.0.1"),
])
def test_tailnet_handoff_mismatch_preserves_inventory(tmp_path, field, value):
    root, env = _isolated_inventory_repo(tmp_path)
    handoff = _tailnet_handoff(tmp_path, **{field: value})
    env["TAILNET_HANDOFFS"] = str(handoff)
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode != 0
    assert "confirmed Tailnet handoff" in result.stderr
    assert (root / "ansible/inventory/generated.ini").read_text() == "last-good\n"


def test_tailnet_handoff_binding_digest_mismatch_preserves_inventory(tmp_path):
    root, env = _isolated_inventory_repo(tmp_path)
    handoff = _tailnet_handoff(tmp_path)
    document = json.loads(handoff.read_text())
    document["confirmation"]["binding_sha256"] = "0" * 64
    handoff.write_text(json.dumps(document), encoding="utf-8")
    env["TAILNET_HANDOFFS"] = str(handoff)
    result = subprocess.run(
        ["bash", str(root / "scripts/render-inventory.sh")],
        env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode != 0
    assert "confirmed Tailnet handoff" in result.stderr
    assert (root / "ansible/inventory/generated.ini").read_text() == "last-good\n"


@pytest.mark.parametrize('line_ending', ['lf', 'crlf'])
@pytest.mark.parametrize('observability', [False, True])
def test_wrapped_base64_keeps_one_typed_host_line(tmp_path, line_ending, observability):
    """Valid wrapped encoder output must not split a physical INI host record."""
    import base64

    import fleet_inspection

    if observability:
        spec = importlib.util.spec_from_file_location(
            'observability_inventory_helpers', REPO_ROOT / 'tests/unit/test_observability_topology.py',
        )
        helpers = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helpers)
        root, environment = helpers._inventory_repo(tmp_path)
    else:
        root, environment = _isolated_inventory_repo(tmp_path)
    encoder = tmp_path / 'bin/base64'
    encoder.write_text(
        '#!/usr/bin/env python3\n'
        'import base64, sys\n'
        'encoded = base64.encodebytes(sys.stdin.buffer.read())\n'
        + ('encoded = encoded.replace(b"\\n", b"\\r\\n")\n' if line_ending == 'crlf' else '')
        + 'sys.stdout.buffer.write(encoded)\n'
    )
    encoder.chmod(0o700)
    key = tmp_path / 'identity'
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(key)],
                   check=True, capture_output=True, timeout=10)
    environment['ANSIBLE_SSH_PRIVATE_KEY_FILE'] = str(key)
    result = subprocess.run(['bash', str(root / 'scripts/render-inventory.sh')],
                            env=environment, capture_output=True, text=True, timeout=20, check=False)
    assert result.returncode == 0, result.stderr
    generated = root / 'ansible/inventory/generated.ini'
    raw = generated.read_bytes()
    fixture = json.loads((FIXTURES / 'tf-output-sample.json').read_text())
    alias = 'upcloud-test' if observability else fixture['server_hostname']['value']
    assert b'\r' not in raw
    assert len([line for line in raw.splitlines() if line.startswith(alias.encode() + b' ')]) == 1
    host, = fleet_inspection.select_hosts(generated, [alias], include_variables=True)
    variables = host['variables']
    decoded = base64.b64decode(variables['terraform_public_listeners_b64'], validate=True)
    expected = ([{'name': 'xray', 'protocol': 'tcp', 'port': 443, 'port_range': None}]
                if observability else fixture['public_listeners']['value'])
    assert json.loads(decoded) == expected
    if observability:
        topology = json.loads(base64.b64decode(variables['observability_topology_b64'], validate=True))
        assert topology['schema_version'] == 2
        assert topology['source_revision'] == '1' * 40
        assert [node['node_id'] for node in topology['nodes']] == ['hetzner-test', 'upcloud-test', 'vultr-test']
    assert json.loads(variables['vpn_build_environment']) == 'prod'
    assert json.loads(variables['allowed_ssh_cidrs']) == ['203.0.113.0/24']
    assert json.loads(variables['admin_ssh_public_keys']) == ['ssh-ed25519 AAAAOPERATOR op@fixture']
