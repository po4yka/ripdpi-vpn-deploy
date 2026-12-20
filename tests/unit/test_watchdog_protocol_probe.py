"""Behavior tests for the watchdog's authenticated REALITY probe orchestration."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (
    REPO_ROOT / "ansible" / "roles" / "watchdog" / "templates" / "vpn-watchdog.sh.j2"
)
ENV_TEMPLATE = (
    REPO_ROOT / "ansible" / "roles" / "watchdog" / "templates" / "vpn-watchdog.env.j2"
)


def _executable(path: Path, body: str) -> None:
    replacement = path.with_suffix(".new")
    replacement.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
    replacement.chmod(0o755)
    replacement.replace(path)


def _run_watchdog(
    tmp_path: Path,
    *,
    canary_status: str = "204",
    expected_status: str = "204",
    socks_ready: bool = True,
    xray_client_exits: bool = False,
    stats_service_ready: bool = True,
    notification_sender: Path | None = None,
    credential_directory: Path | None = None,
    server_port: int = 443,
    recovery_succeeds: bool = True,
    awg_interfaces: tuple[str, ...] = (),
    failed_awg: str = "",
    foreign_listener: bool = False,
    foreign_after_start: bool = False,
    replace_during_canary: bool = False,
    nginx_xhttp: bool = False,
    backend_failed: bool = False,
    reality_enabled: bool = True,
    nginx_config_invalid: bool = False,
    xray_config_invalid: bool = False,
    kicks_per_hour: int = 1,
    kicks_per_outage: int = 3,
    bulk_url: str = "",
    bulk_moved: str = "200 131072 131072",
    bulk_rc: int = 0,
    probe_only: bool = False,
) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    state_file = tmp_path / "state"
    config_file = tmp_path / "reality.json"
    config_file.write_text("{}")
    from tests.transport_fixtures import guarded_xray_bytes
    server_config = tmp_path / "server.json"
    server_config.write_text(guarded_xray_bytes())
    term_marker = tmp_path / "xray-terminated"

    _executable(
        bin_dir / "systemctl",
        'printf \'%s\\n\' "$*" >> "${SYSTEMCTL_LOG}"\n'
        'if [[ "$*" == *"--property=Environment"* ]]; then\n'
        f"  printf '%s\\n' 'XRAY_LOCATION_ASSET=/tmp/watchdog-test-assets XRAY_RUNTIME_BINARY={bin_dir / 'xray'}'\n"
        "fi\nexit 0\n",
    )
    _executable(bin_dir / "timeout", 'if [[ "$*" == *127.0.0.1/10085* && "${FAILED_BACKEND:-0}" == 1 ]]; then exit 1; fi\nexit 0\n')
    _executable(bin_dir / "nginx", 'if [[ "${NGINX_INVALID:-0}" == 1 && "$1" == -t ]]; then exit 1; fi\nexit 0\n')
    _executable(
        bin_dir / "watchdog-notify",
        (
            f'exec "{sys.executable}" "{notification_sender}" "$@"\n'
            if notification_sender
            else "cat >/dev/null\nexit 0\n"
        ),
    )
    _executable(
        bin_dir / "ss",
        f"printf '%s\\n' 'LISTEN 0 4096 0.0.0.0:{server_port} 0.0.0.0:*'\n"
        + (
            ("pid=0\n" if foreign_listener else
             '[[ -e "${XRAY_STARTED_MARKER}" ]] || exit 0\n'
             'pid="$(cat "${XRAY_STARTED_MARKER}")"\n'
             'if [[ ${FOREIGN_AFTER_START:-false} == true || -f "${REPLACED_SOCKS_MARKER}" ]]; then pid=999999; fi\n')
            + 'printf \'%s\\n\' "LISTEN 0 4096 127.0.0.1:31082 0.0.0.0:* users:((xray,pid=${pid},fd=3))"\n'
            if socks_ready else ""
        ),
    )
    if nginx_xhttp and socks_ready:
        with (bin_dir / "ss").open("a") as stream:
            stream.write('printf \'%s\\n\' "LISTEN 0 4096 127.0.0.1:31083 0.0.0.0:* users:((xray,pid=${pid},fd=3))"\n')
    _executable(
        bin_dir / "df",
        "printf '%s\\n' 'Use%' '10%'\n",
    )
    _executable(
        bin_dir / "curl",
        "if printf '%s\\n' \"$@\" | grep -q -- '--data-binary'; then\n"
        "  body=\"$(printf '%s\\n' \"$@\" | sed -n 's/^@//p')\"\n"
        "  [[ \"$(wc -c < \"$body\")\" -eq 131072 ]] || exit 9\n"
        "  printf '%s' \"${BULK_MOVED}\"\n"
        "  [[ ${BULK_MOVED} == '200 131072 131072' ]] || exit 28\n"
        "  exit \"${BULK_RC:-0}\"\n"
        "elif printf '%s\\n' \"$@\" | grep -q -- '--proxy'; then\n"
        "  printf '%s' \"${CANARY_STATUS}\"\n"
        '  touch "${CANARY_LOG}"\n'
        '  if [[ ${REPLACE_DURING_CANARY:-false} == true ]]; then touch "${REPLACED_SOCKS_MARKER}"; fi\n'
        "fi\n",
    )
    _executable(
        bin_dir / "xray",
        "if printf '%s\\n' \"$@\" | grep -q -- '-test'; then exit 0; fi\n"
        "if printf '%s\\n' \"$@\" | grep -q -- 'statsquery'; then\n"
        + (
            "  printf '%s\\n' '{\"stat\":[]}'\n  exit 0\n"
            if stats_service_ready
            else "  exit 24\n"
        )
        + "fi\n"
        + ("exit 23\n" if xray_client_exits else "")
        + 'echo $$ > "${XRAY_STARTED_MARKER}"\n'
        + "trap 'touch \"${XRAY_TERM_MARKER}\"; rm -f \"${XRAY_STARTED_MARKER}\"; exit 0' TERM INT\n"
        "while :; do read -r -t 1 _ || true; done\n",
    )

    _executable(
        bin_dir / "xray-validate",
        'if [[ "${XRAY_CONFIG_INVALID:-0}" == 1 ]]; then exit 1; fi\n'
        f'args=("$@"); args[${{#args[@]}}-1]="{server_config}"; exec "{sys.executable}" "{REPO_ROOT / "ansible/roles/xray/files/xray_validate.py"}" "${{args[@]}}"\n',
    )

    _executable(
        bin_dir / "watchdog-state",
        f'exec "{sys.executable}" "{REPO_ROOT / "ansible/roles/watchdog/files/vpn-watchdog-state.py"}" "$@"\n',
    )
    recovery = bin_dir / "generation.py"
    recovery.write_text(
        "import pathlib,sys\n"
        f"with pathlib.Path({str(tmp_path / 'recovery.log')!r}).open('a') as output:\n"
        "    output.write(' '.join(sys.argv[1:])+'\\n')\n"
        f"raise SystemExit({0 if recovery_succeeds else 1})\n"
    )
    _executable(
        bin_dir / "awg",
        """printf '%s\\n' "$*" >> "$AWG_LOG"
