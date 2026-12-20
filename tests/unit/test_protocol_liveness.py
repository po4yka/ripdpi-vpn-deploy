"""Behavior tests for the protocol-liveness operator interface."""

from __future__ import annotations

from contextlib import suppress
import json
import os
import runpy
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "protocol-liveness.py"
SCHEMA = REPO_ROOT / "contract" / "protocol-liveness.schema.json"
PROFILES = ["p0-reality", "p1-xhttp", "p2-hysteria2", "p2-amneziawg"]


def _static_target(applied_at: int | None = None) -> dict:
    return {
        "inventory_alias": "vpn-p2-fixture",
        "public_service_address_sha256": "e" * 64,
        "deployable_digest": "f" * 64,
        "applied_at": 1_700_000_000 if applied_at is None else applied_at,
    }


def _target_identity(applied_at: int | None = None) -> dict:
    return {
        **_static_target(applied_at),
        "required_profiles": sorted(PROFILES),
        "source_revision": "b" * 40,
        "runner_sha256": "c" * 64,
        "public_profile_digest": "d" * 64,
    }


@pytest.fixture(autouse=True)
def scripts_import_path(monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))


def _report(sentinel: str, verdicts: dict[str, str], *, control: str = "ok", age: int = 0) -> dict:
    return {
        "schema_version": 2,
        "sentinel": sentinel,
        "observed_at": int(time.time()) - age,
        "control": {"verdict": control, "duration_ms": 20},
        "profiles": [
            {
                "profile": profile,
                "verdict": verdict,
                "duration_ms": 40,
                "payload_transport": "tcp-https",
                "target_address_family": "dualstack" if profile == "p2-amneziawg" else "unknown",
                "dns_through_tunnel": verdict in {"ok", "throttled"},
                "authenticated_handshake": verdict in {"ok", "throttled"},
                **({"fresh_handshake": True, "family_results": {
                    family: {"verdict": verdict, "duration_ms": 40, "payload_transport": "tcp-https"}
                    for family in ("ipv4", "ipv6")}} if profile == "p2-amneziawg" and verdict in {"ok", "throttled"} else {}),
                **(
                    {"variants": [{"variant": 1, "verdict": verdict, "duration_ms": 40}]}
                    if profile != "p2-amneziawg"
                    else {}
                ),
            }
            for profile, verdict in verdicts.items()
        ],
        "runtime": {"sing_box": "1.14.0", "awg": "1.0.0", "xray": "26.10.31", "awg_toolchain": "a" * 64},
        "provenance": {"controller_revision": "b" * 40, "runner_sha256": "c" * 64,
                       "client_generation_id": "7f574d16-931e-42b4-a940-853b92f53a14",
                       "public_profile_digest": "d" * 64, "vantage": "external"},
        "target_identity": _target_identity(),
    }


def _config(tmp_path: Path, *, quorum: int = 2, awg_ipv6: str | None = None) -> Path:
    path = tmp_path / "liveness.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 2,
                "probe_url": "https://www.gstatic.com/__throttle_probe",
                "expected_status": 200,
                "probe_timeout_seconds": 15,
                "degraded_after_ms": 3000,
                "stale_after_seconds": 120,
                "failure_threshold": 3,
                "otp_ttl_seconds": 3600,
                "expected_runtime": {"sing_box": "1.14.0", "awg": "1.0.0", "xray": "26.10.31", "awg_toolchain": "a" * 64},
                "policies": [
                    {
                        "id": "fullstack",
                        "required_profiles": PROFILES,
                        "min_failed_vantages": quorum,
                        **({"awg_ipv6": awg_ipv6} if awg_ipv6 else {}),
                    }
                ],
                "sentinels": [
                    {"id": "tls-freeze-a", "ssh_target": "sentinel-a", "policy": "fullstack", "vantage": "external", "target": _static_target(), "awg_target": {"provider": "vultr", "environment": "test", "instance": "awg0"}},
                    {"id": "udp-filtered-b", "ssh_target": "sentinel-b", "policy": "fullstack", "vantage": "external", "target": _static_target(), "awg_target": {"provider": "vultr", "environment": "test", "instance": "awg0"}},
                ],
            },
            sort_keys=False,
        )
    )
    return path


def _fake_ssh(tmp_path: Path, reports: dict[str, dict | str]) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    reports_path = tmp_path / "reports.json"
    reports_path.write_text(json.dumps(reports))
    ssh = bin_dir / "ssh"
    ssh.write_text(
        """#!/usr/bin/env python3
import json, pathlib, sys, time
reports = json.loads((pathlib.Path(__file__).parent.parent / 'reports.json').read_text())
target = next((arg for arg in sys.argv[1:] if arg in reports), '')
value = reports.get(target)
if isinstance(value, dict) and 'payload' in value:
    time.sleep(value.get('delay_seconds', 0))
    value = value['payload']
if isinstance(value, str):
    print(value)
    raise SystemExit(0)
if value is None:
    print('unreachable', file=sys.stderr)
    raise SystemExit(255)
print(json.dumps(value))
"""
    )
    ssh.chmod(ssh.stat().st_mode | stat.S_IXUSR)
    return bin_dir


