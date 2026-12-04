"""CI orchestration contracts; local boundaries do not claim a live provider run."""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import time
import urllib.error

import pytest
import yaml
from template_render import render_template

import ci_tailnet_api
from ci_tailnet_api import Enrollment, EnrollmentError
from disposable_promotion import validate_intent
from test_authenticated_http import server

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ci_real_deploy", ROOT / "scripts/ci-real-deploy.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def config():
    return {"tailnet": "example.test", "tag": "tag:ci", "templates": {
        "debian13": "00112233-4455-4677-8899-aabbccddeeff",
        "ubuntu2404": "00112233-4455-4677-8899-aabbccddee00",
    }, "reality_target": "example.test:443", "reality_server_name": "example.test",
        "probe_url": "https://example.test/204",
        "bulk_probe_url": "https://example.test/__throttle_probe", "recovery_age_recipient": "age1" + "a" * 58,
        "research": {"dns_morph_bridge": {"binary_url": "https://example.test/bridge", "binary_sha256": "a" * 64},
                     "hysteria_realm": {"linux_amd64_sha256": "b" * 64, "linux_arm64_sha256": "c" * 64}}}


@pytest.mark.parametrize("profile", MODULE.PROFILES)
def test_each_ci_profile_has_an_actual_canonical_promotion_intent(tmp_path, profile):
    value = MODULE.promotion_intent(tmp_path, config(), profile, "ci-staging-test", "vpn-test",
                                    "192.0.2.10", "b" * 64)
    assert validate_intent(value) == value
    assert "applied_at" not in value["target_identity"]
    assert value["liveness"]["sentinels"][0]["ssh_target"] == "ci-liveness"