[[ "$2" != "${FAILED_AWG:-}" ]]
""",
    )
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "XRAY_STARTED_MARKER": str(tmp_path / "xray-started"),
            "ENABLE_XRAY": "true" if reality_enabled else "false",
            "ENABLE_NGINX_XHTTP": "true" if nginx_xhttp else "false",
            "XRAY_XHTTP_PROBES": "8443:31083" if nginx_xhttp else "",
            "NGINX_PORT": "8443", "NGINX_FALLBACK_PORT": "0", "XHTTP_BACKEND_PORT": "10085",
            "FAILED_BACKEND": "1" if backend_failed else "0",
            "NGINX_INVALID": "1" if nginx_config_invalid else "0",
            "XRAY_CONFIG_INVALID": "1" if xray_config_invalid else "0",
            "ENABLE_HYSTERIA": "false",
            "ENABLE_AMNEZIAWG": "true" if awg_interfaces else "false",
            "AWG_INTERFACES": ",".join(awg_interfaces),
            "AWG_LOG": str(tmp_path / "awg.log"),
            "FAILED_AWG": failed_awg,
            "XRAY_BIN": str(bin_dir / "xray"),
            "TRANSPORT_GENERATION_BIN": str(recovery),
            "XRAY_VALIDATE_BIN": str(bin_dir / "xray-validate"),
            "XRAY_PORT": "443",
            "XRAY_REALITY_CONFIG": str(config_file),
            "XRAY_REALITY_PROBES": f"{server_port}:31082",
            "XRAY_REALITY_PROBE_URL": "https://canary.example.test/healthz",
            "XRAY_REALITY_PROBE_EXPECTED_STATUS": expected_status,
            "XRAY_REALITY_PROBE_TIMEOUT": "3",
            "XRAY_REALITY_PROBE_BULK_URL": bulk_url,
            "XRAY_REALITY_PROBE_BULK_BYTES": "131072",
            "WATCHDOG_BULK_BODY_BIN": str(REPO_ROOT / "ansible/roles/watchdog/files/vpn-watchdog-bulk-body.py"),
            "BULK_MOVED": bulk_moved,
            "BULK_RC": str(bulk_rc),
            "CANARY_STATUS": canary_status,
            "FOREIGN_AFTER_START": "true" if foreign_after_start else "false",
            "REPLACE_DURING_CANARY": "true" if replace_during_canary else "false",
            "REPLACED_SOCKS_MARKER": str(tmp_path / "socks-replaced"),
            "CANARY_LOG": str(tmp_path / "canary-called"),
            "XRAY_TERM_MARKER": str(term_marker),
            "STATE_FILE": str(state_file),
            "FAIL_THRESHOLD": "1",
            "KICKS_PER_HOUR_MAX": str(kicks_per_hour),
            "KICKS_PER_OUTAGE_MAX": str(kicks_per_outage),
            "SYSTEMCTL_LOG": str(tmp_path / "systemctl.log"),
            "WATCHDOG_STATE_BIN": str(bin_dir / "watchdog-state"),
            "WATCHDOG_NOTIFY_BIN": str(bin_dir / "watchdog-notify"),
        }
    )
    if credential_directory is not None:
        env["CREDENTIALS_DIRECTORY"] = str(credential_directory)
    return subprocess.run(
        ["bash", str(SCRIPT), *(["--probe-only"] if probe_only else [])],
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )


def test_authenticated_reality_round_trip_reports_success_and_cleans_up(tmp_path):
    result = _run_watchdog(tmp_path)

    assert result.returncode == 0, result.stderr
    assert "OK    xray REALITY TCP/443 round-trip" in result.stdout
    assert (tmp_path / "xray-terminated").exists()
    assert "consecutive_fails=0" in (tmp_path / "state").read_text()


def test_listener_readiness_does_not_use_grep_q_under_pipefail():
    script = SCRIPT.read_text()
    readiness = script[
        script.index("socks_listener_ready()") : script.index(
            "reality_canary_round_trip()"
        )
    ]
    assert "grep -q" not in readiness
    assert "END { exit !found }" in readiness


def test_probe_list_and_nginx_port_have_an_explicit_line_boundary():
    template = ENV_TEMPLATE.read_text()
    probe_line = next(
        line
        for line in template.splitlines()
        if line.startswith("XRAY_REALITY_PROBES=")
    )
    assert probe_line.endswith("{{ '\\n' }}")
    assert "NGINX_PORT" not in probe_line


def test_wrong_canary_status_is_a_probe_failure_and_cleans_up(tmp_path):
    result = _run_watchdog(tmp_path, canary_status="200")

    assert result.returncode != 0, result.stderr
    assert "FAIL  xray REALITY TCP/443 round-trip" in result.stdout
    assert (tmp_path / "xray-terminated").exists()
    assert "consecutive_fails=1" in (tmp_path / "state").read_text()
    assert not (tmp_path / "recovery.log").exists()
    assert "restart xray.service" not in (tmp_path / "systemctl.log").read_text()


def test_owned_site_root_can_require_exact_200_status(tmp_path):
    result = _run_watchdog(tmp_path, canary_status="200", expected_status="200")

    assert result.returncode == 0, result.stderr
    assert "OK    xray REALITY TCP/443 round-trip" in result.stdout


def test_recovery_kicks_are_bounded_per_hour(tmp_path):
    first = _run_watchdog(tmp_path, stats_service_ready=False, canary_status="500")
    second = _run_watchdog(tmp_path, stats_service_ready=False, canary_status="500")

    assert first.returncode != 0, first.stderr
    assert second.returncode != 0, second.stderr
    calls = (tmp_path / "systemctl.log").read_text().splitlines()
    assert "restart xray.service" not in calls
    assert (tmp_path / "recovery.log").read_text().count("--unit xray.service") == 1
    assert "kicks_this_hour=1" in (tmp_path / "state").read_text()


def test_socks_startup_timeout_is_a_probe_failure_and_cleans_up(tmp_path):
    result = _run_watchdog(tmp_path, socks_ready=False)

    assert result.returncode != 0, result.stderr
    assert "FAIL  xray REALITY TCP/443 round-trip" in result.stdout
    assert (tmp_path / "xray-terminated").exists()
    assert "consecutive_fails=1" in (tmp_path / "state").read_text()


def test_xray_client_early_exit_is_a_probe_failure(tmp_path):
    result = _run_watchdog(tmp_path, xray_client_exits=True)

    assert result.returncode != 0, result.stderr
    assert "FAIL  xray REALITY TCP/443 round-trip" in result.stdout
    assert "consecutive_fails=1" in (tmp_path / "state").read_text()


def test_stats_service_failure_alone_never_restarts_a_serving_xray(tmp_path):
    result = _run_watchdog(tmp_path, stats_service_ready=False)

    assert result.returncode != 0, result.stderr
    assert "FAIL  xray StatsService query" in result.stdout
    assert "OK    xray REALITY TCP/443 round-trip" in result.stdout
    assert not (tmp_path / "recovery.log").exists()
    assert "restart" not in (tmp_path / "systemctl.log").read_text()


def test_recovery_stops_after_the_outage_budget_and_resumes_after_a_green_run(tmp_path):
    red = {"stats_service_ready": False, "canary_status": "500", "kicks_per_hour": 10, "kicks_per_outage": 2}
    recovery = tmp_path / "recovery.log"

    results = [_run_watchdog(tmp_path, **red) for _ in range(3)]

    assert recovery.read_text().count("--unit xray.service") == 2
    assert "RESTART WITHHELD  xray.service (recovery attempts exhausted)" in results[2].stdout
    assert results[2].returncode != 0
    assert _run_watchdog(tmp_path, kicks_per_hour=10, kicks_per_outage=2).returncode == 0
    _run_watchdog(tmp_path, **red)
    assert recovery.read_text().count("--unit xray.service") == 3


def test_malformed_outage_counter_withholds_recovery(tmp_path):
    (tmp_path / "state.outage").write_text("many\n")

    result = _run_watchdog(tmp_path, stats_service_ready=False, canary_status="500")

    assert "RESTART WITHHELD  xray.service (recovery attempts exhausted)" in result.stdout
    assert not (tmp_path / "recovery.log").exists()


def test_stats_service_failure_with_a_failed_round_trip_restarts_xray(tmp_path):
    result = _run_watchdog(tmp_path, stats_service_ready=False, canary_status="500")

    assert result.returncode != 0, result.stderr
    assert "FAIL  xray StatsService query" in result.stdout
    assert "--unit xray.service" in (tmp_path / "recovery.log").read_text()
    assert "restart xray.service" not in (tmp_path / "systemctl.log").read_text()
    assert "consecutive_fails=1" in (tmp_path / "state").read_text()


def test_cohort_only_non_base_listener_does_not_trigger_recovery(tmp_path):
    result = _run_watchdog(tmp_path, server_port=2443)
    assert result.returncode == 0, result.stderr
    assert "xray TCP/2443 listening" in result.stdout
    assert "TCP/443" not in result.stdout
    assert "restart" not in (tmp_path / "systemctl.log").read_text()


def test_failed_guarded_recovery_never_falls_back_to_direct_restart(tmp_path):
    result = _run_watchdog(tmp_path, stats_service_ready=False, canary_status="500", recovery_succeeds=False)
    assert result.returncode != 0
    assert "RESTART FAILED  xray.service" in result.stdout
    assert "--unit xray.service" in (tmp_path / "recovery.log").read_text()
    assert "restart xray.service" not in (tmp_path / "systemctl.log").read_text()
    assert "kicks_this_hour=1" in (tmp_path / "state").read_text()


def test_named_awg_instances_are_all_probed_without_legacy_awg0(tmp_path):
    result = _run_watchdog(tmp_path, awg_interfaces=("awg1", "awg2"))
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "awg.log").read_text().splitlines() == ["show awg1", "show awg2"]
    assert "RESTARTED" not in result.stdout


def test_failed_secondary_awg_recovers_only_that_instance(tmp_path):
    result = _run_watchdog(tmp_path, awg_interfaces=("awg1", "awg2"), failed_awg="awg2")
    assert result.returncode != 0
    assert (tmp_path / "awg.log").read_text().splitlines() == ["show awg1", "show awg2"]
    restarts = [line for line in (tmp_path / "systemctl.log").read_text().splitlines() if line.startswith("restart")]
    assert restarts == ["restart awg-quick@awg2.service"]


def test_foreign_socks_listener_never_satisfies_probe_or_authorizes_recovery(tmp_path):
    result = _run_watchdog(tmp_path, foreign_listener=True)
    assert result.returncode != 0
    assert "FAIL  xray REALITY private listener occupied" in result.stdout
    assert not (tmp_path / "xray-started").exists()
    assert not (tmp_path / "xray-terminated").exists()
    assert not (tmp_path / "recovery.log").exists()


@pytest.mark.parametrize("reality_enabled", [False, True])
def test_xhttp_backend_outage_recovers_only_xray_and_retains_budget(tmp_path, reality_enabled):
    for _ in range(2):
        result = _run_watchdog(tmp_path, nginx_xhttp=True, backend_failed=True, reality_enabled=reality_enabled)
        assert result.returncode != 0
        assert "FAIL  XHTTP backend TCP/10085 listening" in result.stdout
    calls = (tmp_path / "recovery.log").read_text()
    assert calls.count("--unit xray.service") == 1
    assert "nginx" not in calls
    assert "restart nginx" not in (tmp_path / "systemctl.log").read_text()
    assert "kicks_this_hour=1" in (tmp_path / "state").read_text()
    assert "consecutive_fails=2" in (tmp_path / "state").read_text()


def test_interrupted_kernel_lock_releases_without_stale_directory_adoption(tmp_path):
    import signal
    import time
    claim = tmp_path / "state.probe"
    claim.mkdir(mode=0o700)
    ready = tmp_path / "holder-ready"
    code = ("import fcntl,os,pathlib,time; fd=os.open(" + repr(str(claim)) +
            ",os.O_RDONLY); fcntl.flock(fd,fcntl.LOCK_EX); pathlib.Path(" + repr(str(ready)) +
            ").touch(); time.sleep(30)")
    holder = subprocess.Popen([sys.executable, "-c", code])
    try:
        deadline = time.monotonic() + 5
        while not ready.exists():
            assert time.monotonic() < deadline
            time.sleep(.01)
        blocked = _run_watchdog(tmp_path)
        assert blocked.returncode != 0 and "private probe lock unavailable" in blocked.stderr
        assert not (tmp_path / "xray-started").exists()
        holder.send_signal(signal.SIGKILL)
        holder.wait(timeout=5)
        recovered = _run_watchdog(tmp_path)
        assert recovered.returncode == 0, recovered.stderr
        assert claim.is_dir(), "the stable lock inode survives; its dead owner does not"
    finally:
        if holder.poll() is None:
            holder.kill()
        holder.wait(timeout=5)


def test_foreign_listener_after_vacancy_refuses_without_server_recovery(tmp_path):
    result = _run_watchdog(tmp_path, foreign_after_start=True)
    assert result.returncode != 0
    assert "FAIL  xray REALITY TCP/443 round-trip" in result.stdout
    assert not (tmp_path / "canary-called").exists()
    assert (tmp_path / "xray-terminated").exists()
    assert not (tmp_path / "recovery.log").exists()


def test_listener_replacement_during_canary_cannot_certify_or_restart_server(tmp_path):
    result = _run_watchdog(tmp_path, replace_during_canary=True)
    assert result.returncode != 0
    assert "FAIL  xray REALITY TCP/443 round-trip" in result.stdout
    assert (tmp_path / "canary-called").exists()
    assert (tmp_path / "xray-terminated").exists()
    assert not (tmp_path / "recovery.log").exists()


def test_invalid_nginx_config_alerts_without_restarting_nginx(tmp_path):
    result = _run_watchdog(tmp_path, nginx_xhttp=True, nginx_config_invalid=True)

    assert result.returncode != 0
    assert "FAIL  nginx -t" in result.stdout
    assert "RESTART WITHHELD  nginx.service (config invalid)" in result.stdout
    assert "restart nginx" not in (tmp_path / "systemctl.log").read_text()
    assert "kicks_this_hour=0" in (tmp_path / "state").read_text()


def test_invalid_xray_config_withholds_guarded_recovery(tmp_path):
    result = _run_watchdog(tmp_path, xray_config_invalid=True, stats_service_ready=False)

    assert result.returncode != 0
    assert "FAIL  xray config valid" in result.stdout
    assert "RESTART WITHHELD  xray.service (config invalid)" in result.stdout
    recovery = tmp_path / "recovery.log"
    assert not recovery.exists() or "--unit xray.service" not in recovery.read_text()
    assert "restart xray.service" not in (tmp_path / "systemctl.log").read_text()


def test_outage_counter_with_a_leading_zero_withholds_recovery_instead_of_aborting(tmp_path):
    (tmp_path / "state.outage").write_text("08\n")

    result = _run_watchdog(tmp_path, stats_service_ready=False, canary_status="500")

    assert "RESTART WITHHELD  xray.service (recovery attempts exhausted)" in result.stdout
    assert "consecutive_fails=1" in (tmp_path / "state").read_text()


@pytest.mark.parametrize("local_fault", [{"foreign_listener": True}, {"socks_ready": False}, {"xray_client_exits": True}])
def test_stats_failure_with_a_local_probe_fault_never_restarts_xray(tmp_path, local_fault):
    result = _run_watchdog(tmp_path, stats_service_ready=False, **local_fault)

    assert result.returncode != 0
    assert "FAIL  xray StatsService query" in result.stdout
    assert not (tmp_path / "recovery.log").exists()


def test_a_red_run_that_selects_no_unit_ends_the_outage(tmp_path):
    red = {"stats_service_ready": False, "canary_status": "500", "kicks_per_hour": 10, "kicks_per_outage": 1}
    _run_watchdog(tmp_path, **red)
    assert (tmp_path / "state.outage").read_text() == "1\n"

    diagnostic_only = _run_watchdog(tmp_path, canary_status="500", kicks_per_hour=10, kicks_per_outage=1)

    assert diagnostic_only.returncode != 0
    assert (tmp_path / "state.outage").read_text() == "0\n"


BULK_URL = "https://canary.example.test/__throttle_probe"


def test_bulk_canary_round_trip_reports_success(tmp_path):
    result = _run_watchdog(tmp_path, bulk_url=BULK_URL)

    assert result.returncode == 0, result.stderr
    assert "OK    xray REALITY TCP/443 round-trip" in result.stdout


def test_bulk_canary_cut_after_one_record_fails_although_the_zero_body_canary_passes(tmp_path):
    result = _run_watchdog(tmp_path, bulk_url=BULK_URL, bulk_moved="200 16384 131072")

    assert result.returncode != 0
    assert "FAIL  xray REALITY TCP/443 round-trip" in result.stdout
    assert "bulk canary rc=28 moved status/down/up 200 16384 131072" in result.stdout
    assert not (tmp_path / "recovery.log").exists()


def test_bulk_canary_body_is_the_payload_origin_body():
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        from payload_probe_content import payload
    finally:
        sys.path.remove(str(REPO_ROOT / "scripts"))
    helper = REPO_ROOT / "ansible/roles/watchdog/files/vpn-watchdog-bulk-body.py"
    assert subprocess.run([sys.executable, str(helper), "131072"], capture_output=True, check=True).stdout == payload(131072)
    assert subprocess.run([sys.executable, str(helper), "16384"], capture_output=True).returncode == 2


def test_bulk_canary_curl_failure_fails_even_with_full_byte_counts(tmp_path):
    result = _run_watchdog(tmp_path, bulk_url=BULK_URL, bulk_rc=92)

    assert result.returncode != 0
    assert "FAIL  xray REALITY TCP/443 round-trip" in result.stdout
    assert "bulk canary rc=92 moved status/down/up 200 131072 131072" in result.stdout

@pytest.mark.parametrize("canary_status", ["204", "503"])
def test_probe_only_uses_authenticated_round_trip_without_changing_recovery_budget(tmp_path, canary_status):
    budget = tmp_path / "state"
    budget.write_text("consecutive_fails=4\nlast_alert_epoch=0\nalerts_this_hour=0\nalerts_hour_started=0\n"
                      "kicks_this_hour=0\nkicks_hour_started=0\n")
    budget.chmod(0o640)
    outage = tmp_path / "state.outage"
    outage.write_text("1\n")
    (tmp_path / "state.probe").mkdir(mode=0o700)
    before = [(item.read_bytes(), item.stat().st_mode, item.stat().st_mtime_ns) for item in (budget, outage)]
    failed = canary_status != "204"
    result = _run_watchdog(tmp_path, probe_only=True, canary_status=canary_status,
                           stats_service_ready=not failed, nginx_xhttp=True, backend_failed=failed)
    assert result.returncode == int(failed), result.stderr
    assert (tmp_path / "canary-called").exists()
    assert ("FAIL  " if failed else "OK    ") + "xray REALITY" in result.stdout
    assert "xray XHTTP" in result.stdout
    assert "restart" not in (tmp_path / "systemctl.log").read_text()
    assert not (tmp_path / "recovery.log").exists()
    assert before == [(item.read_bytes(), item.stat().st_mode, item.stat().st_mtime_ns) for item in (budget, outage)]