def _run(
    tmp_path: Path,
    config: Path,
    reports: dict[str, dict | str],
    *extra: str,
    evaluated_at: int | None = None,
) -> subprocess.CompletedProcess[str]:
    bin_dir = _fake_ssh(tmp_path, reports)
    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    if evaluated_at is not None:
        env["PROTOCOL_LIVENESS_EVALUATED_AT"] = str(evaluated_at)
    return subprocess.run(
        ["python3", str(SCRIPT), "--config", str(config), *extra],
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


def _all(verdict: str) -> dict[str, str]:
    return dict.fromkeys(PROFILES, verdict)


def test_schema_accepts_the_documented_configuration(tmp_path: Path) -> None:
    import jsonschema

    schema = json.loads(SCHEMA.read_text())
    config = yaml.safe_load(_config(tmp_path).read_text())
    jsonschema.Draft202012Validator(schema).validate(config)
    module = runpy.run_path(str(SCRIPT))
    assert module["remote_probe_deadline"](config, config["sentinels"][0]) == 335


def test_collector_deadline_matches_engine_without_summing_parallel_vantages(tmp_path):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    config["probe_timeout_seconds"] = 60
    for sentinel in config["sentinels"]:
        deadline = module["remote_probe_deadline"](config, sentinel)
        assert module["probe_deadline"](60, config["policies"][0]["required_profiles"]) < deadline == 560


def test_schema_requires_transport_and_host_key_alias_together(tmp_path: Path) -> None:
    import jsonschema

    schema = json.loads(SCHEMA.read_text())
    config = yaml.safe_load(_config(tmp_path).read_text())
    config["sentinels"][0]["ssh_transport_host"] = "sentinel-direct"

    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate(config)


@pytest.mark.parametrize("missing", ["xray", "awg_toolchain", "awg_target", "vantage"])
def test_fullstack_configuration_requires_explicit_runtime_and_target_binding(tmp_path, missing):
    config_path = _config(tmp_path)
    config = yaml.safe_load(config_path.read_text())
    config["expected_runtime"].update({"xray": "26.10.31", "awg_toolchain": "a" * 64})
    for sentinel in config["sentinels"]:
        sentinel.update({"vantage": "external", "awg_target": {"provider": "vultr", "environment": "test", "instance": "awg0"}})
    if missing in config["expected_runtime"]:
        del config["expected_runtime"][missing]
    else:
        del config["sentinels"][0][missing]
    config_path.write_text(yaml.safe_dump(config))
    module = runpy.run_path(str(SCRIPT))
    with pytest.raises(module["ConfigError"], match=missing):
        module["load_config"](config_path)


@pytest.mark.parametrize("url", ["https://192.0.2.1/check", "https://example.test:8443/check", "https://user:password@example.test/check", "https://[::1]/check",
                                "https://exam\tple.test/check", "https://example.test/check\n", "https://example.test/check path"])
def test_awg_policy_rejects_unsupported_probe_url_contract(tmp_path, url):
    path = _config(tmp_path)
    config = yaml.safe_load(path.read_text())
    config["probe_url"] = url
    path.write_text(yaml.safe_dump(config))
    module = runpy.run_path(str(SCRIPT))
    assert any("dual-stack HTTPS hostname on port 443" in e for e in module["semantic_errors"](config))


@pytest.mark.parametrize("direct", [False, True])
def test_pull_report_uses_direct_transport_with_pinned_host_identity(monkeypatch, direct) -> None:
    module = runpy.run_path(str(SCRIPT))
    captured: list[str] = []
    monkeypatch.setattr(os, "environ", {"PATH": "/usr/bin:/bin", "HOME": "/fixture/home",
                                     "SSH_AUTH_SOCK": "/fixture/agent", "PROVIDER_TOKEN": "DO_NOT_LEAK_ENV_TOKEN"})

    def fake_run(command: list[str], **kwargs: object) -> bytes:
        captured.extend(command)
        assert kwargs["timeout"] == 30
        assert kwargs["limit"] == 65536
        assert set(kwargs["environment"]) <= {"PATH", "HOME", "SSH_AUTH_SOCK", "LANG", "LC_ALL"}
        assert "DO_NOT_LEAK_ENV_TOKEN" not in str(kwargs["environment"])
        return b"{}\n"

    monkeypatch.setitem(module["pull_report"].__globals__, "bounded_command", fake_run)
    def legacy_run(command, **_kwargs):
        captured.extend(command)
        return subprocess.CompletedProcess(command, 0, stdout="{}\n", stderr="")
    monkeypatch.setattr(subprocess, "run", legacy_run)
    sentinel = {
        "id": "tls-freeze-a",
        "ssh_target": "sentinel-a",
        "policy": "fullstack",
    }
    if direct:
        sentinel.update(ssh_transport_host="sentinel-direct", ssh_host_key_alias="sentinel-a")

    sentinel_id, raw, error = module["pull_report"](sentinel, 10, 30)

    assert (sentinel_id, raw, error) == ("tls-freeze-a", "{}", "")
    for option in (
        "ProxyCommand=none",
        "ProxyJump=none",
        "ControlMaster=no",
        "ControlPath=none",
        "ControlPersist=no",
        "GlobalKnownHostsFile=/dev/null", "KnownHostsCommand=none",
        "ClearAllForwardings=yes", "ForwardAgent=no", "ForwardX11=no",
        "PermitLocalCommand=no", "RemoteCommand=none", "RequestTTY=no",
        "PasswordAuthentication=no", "KbdInteractiveAuthentication=no", "GSSAPIAuthentication=no",
        "PreferredAuthentications=publickey",
    ):
        assert option in captured
    assert "StrictHostKeyChecking=yes" in captured
    assert "-F" not in captured
    assert captured[captured.index("sentinel-a") - 1] == "--"
    if direct:
        assert "HostName=sentinel-direct" in captured
        assert "HostKeyAlias=sentinel-a" in captured


def test_pull_report_uses_bound_colima_executor_without_host_ssh(monkeypatch) -> None:
    module = runpy.run_path(str(SCRIPT))
    captured = []

    def fake_run(command, **_kwargs):
        captured.extend(command)
        return b"{}\n"

    monkeypatch.setitem(module["pull_report"].__globals__, "bounded_command", fake_run)
    sentinel = {"id": "tls-freeze-a", "ssh_target": "must-not-be-used",
                "policy": "fullstack", "vantage": "external"}
    assert module["pull_report"](sentinel, 10, 30, {"profile": "vpn-liveness-one-shot"}) == (
        "tls-freeze-a", "{}", "")
    assert captured[:4] == ["colima", "ssh", "--profile", "vpn-liveness-one-shot"]
    assert "must-not-be-used" not in captured
    assert captured[-3:] == ["/bin/sh", "-c", "sudo -n /usr/local/sbin/vpn-protocol-liveness"]


@pytest.mark.parametrize("required,keys", [(["p0-reality"], {"xray"}),
    (["p2-hysteria2"], {"sing_box"}), (["p1-xhttp"], {"xray"}),
    (["p2-amneziawg"], {"awg", "awg_toolchain"})])
def test_report_runtime_is_scoped_to_its_sentinel_policy(tmp_path, required, keys):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    config["policies"][0]["required_profiles"] = required
    report = _report("tls-freeze-a", dict.fromkeys(required, "ok"))
    report["target_identity"]["required_profiles"] = sorted(required)
    report["runtime"] = {key: value for key, value in report["runtime"].items() if key in keys}
    valid, error = module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    assert valid == report and error == ""
    report["runtime"].pop(next(iter(keys)))
    valid, error = module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    assert valid is None and "runtime mismatch" in error


@pytest.mark.parametrize("profile,key,pin", [("p0-reality", "xray", "26.10.31"), ("p1-xhttp", "xray", "26.10.31")])
def test_configuration_only_needs_pins_for_assigned_profiles(tmp_path, profile, key, pin):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    config["policies"][0]["required_profiles"] = [profile]
    config["expected_runtime"] = {key: pin}
    assert module["validate_config"](config) == config
    config["expected_runtime"] = {"awg": "1.0.0"}
    with pytest.raises(module["ConfigError"], match="expected_runtime." + key):
        module["validate_config"](config)


def test_invalid_configuration_diagnostic_does_not_echo_values(tmp_path):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    config["sentinels"][0]["ssh_target"] = "DO_NOT_LEAK_CONFIG_TOKEN invalid"
    with pytest.raises(module["ConfigError"]) as failure:
        module["validate_config"](config)
    assert "DO_NOT_LEAK_CONFIG_TOKEN" not in str(failure.value)
    assert "sentinels.0.ssh_target" in str(failure.value)
    assert "pattern" in str(failure.value)


@pytest.mark.parametrize("field,value", [("schema_version", True), ("observed_at", True),
    ("observed_at", "future"), ("control", ["secret-marker"]), ("control", {"verdict": []}),
    ("runtime", ["secret-marker"]), ("profiles", {"secret-marker": "ok"}),
    ("profiles", [None]), ("profiles", [{"profile": [], "verdict": "ok"}]),
    ("profiles", [{"profile": "p0-reality", "verdict": []}])])
def test_malformed_report_is_categorical_not_an_exception(tmp_path, field, value):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("ok"))
    report[field] = int(time.time()) + 1 if value == "future" else value
    valid, error = module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    assert valid is None and error
    assert "secret-marker" not in error