@pytest.mark.parametrize("profile", MODULE.PROFILES)
def test_ci_provider_contract_matches_actual_role_listener_template(profile):
    variables = yaml.safe_load((ROOT / "ansible/group_vars/all.yml").read_text())
    variables.update(yaml.safe_load((ROOT / f"ansible/group_vars/vpn-ci-{profile}.yml").read_text()))
    actual = json.loads(render_template(ROOT / "ansible/templates/listener-manifest.json.j2", variables))
    spec = importlib.util.spec_from_file_location("contract", ROOT / "scripts/check-listener-contract.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    assert checker.check({"expected": MODULE.listeners(profile), "actual": actual}) == []


@pytest.mark.parametrize("distro", ["debian13", "ubuntu2404"])
def test_selected_template_is_mandatory_before_provisioning(distro):
    selected = config()
    assert MODULE.validate_config(selected, distro, "p0") == selected
    selected["templates"].pop(distro)
    with pytest.raises(MODULE.DeploymentError):
        MODULE.validate_config(selected, distro, "p0")


def test_recovery_recipient_may_be_hybrid_but_not_truncated():
    selected = config()
    selected["recovery_age_recipient"] = "age1pq1" + "a" * 1952
    assert MODULE.validate_config(selected, "debian13", "p0") == selected
    selected["recovery_age_recipient"] = "age1pq1" + "a" * 1951
    with pytest.raises(MODULE.DeploymentError, match="ci-endpoint-configuration-invalid"):
        MODULE.validate_config(selected, "debian13", "p0")


@pytest.mark.parametrize("failure,category", [
    ("json", "ci-configuration-json-invalid"),
    ("template", "ci-template-configuration-invalid"),
    ("template-type", "ci-template-configuration-invalid"),
    ("credential", "missing-UPCLOUD_TOKEN"),
])
def test_configuration_failure_publishes_safe_result_before_any_deployment(
        tmp_path, monkeypatch, capsys, failure, category):
    value = config()
    if failure == "template":
        value["templates"].pop("debian13")
    elif failure == "template-type":
        value["templates"]["debian13"] = {"private-input-marker": True}
    for name in ("UPCLOUD_TOKEN", "CI_TAILSCALE_OAUTH_CLIENT_ID", "CI_TAILSCALE_OAUTH_CLIENT_SECRET"):
        monkeypatch.setenv(name, "private-credential-marker")
    if failure == "credential":
        monkeypatch.delenv("UPCLOUD_TOKEN")
    monkeypatch.setenv("CI_DEPLOY_CONFIG", "{private-input-marker" if failure == "json" else json.dumps(value))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setattr(MODULE, "ROOT", tmp_path / "disposable-source")
    monkeypatch.setattr(sys, "platform", "linux")
    work, artifact = tmp_path / "private", tmp_path / "public"
    monkeypatch.setattr(sys, "argv", ["ci-real-deploy", "--profile", "p0", "--distro", "debian13",
        "--mode", "deploy", "--work-dir", str(work), "--artifact-dir", str(artifact)])
    monkeypatch.setattr(MODULE, "execute", lambda *_: pytest.fail("configuration failure started deployment"))
    assert MODULE.main() == 1
    result = json.loads((artifact / "result.json").read_text())
    assert result == {"schema_version": 1, "profile": "p0", "distro": "debian13",
        "source_revision": None, "status": "failed", "phases": [], "error": category, "cleanup_errors": []}
    assert not work.exists()
    assert (artifact / "result.json").stat().st_mode & 0o777 == 0o600
    captured = capsys.readouterr()
    assert "private-input-marker" not in captured.out + captured.err + json.dumps(result)
    assert "private-credential-marker" not in captured.out + captured.err + json.dumps(result)


@pytest.mark.parametrize("completed_result", [False, True])
def test_executor_startup_failure_has_result_without_overwriting_owned_report(tmp_path, monkeypatch, completed_result):
    value = config()
    value["tag"] = "invalid-tag"
    for name in ("UPCLOUD_TOKEN", "CI_TAILSCALE_OAUTH_CLIENT_ID", "CI_TAILSCALE_OAUTH_CLIENT_SECRET"):
        monkeypatch.setenv(name, "synthetic-private-marker")
    monkeypatch.setenv("CI_DEPLOY_CONFIG", json.dumps(value))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setattr(MODULE, "ROOT", tmp_path / "disposable-source")
    monkeypatch.setattr(sys, "platform", "linux")
    work, artifact = tmp_path / "private", tmp_path / "public"
    monkeypatch.setattr(sys, "argv", ["ci-real-deploy", "--profile", "p0", "--distro", "debian13",
        "--mode", "deploy", "--work-dir", str(work), "--artifact-dir", str(artifact)])
    if completed_result:
        def failed_after_report(_config, _args, _work, output):
            MODULE.document(output / "result.json", {"status": "failed", "phases": ["owned-phase"]})
            raise MODULE.DeploymentError("ci-deployment-or-cleanup-failed")
        monkeypatch.setattr(MODULE, "execute", failed_after_report)
    # The actual Enrollment constructor rejects the tag before any API call.
    old_umask, old_handler = os.umask(0o077), signal.getsignal(signal.SIGTERM)
    try:
        assert MODULE.main() == 1
    finally:
        os.umask(old_umask)
        signal.signal(signal.SIGTERM, old_handler)
    result = json.loads((artifact / "result.json").read_text())
    if completed_result:
        assert result == {"status": "failed", "phases": ["owned-phase"]}
    else:
        assert result["error"] == "tailnet-configuration-invalid"
        assert result["status"] == "failed"
    assert "synthetic-private-marker" not in json.dumps(result)


@pytest.mark.parametrize("profile,field", [("p0p4", "dns_morph_bridge"), ("p0p5", "hysteria_realm")])
def test_research_profiles_require_real_artifact_pins(profile, field):
    selected = config()
    selected["research"].pop(field)
    with pytest.raises(MODULE.DeploymentError):
        MODULE.validate_config(selected, "debian13", profile)


class API:
    def __init__(self):
        self.calls = []

    def open(self, request, timeout):
        assert timeout == 30
        self.calls.append(request)
        if request.full_url.endswith("oauth/token"):
            return io.BytesIO(b'{"access_token":"synthetic-token"}')
        if request.method == "DELETE":
            return io.BytesIO(b'{}')
        return io.BytesIO(b'{"id":"key-one","key":"tskey-auth-synthetic"}')


def test_enrollment_is_single_use_ephemeral_preauthorized_and_revokes_only_owned_key():
    api = API()
    client = Enrollment("synthetic-client", "synthetic-secret", "example.test", "tag:ci", opener=api)
    assert client.key() == "tskey-auth-synthetic"
    request = api.calls[1]
    assert request.full_url == "https://api.tailscale.com/api/v2/tailnet/example.test/keys"
    assert json.loads(request.data)["capabilities"]["devices"]["create"] == {
        "reusable": False, "ephemeral": True, "preauthorized": True, "tags": ["tag:ci"]}
    client.revoke()
    assert api.calls[-1].method == "DELETE"
    assert api.calls[-1].full_url.endswith("/keys/key-one")
    assert client.owned_keys == []


def test_enrollment_redirect_refuses_without_forwarding_credentials(monkeypatch):
    source_requests, destination_requests = [], []
    with server(destination_requests) as destination:
        with server(source_requests, status=302, destination=destination + "/steal") as origin:
            monkeypatch.setattr(ci_tailnet_api, "BASE", origin + "/")
            with pytest.raises(EnrollmentError, match="^tailnet-request-failed$"):
                Enrollment("synthetic-client", "synthetic-secret", "example.test", "tag:ci").key()
    assert [path for path, _ in source_requests] == ["/oauth/token"]
    assert destination_requests == []


def test_private_api_error_body_never_reaches_diagnostics():
    class Broken:
        def open(self, request, timeout):
            raise urllib.error.HTTPError(request.full_url, 403, "private-error-marker", {}, None)
    with pytest.raises(EnrollmentError) as error:
        Enrollment("test", "test", "example.test", "tag:ci", opener=Broken()).key()
    assert "private-error-marker" not in str(error.value)


def test_real_failed_child_output_is_private_and_not_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("UPCLOUD_TOKEN", "synthetic-provider-token")
    runtime = MODULE.Runtime(tmp_path)
    with pytest.raises(MODULE.DeploymentError) as error:
        runtime.run([sys.executable, "-c", "import sys; print('private-child-marker'); sys.exit(4)"])
    assert "private-child-marker" not in str(error.value)
    assert capsys.readouterr() == ("", "")
    log = tmp_path / "command-1.log"
    assert b"private-child-marker" in log.read_bytes()
    assert log.stat().st_mode & 0o777 == 0o600


def test_real_subprocess_timeout_refuses(tmp_path, monkeypatch):
    monkeypatch.setenv("UPCLOUD_TOKEN", "synthetic-provider-token")
    with pytest.raises(MODULE.DeploymentError, match="timeout"):
        MODULE.Runtime(tmp_path).run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.05)


@pytest.mark.parametrize("outcome", ["success", "failure", "timeout"])
def test_runtime_reclaims_descendants_before_return(tmp_path, monkeypatch, outcome):
    monkeypatch.setenv("UPCLOUD_TOKEN", "synthetic-provider-token")
    marker, stop = tmp_path / "descendant.pid", tmp_path / "stop"
    worker = ("import pathlib,time\n"
              "deadline=time.monotonic()+20\n"
              f"while time.monotonic()<deadline and not pathlib.Path({str(stop)!r}).exists(): time.sleep(.01)\n")
    program = ("import pathlib,subprocess,sys,time\n"
               f"child=subprocess.Popen([sys.executable,'-c',{worker!r}])\n"
               f"pathlib.Path({str(marker)!r}).write_text(str(child.pid))\n"
               + ("time.sleep(20)\n" if outcome == "timeout" else
                  "raise SystemExit(0)\n" if outcome == "success" else "raise SystemExit(9)\n"))
    runtime = MODULE.Runtime(tmp_path)
    try:
        if outcome == "success":
            assert runtime.run([sys.executable, "-c", program], timeout=1) == b""
        else:
            with pytest.raises(MODULE.DeploymentError):
                runtime.run([sys.executable, "-c", program], timeout=1)
        pid = int(marker.read_text())
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            state = subprocess.run(["ps", "-p", str(pid), "-o", "stat="],
                                   capture_output=True, text=True, timeout=2).stdout.strip()
            if not state or state.startswith("Z"):
                break
            time.sleep(.01)
        else:
            pytest.fail("owned descendant survived command cleanup")
    finally:
        stop.touch()