@pytest.mark.parametrize("field,value", [("controller_revision", "z" * 40),
    ("runner_sha256", "secret-marker"), ("client_generation_id", "not-uuid"),
    ("public_profile_digest", []), ("vantage", "filtered"), ("vantage", ["external"]),
    ("secret", "secret-marker"), ("all", None), ("all", []), ("all", {})])
def test_report_requires_strict_public_provenance(tmp_path, field, value):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("ok"))
    if field == "all":
        report["provenance"] = value
    else:
        report["provenance"][field] = value
    valid, error = module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    assert valid is None and "provenance" in error
    assert "secret-marker" not in error


@pytest.mark.parametrize("mutation", ["declared", "source", "profiles", "pre-apply"])
def test_report_target_identity_is_exact_and_post_apply(tmp_path, mutation):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("ok"))
    if mutation == "declared":
        report["target_identity"]["deployable_digest"] = "0" * 64
    elif mutation == "source":
        report["target_identity"]["source_revision"] = "0" * 40
    elif mutation == "profiles":
        report["target_identity"]["required_profiles"] = ["p0-reality"]
    else:
        applied = report["observed_at"] + 1
        report["target_identity"]["applied_at"] = applied
        config["sentinels"][0]["target"]["applied_at"] = applied

    valid, error = module["validate_report"](
        json.dumps(report), config["sentinels"][0], config, int(time.time()))

    assert valid is None and "target identity" in error