def test_runtime_keeps_stderr_private_and_stdout_separate(tmp_path, monkeypatch, capfd):
    monkeypatch.setenv("UPCLOUD_TOKEN", "synthetic-provider-token")
    result = MODULE.Runtime(tmp_path).run([
        sys.executable, "-c", "import sys;sys.stdout.write('result');sys.stderr.write('private-detail')"])
    assert result == b"result"
    assert (tmp_path / "command-1.log").read_bytes() == b"resultprivate-detail"
    assert capfd.readouterr() == ("", "")


@pytest.mark.parametrize("fail_goal", [None, "deploy", "staging-destroy", "daemon-start", "logout", "deploy-with-signal"])
def test_orchestration_requires_deploy_and_verified_cleanup(tmp_path, monkeypatch, fail_goal):
    """Provider commands are injected here; this is ordering, not live proof."""
    root, work, artifact = tmp_path / "repo", tmp_path / "private", tmp_path / "artifact"
    for path in (root, work, artifact):
        path.mkdir(mode=0o700)
    (root / "terraform/providers/upcloud/environments").mkdir(parents=True)
    monkeypatch.setattr(MODULE, "ROOT", root)
    for name in ("CI_TAILSCALE_OAUTH_CLIENT_ID", "CI_TAILSCALE_OAUTH_CLIENT_SECRET"):
        monkeypatch.setenv(name, "synthetic-value")
    monkeypatch.setattr(MODULE.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"8.8.8.8"))
    monkeypatch.setattr(MODULE, "issue_secrets", lambda *a: None)
    monkeypatch.setattr(MODULE, "bootstrap", lambda *a: None)
    calls, recorded = [], set()

    def pull(provider, environment, *, env):
        # The run's encrypted local backend is the only state source.
        assert provider == "upcloud" and env["TF_BACKEND_ROOT"] == str(work / "backend")
        assert env["TF_VAR_state_passphrase"] == (work / "state-passphrase").read_text()
        return b"{}" if environment in recorded else None

    monkeypatch.setattr(MODULE.tofu_state, "pull", pull)

    class BoundaryRuntime:
        def __init__(self, private_root):
            self.work = private_root
            self.environment = {}

        def run(self, command, **kwargs):
            command = [str(item) for item in command]
            calls.append(command)
            if command[:2] == ["git", "status"]:
                return b""
            if command[0].endswith("deploy-source-identity.sh"):
                return ("a" * 40 + " " + "b" * 64).encode()
            if command[0] == "ssh-keygen":
                MODULE.private(work / "admin.pub", "ssh-ed25519 synthetic-public-key")
            if "systemd-run" in command:
                (work / "tailscale.sock").touch()
                if fail_goal == "daemon-start":
                    raise MODULE.DeploymentError("injected-post-activation-failure")
            if "logout" in command and fail_goal == "logout":
                raise MODULE.DeploymentError("injected-logout-failure")
            if "status" in command:
                return b'{"Self":{"TailscaleIPs":["100.64.0.1"]}}'
            if command[0] == "age" and "-o" in command:
                MODULE.private(Path(command[command.index("-o") + 1]), "encrypted-boundary")
            return b""

        def script(self, name, *arguments, **kwargs):
            calls.append([name, *map(str, arguments)])
            if name == "ci-ssh-seed.py" and arguments[0] == "create":
                return json.dumps({"image_path": str(work / "seed.img"), "manifest_path": str(work / "seed.json"),
                                   "known_hosts_path": str(work / "pins"), "filesystem_uuid": "00000000-0000-4000-8000-000000000001",
                                   "image_sha256": "c" * 64, "host_public_key_sha256": "d" * 64}).encode()
            return b""

        def make(self, goal, **environment):
            calls.append(["make", goal])
            if goal == "init":
                assert (root / "terraform/providers/upcloud/ci_backend_override.tf").read_text().count('backend "local"') == 1
                assert (work / "backend/upcloud.s3.tfbackend").read_text().startswith("workspace_dir = ")
            if goal == "apply":
                recorded.add(self.environment["ENV"])
            if goal == "staging-cleanup-manifest":
                MODULE.document(work / "cleanup.json", {"owned": True})
            if goal == "staging-destroy" and fail_goal == "deploy-with-signal":
                os.kill(os.getpid(), signal.SIGTERM)
            if goal == fail_goal or (goal == "deploy" and fail_goal == "deploy-with-signal"):
                raise MODULE.DeploymentError("injected-boundary-failure")
            return b""

        def output(self, _name):
            return "192.0.2.10"

    class Keys:
        def __init__(self, *_args):
            pass
        def key(self):
            return "synthetic-enrollment"
        def revoke(self):
            calls.append(["revoke"])

    args = argparse.Namespace(profile="p0", distro="debian13", zone="fi-hel1", mode="deploy")
    if fail_goal:
        with pytest.raises(MODULE.DeploymentError):
            MODULE.execute(config(), args, work, artifact, runtime_factory=BoundaryRuntime, enrollment_factory=Keys)
    else:
        assert MODULE.execute(config(), args, work, artifact, runtime_factory=BoundaryRuntime, enrollment_factory=Keys)["status"] == "passed"
    result = json.loads((artifact / "result.json").read_bytes())
    assert (result["status"] == "passed") is (fail_goal is None)
    assert (["make", "staging-destroy"] in calls) is (fail_goal != "daemon-start")
    assert any(call[:3] == ["sudo", "systemctl", "stop"] for call in calls)
    assert ["revoke"] in calls
    if fail_goal != "daemon-start":
        assert calls.index(["make", "plan"]) < calls.index(["make", "apply"]) < calls.index(["make", "deploy"])
    variables = list((root / "terraform/providers/upcloud/environments").glob("*.tfvars"))
    assert bool(variables) is (fail_goal in {"staging-destroy", "logout"})
    assert (artifact / "recovery.tar.gz.age").exists() is bool(fail_goal)
    # The teardown marker outlives the run only while the provider teardown is still owed.
    marker = work / "teardown.json"
    assert marker.exists() is (fail_goal == "staging-destroy")
    # The local backend override stays only while a teardown still needs the run's state.
    backend_override = root / "terraform/providers/upcloud/ci_backend_override.tf"
    assert backend_override.exists() is (fail_goal == "staging-destroy")
    if fail_goal == "staging-destroy":
        calls.clear()
        fail_goal = None
        # A destroy killed mid-run leaves its override; destroy.sh would refuse to start beside it.
        override = root / "terraform/providers/upcloud/_destroy_override.tf"
        override.write_text("# Generated by scripts/destroy.sh\n")
        running = [True]

        class ResumeRuntime(BoundaryRuntime):
            def run(self, command, **kwargs):
                if list(command) == ["pgrep", "-x", "tofu"]:
                    calls.append(list(command))
                    if running[0]:
                        return b"4242\n"
                    raise MODULE.DeploymentError("ci-command-failed")
                return super().run(command, **kwargs)

        with pytest.raises(MODULE.DeploymentError, match="terraform-still-running"):
            MODULE.resume_cleanup(work.resolve(), runtime_factory=ResumeRuntime)
        assert override.exists() and marker.exists()
        running[0] = False
        calls.clear()
        resumed = MODULE.resume_cleanup(work.resolve(), runtime_factory=ResumeRuntime)
        assert resumed["status"] == "provider-cleanup-confirmed"
        assert calls == [["pgrep", "-x", "tofu"], ["make", "staging-destroy"]]
        assert not backend_override.exists()
        assert not override.exists()
        assert not marker.exists()