@pytest.mark.parametrize("variants,verdict", [(["blocked", "blocked"], "blocked"),
    (["blocked", "ok"], "ok"), (["error", "throttled"], "throttled"),
    (["blocked", "error"], "error"), (["unknown", "blocked"], "unknown"),
    (["blocked", "stalled"], "stalled"), (["reset", "blocked"], "reset"), (["stalled", "ok"], "ok")])
def test_profile_verdict_must_match_runner_variant_semantics(tmp_path, variants, verdict):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("ok"))
    profile = report["profiles"][0]
    profile["verdict"] = verdict
    profile["variants"] = [{"variant": i, "verdict": v} for i, v in enumerate(variants, 1)]
    validate = lambda: module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    assert validate() == (report, "")
    profile["verdict"] = "blocked" if verdict == "ok" else "ok"
    assert validate()[0] is None
    profile["verdict"] = verdict
    profile["variants"][0]["variant"] = True
    assert validate()[0] is None


def test_aggregate_whitelists_public_identity_without_claiming_server_source(tmp_path):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("ok"))
    report["secret"] = "secret-marker"
    report["runtime"]["secret"] = "secret-marker"
    report["provenance"]["secret"] = "secret-marker"
    report["profiles"][0]["secret"] = "secret-marker"
    report["profiles"][0]["variants"][0]["secret"] = "secret-marker"
    payload = module["aggregate"](config, {"tls-freeze-a": report}, [])
    item = payload["evidence"][0]
    assert item["provenance"] == {k: v for k, v in report["provenance"].items() if k != "secret"}
    assert item["runtime"] == {k: v for k, v in report["runtime"].items() if k != "secret"}
    assert item["target_identity"] == report["target_identity"]
    assert item["observed_at"] == report["observed_at"]
    assert item["profile_observations"]["p2-amneziawg"] == {
        "payload_transport": "tcp-https", "target_address_family": "dualstack", "dns_through_tunnel": True,
        "authenticated_handshake": True, "fresh_handshake": True}
    assert item["profile_observations"]["p1-xhttp"] == {
        "payload_transport": "tcp-https", "target_address_family": "unknown",
        "dns_through_tunnel": True, "authenticated_handshake": True}
    assert item["profile_durations_ms"] == {name: 40 for name in item["profiles"]}
    assert payload["expected_probes"] == {
        "tls-freeze-a": {"policy": "fullstack", "profiles": sorted(PROFILES)},
        "udp-filtered-b": {"policy": "fullstack", "profiles": sorted(PROFILES)},
    }
    assert "secret-marker" not in json.dumps(payload)


def test_aggregate_omits_missing_or_invalid_probe_durations(tmp_path):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("ok"))
    report["profiles"][0]["duration_ms"] = None
    report["profiles"][1]["duration_ms"] = -1
    payload = module["aggregate"](config, {"tls-freeze-a": report}, [])
    durations = payload["evidence"][0]["profile_durations_ms"]
    assert report["profiles"][0]["profile"] not in durations
    assert report["profiles"][1]["profile"] not in durations
    assert set(durations.values()) == {40}


@pytest.mark.parametrize("field,value", [("fresh_handshake", None), ("fresh_handshake", False),
    ("fresh_handshake", 1), ("target_address_family", "ipv6"), ("target_address_family", "unknown"),
    ("payload_transport", "udp"), ("payload_transport", ["tcp-https"])])
def test_awg_success_requires_exact_observed_transport_and_handshake(tmp_path, field, value):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("ok"))
    report["profiles"][-1][field] = value
    valid, error = module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    assert valid is None and error


def test_remote_json_resource_errors_are_categorical(tmp_path):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    depth = 10000
    for raw in ('{"number":' + '1' * 5000 + '}', '[' * depth + ']' * depth):
        valid, error = module["validate_report"](raw, config["sentinels"][0], config, int(time.time()))
        assert valid is None and "malformed report" in error


def test_runtime_error_report_does_not_invent_unobserved_transport(tmp_path):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("error"))
    report["profiles"] = [{"profile": name, "verdict": "error", "dns_through_tunnel": False,
                           "authenticated_handshake": False} for name in PROFILES]
    valid, error = module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    assert valid == report and error == ""
    payload = module["aggregate"](config, {"tls-freeze-a": report}, [])
    assert payload["decision"] == "unknown"
    assert all(observed == {"payload_transport": "unknown", "target_address_family": "unknown",
                            "dns_through_tunnel": False, "authenticated_handshake": False}
               for observed in payload["evidence"][0]["profile_observations"].values())


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_pull_report_bounds_output_and_redacts_stderr(tmp_path, monkeypatch, stream):
    module = runpy.run_path(str(SCRIPT))
    executable = tmp_path / "ssh"
    executable.write_text(f"#!/usr/bin/env python3\nimport sys\nsys.{stream}.write('secret-marker' * 7000)\n")
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    sid, raw, error = module["pull_report"]({"id": "probe", "ssh_target": "alias"}, 1, 2)
    assert sid == "probe" and raw == "" and error
    assert "secret-marker" not in error


@pytest.mark.parametrize("interruption", [None, signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT])
def test_collector_reclaims_probe_sessions_and_quiet_children(tmp_path, interruption):
    config = _config(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    ssh = bin_dir / "ssh"
    reports = {"sentinel-a": _report("tls-freeze-a", _all("ok")),
               "sentinel-b": _report("udp-filtered-b", _all("ok"))}
    (tmp_path / "reports.json").write_text(json.dumps(reports))
    ssh.write_text(
        "#!/usr/bin/env python3\nimport json,os,pathlib,signal,subprocess,sys,time\n"
        "root=pathlib.Path(__file__).parent.parent\n"
        "reports=json.loads((root/'reports.json').read_text())\n"
        "target=next(arg for arg in sys.argv if arg in reports)\n"
        "child=subprocess.Popen([sys.executable,'-c',"
        "'import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(60)'],"
        "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
        "marker=root/(target+'.json');pending=marker.with_suffix('.pending')\n"
        "pending.write_text(json.dumps([os.getpid(),os.getpgrp(),child.pid]));pending.replace(marker)\n"
        + ("while True:time.sleep(1)\n" if interruption else "print(json.dumps(reports[target]))\n")
    )
    ssh.chmod(0o700)
    env = {**os.environ, "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}
    process = subprocess.Popen([sys.executable, str(SCRIPT), "--config", str(config)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               env=env, start_new_session=True)
    records = []
    try:
        deadline = time.monotonic() + 15
        markers = [tmp_path / (target + ".json") for target in reports]
        while not all(path.exists() for path in markers) and time.monotonic() < deadline:
            assert process.poll() is None, "collector exited before both probes started"
            time.sleep(.01)
        assert all(path.exists() for path in markers)
        records = [json.loads(path.read_text()) for path in markers]
        assert all(group != process.pid for _, group, _ in records)
        if interruption:
            process.send_signal(interruption)
        stdout, stderr = process.communicate(timeout=10)
        if interruption:
            assert process.returncode == 128 + interruption
            assert stdout == "" and "Traceback" not in stderr
        else:
            assert process.returncode == 0, stderr
            assert json.loads(stdout)["decision"] == "healthy"
        for parent, _, child in records:
            for pid in (parent, child):
                state = subprocess.run(["ps", "-p", str(pid), "-o", "stat="],
                                       capture_output=True, text=True, check=False).stdout.strip()
                assert not state or state.startswith("Z"), "probe process escaped collector cleanup"
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        for _, group, _ in records:
            with suppress(ProcessLookupError):
                os.killpg(group, signal.SIGKILL)
        process.stdout.close()
        process.stderr.close()


@pytest.mark.parametrize("persistent", [False, True])
def test_cancel_after_collection_does_not_publish_or_update_state(tmp_path, monkeypatch, capsys, persistent):
    import bootstrap_readiness as readiness

    config = _config(tmp_path)
    state_dir = tmp_path / "state"
    if persistent:
        state_dir.mkdir()
        (state_dir / "state.json").write_text("{}\n")
        (state_dir / "last-evidence.json").write_text("{}\n")
    module = runpy.run_path(str(SCRIPT))
    reports = {"sentinel-a": _report("tls-freeze-a", _all("ok")),
               "sentinel-b": _report("udp-filtered-b", _all("ok"))}

    def fake_probe(command, **_kwargs):
        return json.dumps(reports[next(value for value in command if value in reports)]).encode()

    aggregate = module["aggregate"]

    def interrupt_after_collection(*args):
        payload = aggregate(*args)
        assert payload["decision"] == "healthy"
        os.kill(os.getpid(), signal.SIGTERM)
        return payload

    monkeypatch.setitem(module["main"].__globals__, "bounded_command", fake_probe)
    monkeypatch.setitem(module["main"].__globals__, "aggregate", interrupt_after_collection)
    argv = [str(SCRIPT), "--config", str(config)]
    if persistent:
        argv += ["--state-dir", str(state_dir)]
    monkeypatch.setattr(sys, "argv", argv)
    try:
        with pytest.raises(SystemExit) as error, readiness.cancellation():
            module["main"]()
        assert error.value.code == 128 + signal.SIGTERM
        assert capsys.readouterr().out == ""
        if persistent:
            assert (state_dir / "state.json").read_text() == "{}\n"
            assert (state_dir / "last-evidence.json").read_text() == "{}\n"
        else:
            assert not state_dir.exists()
    finally:
        with readiness.cancellation():
            pass


@pytest.mark.parametrize(
    ("reports", "decision"),
    [
        (
            {
                "sentinel-a": _report("tls-freeze-a", _all("ok")),
                "sentinel-b": _report("udp-filtered-b", _all("ok")),
            },
            "healthy",
        ),
        (
            {
                "sentinel-a": _report("tls-freeze-a", {**_all("ok"), "p0-reality": "blocked"}),
                "sentinel-b": _report("udp-filtered-b", _all("ok")),
            },
            "degraded",
        ),
        (
            {
                "sentinel-a": _report("tls-freeze-a", _all("blocked")),
                "sentinel-b": _report("udp-filtered-b", _all("blocked")),
            },
            "rotation_candidate",
        ),
        (
            {
                "sentinel-a": _report("tls-freeze-a", _all("stalled")),
                "sentinel-b": _report("udp-filtered-b", _all("reset")),
            },
            "rotation_candidate",
        ),
        (
            {
                "sentinel-a": _report("tls-freeze-a", _all("blocked"), control="stalled"),
                "sentinel-b": _report("udp-filtered-b", _all("stalled"), control="stalled"),
            },
            "unknown",
        ),
        (
            {
                "sentinel-a": _report("tls-freeze-a", {**_all("ok"), "p0-reality": "stalled"}),
                "sentinel-b": _report("udp-filtered-b", _all("ok")),
            },
            "degraded",
        ),
        (
            {
                "sentinel-a": _report("tls-freeze-a", _all("blocked"), control="unknown"),
                "sentinel-b": _report("udp-filtered-b", _all("blocked")),
            },
            "unknown",
        ),
        (
            {
                "sentinel-a": _report("tls-freeze-a", _all("error")),
                "sentinel-b": _report("udp-filtered-b", _all("blocked")),
            },
            "unknown",
        ),
    ],
)
def test_evaluator_returns_the_expected_decision(
    tmp_path: Path, reports: dict[str, dict], decision: str
) -> None:
    for report in reports.values():
        report["observed_at"] = int(time.time())
    result = _run(tmp_path, _config(tmp_path), reports)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["decision"] == decision


def test_collector_budget_covers_probe_stages_and_preserves_degraded(tmp_path: Path) -> None:
    config = yaml.safe_load(_config(tmp_path).read_text())
    config["probe_timeout_seconds"] = 1
    config_path = tmp_path / "short-timeout.yaml"
    config_path.write_text(yaml.safe_dump(config))
    reports = {
        "sentinel-a": {
            "delay_seconds": 7,
            "payload": _report("tls-freeze-a", {**_all("ok"), "p0-reality": "throttled"}),
        },
        "sentinel-b": {"delay_seconds": 7, "payload": _report("udp-filtered-b", _all("ok"))},
    }

    result = _run(tmp_path, config_path, reports)

    assert result.returncode == 0
    assert json.loads(result.stdout)["decision"] == "degraded"


def test_one_fully_blocked_vantage_is_below_quorum(tmp_path: Path) -> None:
    reports = {
        "sentinel-a": _report("tls-freeze-a", _all("blocked")),
        "sentinel-b": _report("udp-filtered-b", _all("ok")),
    }

    result = _run(tmp_path, _config(tmp_path), reports)

    payload = json.loads(result.stdout)
    assert payload["decision"] == "degraded"
    assert payload["candidate_policies"] == []
    assert payload["failed_vantages"] == {"fullstack": 1}


def test_policy_defaults_to_two_failed_vantages(tmp_path: Path) -> None:
    config = yaml.safe_load(_config(tmp_path).read_text())
    del config["policies"][0]["min_failed_vantages"]
    path = tmp_path / "default-quorum.yaml"
    path.write_text(yaml.safe_dump(config))
    reports = {
        "sentinel-a": _report("tls-freeze-a", _all("blocked")),
        "sentinel-b": _report("udp-filtered-b", _all("blocked")),
    }

    result = _run(tmp_path, path, reports)

    assert json.loads(result.stdout)["decision"] == "rotation_candidate"


def test_stale_and_malformed_reports_never_create_a_candidate(tmp_path: Path) -> None:
    reports = {
        "sentinel-a": _report("tls-freeze-a", _all("blocked"), age=121),
        "sentinel-b": "not-json",
    }

    result = _run(tmp_path, _config(tmp_path), reports)

    payload = json.loads(result.stdout)
    assert payload["decision"] == "unknown"
    assert len(payload["monitoring_errors"]) == 2


def test_missing_required_profile_never_counts_toward_quorum(tmp_path: Path) -> None:
    incomplete = _all("blocked")
    incomplete.pop("p2-amneziawg")
    reports = {
        "sentinel-a": _report("tls-freeze-a", incomplete),
        "sentinel-b": _report("udp-filtered-b", _all("blocked")),
    }

    result = _run(tmp_path, _config(tmp_path), reports)

    assert json.loads(result.stdout)["decision"] == "unknown"


def test_configuration_rejects_duplicate_ids_and_impossible_quorum(tmp_path: Path) -> None:
    config = yaml.safe_load(_config(tmp_path).read_text())
    config["sentinels"][1]["id"] = config["sentinels"][0]["id"]
    config["policies"][0]["min_failed_vantages"] = 3
    path = tmp_path / "invalid.yaml"
    path.write_text(yaml.safe_dump(config))

    result = _run(tmp_path, path, {})

    assert result.returncode == 2
    assert "duplicate sentinel id" in result.stderr
    assert "exceeds assigned sentinels" in result.stderr


def test_recorded_candidate_streak_resets_on_recovery(tmp_path: Path) -> None:
    config = _config(tmp_path)
    state_dir = tmp_path / "state"
    blocked = {
        "sentinel-a": _report("tls-freeze-a", _all("blocked")),
        "sentinel-b": _report("udp-filtered-b", _all("blocked")),
    }
    healthy = {
        "sentinel-a": _report("tls-freeze-a", _all("ok")),
        "sentinel-b": _report("udp-filtered-b", _all("ok")),
    }

    base = int(time.time())
    for index, expected in enumerate((1, 2, 3)):
        result = _run(
            tmp_path,
            config,
            blocked,
            "--state-dir",
            str(state_dir),
            evaluated_at=base + index * 120,
        )
        payload = json.loads(result.stdout)
        assert payload["schema_version"] == 2
        assert payload["candidate_streak"] == expected

    recovered = _run(tmp_path, config, healthy, "--state-dir", str(state_dir))

    assert json.loads(recovered.stdout)["candidate_streak"] == 0
    assert json.loads((state_dir / "decision-state.json").read_text())["schema_version"] == 1
    assert stat.S_IMODE((state_dir / "decision-state.json").stat().st_mode) == 0o600


def test_duplicate_evaluation_in_the_same_interval_does_not_advance_streak(tmp_path: Path) -> None:
    config = _config(tmp_path)
    state_dir = tmp_path / "state"
    blocked = {
        "sentinel-a": _report("tls-freeze-a", _all("blocked")),
        "sentinel-b": _report("udp-filtered-b", _all("blocked")),
    }
    slot_time = int(time.time())

    first = _run(tmp_path, config, blocked, "--state-dir", str(state_dir), evaluated_at=slot_time)
    duplicate = _run(tmp_path, config, blocked, "--state-dir", str(state_dir), evaluated_at=slot_time + 1)

    assert json.loads(first.stdout)["candidate_streak"] == 1
    assert json.loads(duplicate.stdout)["candidate_streak"] == 1


def test_crossing_a_wall_clock_boundary_early_does_not_advance_streak(tmp_path: Path) -> None:
    config = _config(tmp_path)
    state_dir = tmp_path / "state"
    blocked = {
        "sentinel-a": _report("tls-freeze-a", _all("blocked")),
        "sentinel-b": _report("udp-filtered-b", _all("blocked")),
    }
    first_at = 119

    first = _run(tmp_path, config, blocked, "--state-dir", str(state_dir), evaluated_at=first_at)
    too_soon = _run(tmp_path, config, blocked, "--state-dir", str(state_dir), evaluated_at=121)
    next_interval = _run(tmp_path, config, blocked, "--state-dir", str(state_dir), evaluated_at=239)

    assert json.loads(first.stdout)["candidate_streak"] == 1
    assert json.loads(too_soon.stdout)["candidate_streak"] == 1
    assert json.loads(next_interval.stdout)["candidate_streak"] == 2


def test_unknown_profile_in_report_is_monitoring_error(tmp_path: Path) -> None:
    invalid = _report("tls-freeze-a", _all("blocked"))
    invalid["profiles"].append({"profile": "p9-unknown", "verdict": "blocked"})
    reports = {
        "sentinel-a": invalid,
        "sentinel-b": _report("udp-filtered-b", _all("blocked")),
    }

    result = _run(tmp_path, _config(tmp_path), reports)

    payload = json.loads(result.stdout)
    assert payload["decision"] == "unknown"
    assert any("invalid profile result" in error for error in payload["monitoring_errors"])


@pytest.mark.parametrize("mutation", ["absent", "missing-ipv6", "failed-ipv6", "missing-transport"])
def test_awg_positive_report_requires_both_family_observations(tmp_path, mutation):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path).read_text())
    report = _report("tls-freeze-a", _all("ok"))
    awg = report["profiles"][-1]
    if mutation == "absent":
        del awg["family_results"]
    elif mutation == "missing-ipv6":
        del awg["family_results"]["ipv6"]
    elif mutation == "failed-ipv6":
        awg["family_results"]["ipv6"]["verdict"] = "blocked"
    else:
        del awg["family_results"]["ipv6"]["payload_transport"]
    valid, error = module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    assert valid is None and "dual-stack family proof" in error


@pytest.mark.parametrize("primary", ["blocked", "throttled", "error", "unknown"])
def test_working_alternate_retains_degraded_primary_without_rotation(tmp_path, primary):
    config_path = _config(tmp_path)
    config = yaml.safe_load(config_path.read_text())
    reports = {}
    for sentinel in config["sentinels"]:
        report = _report(sentinel["id"], {profile: "ok" for profile in PROFILES})
        profile = next(p for p in report["profiles"] if p["profile"] == "p1-xhttp")
        profile["variants"] = [
            {"variant": 1, "verdict": primary, "duration_ms": 40, "server_ref": "p1-xhttp-primary"},
            {"variant": 2, "verdict": "ok", "duration_ms": 40, "server_ref": "p1-xhttp-alternate"},
        ]
        reports[sentinel["ssh_target"]] = report
    result = _run(tmp_path, config_path, reports)
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["decision"] == "degraded"
    assert payload["candidate_policies"] == []
    for evidence in payload["evidence"]:
        assert evidence["profiles"]["p1-xhttp"] == "ok"
        assert evidence["endpoint_variants"]["p1-xhttp"] == [
            {"variant": 1, "verdict": primary, "server_ref": "p1-xhttp-primary"},
            {"variant": 2, "verdict": "ok", "server_ref": "p1-xhttp-alternate"},
        ]


@pytest.mark.parametrize(("verdicts", "control", "expected"), [
    (("ok", "reset"), "ok", "degraded"),
    (("stalled", "reset"), "ok", "down"),
    (("blocked", "blocked"), "unknown", "unknown"),
    (("blocked", "reset"), "throttled", "down"),
    (("ok", "ok"), "ok", "healthy"),
])
def test_bundle_health_uses_distinct_controlled_observations(tmp_path, verdicts, control, expected):
    import datetime as dt
    import bundle_health

    config = yaml.safe_load(_config(tmp_path).read_text())
    reports = {}
    for sentinel, verdict in zip(config["sentinels"], verdicts, strict=True):
        report = _report(sentinel["id"], _all(verdict), control=control)
        for profile in report["profiles"]:
            if profile["profile"] == "p1-xhttp":
                profile["variants"][0]["server_ref"] = "p1-xhttp-primary"
        reports[sentinel["id"]] = report
    result = runpy.run_path(str(SCRIPT))["aggregate"](config, reports, [])
    args = ("fullstack", "p1-xhttp", "p1-xhttp-primary", 2, dt.datetime.now(dt.timezone.utc), 120)
    assert bundle_health.profile_status(result["evidence"], *args)[0] == expected
    assert bundle_health.profile_status(result["evidence"][:1] * 2, *args)[0] == "unknown"


def _ipv6_refused(report: dict, *, ipv4: str = "ok", ipv6_kind: str = "policy_refused") -> dict:
    awg = report["profiles"][-1]
    awg.update({"verdict": "blocked", "error_kind": "policy_refused", "fresh_handshake": True,
                "dns_through_tunnel": True, "authenticated_handshake": True})
    awg["family_results"]["ipv4"]["verdict"] = ipv4
    awg["family_results"]["ipv6"] = {"verdict": "blocked", "duration_ms": 40, "payload_transport": "tcp-https",
                                     "error_kind": ipv6_kind}
    return report


@pytest.mark.parametrize(("policy", "ipv4", "ipv6_kind", "expected"), [
    ("ipv4-only", "ok", "policy_refused", "ok"),
    ("ipv4-only", "throttled", "policy_refused", "throttled"),
    (None, "ok", "policy_refused", "blocked"),
    ("dualstack", "ok", "policy_refused", "blocked"),
    ("ipv4-only", "ok", "network", "invalid"),
    ("ipv4-only", "blocked", "policy_refused", "invalid"),
])
def test_awg_ipv6_refusal_counts_only_under_an_ipv4_only_policy(tmp_path, policy, ipv4, ipv6_kind, expected):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path, awg_ipv6=policy).read_text())
    report = _ipv6_refused(_report("tls-freeze-a", _all("ok")), ipv4=ipv4, ipv6_kind=ipv6_kind)
    valid, error = module["validate_report"](json.dumps(report), config["sentinels"][0], config, int(time.time()))
    if expected == "invalid":
        assert valid is None and "IPv6 refusal evidence" in error
    else:
        awg = next(item for item in valid["profiles"] if item["profile"] == "p2-amneziawg")
        assert awg["verdict"] == expected


def test_schema_rejects_an_unknown_awg_ipv6_mode(tmp_path):
    module = runpy.run_path(str(SCRIPT))
    config = yaml.safe_load(_config(tmp_path, awg_ipv6="ipv6-only").read_text())
    with pytest.raises(module["ConfigError"], match="awg_ipv6"):
        module["validate_config"](config)


def test_backward_clock_cannot_advance_or_rebase_candidate_streak(tmp_path: Path) -> None:
    config = _config(tmp_path)
    state_dir = tmp_path / "state"
    blocked = {
        "sentinel-a": _report("tls-freeze-a", _all("blocked")),
        "sentinel-b": _report("udp-filtered-b", _all("blocked")),
    }
    for now, streak, accepted in [(1000, 1, 1000), (999, 1, 1000), (998, 1, 1000), (1000, 1, 1000),
                                  (1104, 1, 1000), (1105, 2, 1105), (1346, 1, 1346)]:
        result = _run(tmp_path, config, blocked, "--state-dir", str(state_dir), evaluated_at=now)
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert (payload["candidate_streak"], payload["last_candidate_evaluated_at"]) == (streak, accepted)
        assert payload["evidence"][0]["awg_target"] == {"provider": "vultr", "environment": "test", "instance": "awg0"}