def test_disposable_backend_preserves_foreign_override(tmp_path, monkeypatch):
    root, work = tmp_path / "source", tmp_path / "run"
    provider = root / "terraform/providers/upcloud"
    provider.mkdir(parents=True)
    work.mkdir()
    monkeypatch.setattr(MODULE, "ROOT", root)
    monkeypatch.setenv("UPCLOUD_TOKEN", "synthetic")
    runtime = MODULE.Runtime(work)
    environment = "ci-staging-" + "a" * 16
    runtime.environment["ENV"] = environment
    override = provider / "ci_backend_override.tf"
    override.write_text("foreign\n")
    with pytest.raises(FileExistsError):
        MODULE.local_backend(runtime)
    with pytest.raises(MODULE.DeploymentError, match="owner-mismatch"):
        MODULE.local_backend(runtime, resume=True)
    with pytest.raises(MODULE.DeploymentError, match="owner-mismatch"):
        MODULE.remove_local_backend(environment)
    assert override.read_text() == "foreign\n"


def test_resume_cleanup_owes_nothing_without_a_marker_and_refuses_a_foreign_context(tmp_path):
    work = tmp_path.resolve() / "private"
    work.mkdir(mode=0o700)

    class Unused:
        def __init__(self, _work):
            raise AssertionError("no command may run")

    assert MODULE.resume_cleanup(work, runtime_factory=Unused) == {"schema_version": 1, "status": "nothing-owed"}
    for context in (
        {"environment": "prod", "alias": "vpn-prod.ci.test", "seed_manifest": str(work / "seed/manifest.json")},
        {"environment": "ci-staging-" + "a" * 16, "alias": "vpn-other.ci.test", "seed_manifest": str(work / "seed/manifest.json")},
        {"environment": "ci-staging-" + "a" * 16, "alias": "vpn-ci-staging-" + "a" * 16 + ".ci.test", "seed_manifest": "/etc/passwd"},
    ):
        (work / "teardown.json").unlink(missing_ok=True)
        MODULE.document(work / "teardown.json", context)
        with pytest.raises(MODULE.DeploymentError, match="teardown-context-invalid"):
            MODULE.resume_cleanup(work, runtime_factory=Unused)


def test_invalid_recipient_checksum_is_refused_by_real_age_before_actions(tmp_path, monkeypatch):
    monkeypatch.setenv("UPCLOUD_TOKEN", "synthetic-provider-token")
    runtime = MODULE.Runtime(tmp_path)
    with pytest.raises(MODULE.DeploymentError):
        MODULE.validate_recovery_recipient(runtime, "age1" + "a" * 58)
    assert runtime.counter == 1
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("kind", [[], ["-pq"]], ids=["x25519", "hybrid"])
def test_actual_age_recipient_accepts_recoverable_ciphertext(tmp_path, monkeypatch, kind):
    monkeypatch.setenv("UPCLOUD_TOKEN", "synthetic-provider-token")
    runtime = MODULE.Runtime(tmp_path)
    runtime.run(["age-keygen", *kind, "-o", tmp_path / "key"])
    recipient = runtime.run(["age-keygen", "-y", tmp_path / "key"]).decode().strip()
    MODULE.validate_recovery_recipient(runtime, recipient)
    ciphertext = (tmp_path / "command-3.log").read_bytes()
    plain = runtime.run(["age", "--decrypt", "-i", tmp_path / "key"], data=ciphertext)
    assert plain == b"CI recovery recipient validation\n"


@pytest.mark.native_runtime
def test_ci_generator_real_crypto_passes_secret_schema(tmp_path):
    """Exercise the installed pinned Xray, release downloads and real key tools."""
    output = tmp_path / "generated.yaml"
    environment = {**os.environ, "OUT": str(output), "SERVER_NAME": "vpn-ci.example.test",
                   "CLIENT_NAME": "ci-test", "REALITY_TARGET": "example.test:443",
                   "REALITY_SERVER_NAME": "example.test", "WATCHDOG_CANARY_URL": "https://example.test/204",
                   "PROVIDER": "upcloud", "ENV": "ci-staging-generator", "COHORTS": "ci-p0p1p2",
                   "GEODATA_GEOSITE_URL": "https://example.test/geosite.dat", "GEODATA_GEOSITE_SHA256": "a" * 64,
                   "GEODATA_GEOIP_URL": "https://example.test/geoip.dat", "GEODATA_GEOIP_SHA256": "b" * 64}
    generated = subprocess.run([str(ROOT / "scripts/ci-bootstrap-secrets.sh")], cwd=ROOT,
                               env=environment, capture_output=True, timeout=300)
    # Do not put private subprocess diagnostics or generated values in assertions.
    assert generated.returncode == 0, "real CI credential generation failed"
    assert output.stat().st_mode & 0o777 == 0o600
    checked = subprocess.run([sys.executable, str(ROOT / "scripts/validate-secrets.py"), str(output)],
                             cwd=ROOT, env=environment, capture_output=True, timeout=30)
    assert checked.returncode == 0, "generated CI credentials violate schema"
    value = yaml.safe_load(output.read_bytes())
    assert value["hysteria"]["masquerade_url"] == "https://" + environment["SERVER_NAME"] + ":8443"
    assert value["watchdog_secrets"]["reality_probe_url"] == environment["WATCHDOG_CANARY_URL"]
    # Transport preflight requires a dedicated Hysteria acceptance probe beside the device credential.
    hysteria = {client["name"]: client["password"] for client in value["hysteria"]["clients"]}
    assert set(hysteria) == {"ci-test", "runtime-acceptance-hysteria"}
    assert hysteria["ci-test"] != hysteria["runtime-acceptance-hysteria"]
    assert value["geodata"]["geosite_url"] == "https://example.test/geosite.dat"
    assert value["geodata"]["geoip_sha256"] == "b" * 64
    from template_render import render_fragment
    profile = yaml.safe_load((ROOT / "ansible/group_vars/vpn-ci-p0p1p2.yml").read_text())
    served_origin = render_fragment("ci-origin.txt", profile["public_site_canonical_url"],
                                    {"nginx_xhttp": value["nginx_xhttp"], "nginx_xhttp_public_port": 8443})
    assert served_origin == value["hysteria"]["masquerade_url"]
    from transport_semantics import EGRESS_CREDENTIALS, egress_errors
    internal = value["transport_egress_secrets"]
    assert set(internal) == set(EGRESS_CREDENTIALS)
    assert len(set(internal.values())) == len(EGRESS_CREDENTIALS)
    assert not egress_errors(internal, profile["vpn"], required=True)
    assert all(secret.encode() not in generated.stdout + generated.stderr for secret in internal.values())
    registry = value["client_registry"]["ci-test"]
    assert registry["hosts"] == ["upcloud:ci-staging-generator"]
    assert registry["cohorts"] == ["ci-p0p1p2"]
    public = subprocess.run(["wg", "pubkey"], input=registry["awg_private_key"].encode(), capture_output=True, timeout=10)
    assert public.returncode == 0
    assert public.stdout.decode().strip() == value["amneziawg_secrets"]["instances"][0]["peers"][0]["public_key"]


def test_bootstrap_publishes_current_ownership_documents(tmp_path, monkeypatch):
    from types import SimpleNamespace

    pin = tmp_path / "seed-known-hosts"
    pin.write_text("192.0.2.10 ssh-ed25519 synthetic-key\n")
    monkeypatch.setattr(MODULE, "trusted_wait", lambda *args: None)
    calls = []
    def make(goal, **fields):
        if goal == "bootstrap-tailnet":
            prepared = json.loads(Path(fields["TAILNET_BOOTSTRAP_CONFIG"]).read_text())
            MODULE.document(Path(prepared["output"]), {"contexts": []})
        elif goal == "migrate-ssh-ownership":
            calls.append(json.loads(Path(fields["SSH_OWNERSHIP_CONFIG"]).read_text()))
    runtime = SimpleNamespace(work=tmp_path, environment={"ENV": "ci-staging-test"}, make=make)
    seed = {"known_hosts_path": str(pin), "host_public_key_sha256": "c" * 64}
    MODULE.bootstrap(runtime, config(), SimpleNamespace(key=lambda: "synthetic-enrollment"),
                     seed, ("a" * 40, "b" * 64), "vpn-test", "192.0.2.10", ["100.64.0.1/32"], "192.0.2.20/32")
    assert len(calls) == 2
    assert [entry["mode"] for entry in calls] == ["check", "deploy"]
    assert all(entry["schema_version"] == 3 and entry["intent"] == "ownership"
               and entry["inventory_section"] == "vpn" for entry in calls)


@pytest.mark.parametrize("profile", ["vpn-device-full-staging.yml", "vpn-split-hop-ingress-staging.yml",
                                     "vpn-split-hop-family-egress-staging.yml", "vpn-split-hop-ingress-live.yml",
                                     "vpn-split-hop-family-egress-live.yml", "vpn-p2-udp-staging.yml",
                                     "vpn-device-full-warp-staging.yml"])
@pytest.mark.parametrize("port,expected", [(8443, "https://vpn-ci-staging-x.ci.test:8443"),
                                           (443, "https://vpn-ci-staging-x.ci.test")])
def test_disposable_staging_profiles_serve_the_generated_masquerade_origin(profile, port, expected):
    # Regression: without it the first staging deploy refused on public_site_canonical_url.
    from template_render import render_fragment
    value = yaml.safe_load((ROOT / "ansible/group_vars" / profile).read_text())["public_site_canonical_url"]
    rendered = render_fragment("staging-origin.txt", value, {"nginx_xhttp": {"server_name": "vpn-ci-staging-x.ci.test"},
                                                              "nginx_xhttp_public_port": port})
    assert rendered == expected


@pytest.mark.parametrize("pins", [
    {"GEODATA_GEOSITE_URL": "https://example.test/geosite.dat"},
    {"GEODATA_GEOSITE_URL": "http://example.test/geosite.dat", "GEODATA_GEOIP_URL": "https://example.test/geoip.dat",
     "GEODATA_GEOSITE_SHA256": "a" * 64, "GEODATA_GEOIP_SHA256": "b" * 64},
    {"GEODATA_GEOSITE_URL": "https://example.test/geosite.dat", "GEODATA_GEOIP_URL": "https://example.test/geoip.dat",
     "GEODATA_GEOSITE_SHA256": "A" * 64, "GEODATA_GEOIP_SHA256": "b" * 64},
])
def test_ci_generator_refuses_partial_or_unsafe_geodata_pins_before_any_work(tmp_path, pins):
    output = tmp_path / "generated.yaml"
    environment = {**os.environ, "OUT": str(output), "SERVER_NAME": "vpn-ci.example.test",
                   "REALITY_TARGET": "example.test:443", "REALITY_SERVER_NAME": "example.test", **pins}
    result = subprocess.run([str(ROOT / "scripts/ci-bootstrap-secrets.sh")], cwd=ROOT, env=environment,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 2
    assert "geodata pins need both https URLs and both sha256 values" in result.stderr
    assert not output.exists()


def test_unreadable_state_is_not_reported_as_unprovisioned(tmp_path, monkeypatch):
    def pull(*_args, **_kwargs):
        raise MODULE.tofu_state.StateError("state-pull-failed")
    monkeypatch.setattr(MODULE.tofu_state, "pull", pull)
    runtime = argparse.Namespace(environment={}, work=tmp_path)
    with pytest.raises(MODULE.DeploymentError, match="provider-state-unreadable"):
        MODULE.provider_teardown(runtime, tmp_path, "ci-staging-0123456789abcdef", "alias", "seed.json", [])
