"""End-to-end behavior at the liveness decision -> OTP promotion seam."""

from __future__ import annotations

import json
import fcntl
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
WATCHER = REPO_ROOT / "scripts" / "warm-spare-watcher.sh"
PROMOTE = REPO_ROOT / "scripts" / "promote-spare.sh"


def _exe(path: Path, body: str) -> None:
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _setup(tmp_path: Path) -> tuple[dict[str, str], Path, Path]:
    config = tmp_path / "liveness.yaml"
    config.write_text("schema_version: 2\n")
    decision = tmp_path / "decision.json"
    evaluator = tmp_path / "protocol-liveness"
    _exe(evaluator, "#!/usr/bin/env bash\ncat \"$FAKE_DECISION\"\n")
    blue_green_log = tmp_path / "blue-green.log"
    blue_green = tmp_path / "blue-green"
    _exe(blue_green, "#!/usr/bin/env bash\nprintf 'called\\n' >> \"$BLUE_GREEN_LOG\"\n")
    env = os.environ.copy()
    env.update(
        {
            "DEPLOY_UNVERIFIED_SOURCE": subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, check=True, capture_output=True, text=True).stdout.strip(),
            "LIVENESS_CONFIG": str(config),
            "PROTOCOL_LIVENESS": str(evaluator),
            "FAKE_DECISION": str(decision),
            "VPN_SPARE_STATE_DIR": str(tmp_path / "state"),
            "PROVIDER": "upcloud",
            "BLUE_ENV": "prod",
            "GREEN_ENV": "spare",
            "BLUE_GREEN_SCRIPT": str(blue_green),
            "ANSIBLE_SSH_PRIVATE_KEY_FILE": "synthetic-key",
            "GREEN_SOPS_FILE": "synthetic-green.sops.yaml",
            "DEVICE_MIGRATION_PLAN": "synthetic-plan.json",
            "BLUE_GREEN_LOG": str(blue_green_log),
            "NTFY_URL": "",
            "NTFY_TOPIC": "",
        }
    )
    return env, decision, blue_green_log


def _decision(path: Path, decision: str, streak: int) -> None:
    path.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "decision": decision,
                "candidate_streak": streak,
                "failure_threshold": 3,
                "otp_ttl_seconds": 3600,
                "config_sha256": "config-hash",
                "candidate_policies": ["fullstack"] if decision == "rotation_candidate" else [],
                "failed_vantages": {"fullstack": 2},
                "monitoring_errors": [] if decision != "unknown" else ["sentinel unavailable"],
            }
        )
    )


def _run(script: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script), *args], text=True, capture_output=True, env=env, check=False
    )


def test_concurrent_promotions_cannot_share_an_approval(tmp_path):
    env, decision, blue_green_log = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    issued = _run(WATCHER, env)
    assert issued.returncode == 0, issued.stderr
    state = Path(env["VPN_SPARE_STATE_DIR"])
    otp = (state / "pending-otp").read_text().split()[0]
    entered, release = tmp_path / "entered", tmp_path / "release"
    _exe(Path(env["PROTOCOL_LIVENESS"]), """#!/usr/bin/env python3
import os, pathlib, time
pathlib.Path(os.environ['ENTERED']).touch()
deadline = time.monotonic() + 10
while not pathlib.Path(os.environ['RELEASE']).exists():
    if time.monotonic() >= deadline:
        raise SystemExit(2)
    time.sleep(0.01)
print(pathlib.Path(os.environ['FAKE_DECISION']).read_text())
""")
    env.update(ENTERED=str(entered), RELEASE=str(release))
    first = subprocess.Popen(
        ["bash", str(PROMOTE), otp], env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 5
        while not entered.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert entered.exists(), "first promoter did not reach liveness admission"
        second = subprocess.run(
            ["bash", str(PROMOTE), otp], env=env, text=True,
            capture_output=True, timeout=3,
        )
        assert second.returncode != 0
        assert "lock unavailable" in second.stderr
        assert not blue_green_log.exists()
    finally:
        release.touch()
        stdout, stderr = first.communicate(timeout=10)
    assert first.returncode == 0, stderr + stdout
    assert blue_green_log.read_text().splitlines() == ["called"]
    assert not (state / "pending-otp").exists()


def test_watcher_pauses_without_failing_while_promotion_holds_lock(tmp_path):
    env, decision, _ = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    assert _run(WATCHER, env).returncode == 0
    state = Path(env["VPN_SPARE_STATE_DIR"])
    before = {name: (state / name).read_bytes() for name in ("pending-otp", "pending-otp-context.json")}
    _decision(decision, "healthy", 0)
    with (state / "promotion.lock").open("r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = _run(WATCHER, env)
    assert result.returncode == 0, result.stderr
    assert "promotion in progress" in result.stdout
    assert all((state / name).read_bytes() == content for name, content in before.items())


def test_otp_is_issued_only_after_sustained_quorum_failure(tmp_path: Path) -> None:
    env, decision, blue_green_log = _setup(tmp_path)
    otp = Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp"

    for streak in (1, 2):
        _decision(decision, "rotation_candidate", streak)
        result = _run(WATCHER, env)
        assert result.returncode == 0
        assert not otp.exists()
    _decision(decision, "rotation_candidate", 3)
    result = _run(WATCHER, env)

    assert result.returncode == 0
    assert otp.stat().st_mode & 0o777 == 0o600
    assert ("make promote-spare PROVIDER=upcloud BLUE_ENV=prod GREEN_ENV=spare "
            f"LIVENESS_CONFIG={env['LIVENESS_CONFIG']} OTP=") in result.stdout
    assert not blue_green_log.exists()


def test_watcher_refuses_legacy_liveness_decision_schema(tmp_path: Path) -> None:
    env, decision, blue_green_log = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    payload = json.loads(decision.read_text())
    payload["schema_version"] = 1
    decision.write_text(json.dumps(payload))

    result = _run(WATCHER, env)

    assert result.returncode != 0
    assert not (Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp").exists()
    assert not blue_green_log.exists()


def test_unknown_or_recovered_evidence_invalidates_pending_otp(tmp_path: Path) -> None:
    env, decision, _ = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    _run(WATCHER, env)
    otp = Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp"
    assert otp.exists()

    _decision(decision, "unknown", 0)
    result = _run(WATCHER, env)

    assert result.returncode == 0
    assert not otp.exists()
    assert "monitoring degraded" in result.stdout


def test_promotion_rechecks_and_refuses_a_recovered_signal(tmp_path: Path) -> None:
    env, decision, blue_green_log = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    _run(WATCHER, env)
    otp_file = Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp"
    otp = otp_file.read_text().split("\t", 1)[0]
    _decision(decision, "healthy", 0)

    result = _run(PROMOTE, env, otp)

    assert result.returncode != 0
    assert "no longer a rotation candidate" in result.stderr
    assert not blue_green_log.exists()
    assert not otp_file.exists()


def test_promotion_accepts_only_the_bound_current_candidate(tmp_path: Path) -> None:
    env, decision, blue_green_log = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    _run(WATCHER, env)
    otp = (Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp").read_text().split("\t", 1)[0]

    result = _run(PROMOTE, env, otp)

    assert result.returncode == 0, result.stderr
    assert blue_green_log.read_text() == "called\n"


def test_promotion_refuses_legacy_liveness_decision_schema(tmp_path: Path) -> None:
    env, decision, blue_green_log = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    _run(WATCHER, env)
    otp_file = Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp"
    otp = otp_file.read_text().split("\t", 1)[0]
    payload = json.loads(decision.read_text())
    payload["schema_version"] = 1
    decision.write_text(json.dumps(payload))

    result = _run(PROMOTE, env, otp)

    assert result.returncode != 0
    assert not blue_green_log.exists()


def test_existing_otp_is_not_rebound_to_a_changed_policy(tmp_path: Path) -> None:
    env, decision, _ = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    _run(WATCHER, env)
    otp_file = Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp"
    original = otp_file.read_text().split("\t", 1)[0]
    changed = json.loads(decision.read_text())
    changed["candidate_policies"] = ["alternate"]
    decision.write_text(json.dumps(changed))

    _run(WATCHER, env)

    replacement = otp_file.read_text().split("\t", 1)[0]
    assert replacement != original


@pytest.mark.parametrize("decision_name", ["healthy", "degraded", "unknown"])
def test_non_candidate_decisions_never_issue_or_execute_promotion(tmp_path: Path, decision_name: str) -> None:
    env, decision, blue_green_log = _setup(tmp_path)
    _decision(decision, decision_name, 0)

    result = _run(WATCHER, env)

    assert result.returncode == 0
    assert not (Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp").exists()
    assert not blue_green_log.exists()


def test_expired_otp_is_rejected_before_promotion(tmp_path: Path) -> None:
    env, decision, blue_green_log = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    _run(WATCHER, env)
    otp_file = Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp"
    otp = otp_file.read_text().split("\t", 1)[0]
    otp_file.write_text(f"{otp}\t{int(time.time()) - 3601}\n")

    result = _run(PROMOTE, env, otp)

    assert result.returncode != 0
    assert "OTP expired" in result.stderr
    assert not blue_green_log.exists()


@pytest.mark.parametrize(
    ("changed_env", "changed_decision"),
    [
        ({"PROVIDER": "vultr"}, {}),
        ({"BLUE_ENV": "alternate"}, {}),
        ({"GREEN_ENV": "other-spare"}, {}),
        ({}, {"config_sha256": "changed-config"}),
    ],
)
def test_promotion_rejects_changed_binding(
    tmp_path: Path, changed_env: dict[str, str], changed_decision: dict[str, str]
) -> None:
    env, decision, blue_green_log = _setup(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    _run(WATCHER, env)
    otp = (Path(env["VPN_SPARE_STATE_DIR"]) / "pending-otp").read_text().split("\t", 1)[0]
    env.update(changed_env)
    current = json.loads(decision.read_text())
    current.update(changed_decision)
    decision.write_text(json.dumps(current))

    result = _run(PROMOTE, env, otp)

    assert result.returncode != 0
    assert "binding changed" in result.stderr
    assert not blue_green_log.exists()


def _legacy_watcher(tmp_path: Path) -> tuple[Path, dict[str, str], Path]:
    """Copy the watcher beside a fake state reader; a fake curl records each alert."""
    scripts = tmp_path / "repo" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("warm-spare-watcher.sh", "private-operator-lock.py", "ntfy-curl-config.sh"):
        shutil.copy(REPO_ROOT / "scripts" / name, scripts / name)
    _exe(
        scripts / "terraform-env.sh",
        "#!/usr/bin/env bash\n"
        'if [[ -n "${FAKE_STATE_ERROR:-}" ]]; then echo "$FAKE_STATE_ERROR" >&2; exit 1; fi\n'
        "printf '%s' \"$FAKE_SERVICE_IPV4\"\n",
    )
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    alerts = tmp_path / "alerts.log"
    _exe(
        fake_bin / "curl",
        "#!/usr/bin/env bash\ncat >/dev/null\nprintf '%s\\n' \"$*\" >> \"$ALERT_LOG\"\n"
        'exit "${FAKE_CURL_STATUS:-0}"\n',
    )
    env = {key: value for key, value in os.environ.items() if key not in ("LIVENESS_CONFIG", "ENV")}
    env.update(
        {
            "PATH": f"{fake_bin}{os.pathsep}{env['PATH']}",
            "VPN_SPARE_STATE_DIR": str(tmp_path / "state"),
            "PROVIDER": "upcloud",
            "BLUE_ENV": "prod",
            "NTFY_URL": "https://notify.invalid",
            "NTFY_TOPIC": "synthetic-topic",
            "ALERT_LOG": str(alerts),
            "FAKE_SERVICE_IPV4": "127.0.0.1",
        }
    )
    return scripts / "warm-spare-watcher.sh", env, alerts


@pytest.mark.parametrize(
    ("failure", "logged"),
    [
        ({"FAKE_STATE_ERROR": "synthetic backend refusal"}, "synthetic backend refusal"),
        ({"FAKE_SERVICE_IPV4": ""}, "no IPv4 service address"),
    ],
    ids=["read-fails", "no-address"],
)
def test_failed_state_read_fails_the_run_and_alerts_once_per_episode(
    tmp_path: Path, failure: dict[str, str], logged: str
) -> None:
    watcher, env, alerts = _legacy_watcher(tmp_path)
    failing = {**env, **failure}

    first = _run(watcher, failing)
    second = _run(watcher, failing)

    assert first.returncode != 0 and second.returncode != 0
    assert logged in first.stderr
    assert len(alerts.read_text().splitlines()) == 1
    assert "Title: warm-spare: monitoring degraded upcloud:prod" in alerts.read_text()
    assert not (tmp_path / "state" / "blue-failed-streak").exists()

    recovered = _run(watcher, env)
    next_episode = _run(watcher, failing)

    assert recovered.returncode == 0, recovered.stderr
    assert next_episode.returncode != 0
    assert len(alerts.read_text().splitlines()) == 2


def test_undelivered_state_read_alert_is_sent_again(tmp_path: Path) -> None:
    watcher, env, alerts = _legacy_watcher(tmp_path)
    env["FAKE_STATE_ERROR"] = "synthetic backend refusal"

    _run(watcher, {**env, "FAKE_CURL_STATUS": "22"})
    _run(watcher, env)
    _run(watcher, env)

    assert len(alerts.read_text().splitlines()) == 2


def _notified_liveness(tmp_path: Path) -> tuple[dict[str, str], Path, Path]:
    env, decision, _log = _setup(tmp_path)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    alerts = tmp_path / "alerts.log"
    _exe(
        fake_bin / "curl",
        "#!/usr/bin/env bash\ncat >/dev/null\nprintf '%s\\n' \"${*//$'\\n'/ }\" >> \"$ALERT_LOG\"\n"
        'exit "${FAKE_CURL_STATUS:-0}"\n',
    )
    env.update(PATH=f"{fake_bin}{os.pathsep}{env['PATH']}", NTFY_URL="https://notify.invalid",
               NTFY_TOPIC="synthetic-topic", ALERT_LOG=str(alerts))
    return env, decision, alerts


def test_watcher_sends_one_alert_per_state_and_one_recovery(tmp_path: Path) -> None:
    env, decision, alerts = _notified_liveness(tmp_path)
    for state, streak in (("degraded", 0), ("degraded", 0), ("unknown", 0), ("unknown", 0),
                          ("healthy", 0), ("healthy", 0)):
        _decision(decision, state, streak)
        assert _run(WATCHER, env).returncode == 0
    titles = [line.split("Title: ")[1].split(" -H ")[0] for line in alerts.read_text().splitlines()]
    assert titles == [
        "warm-spare: protocol degraded upcloud:prod",
        "warm-spare: liveness monitoring degraded upcloud:prod",
        "warm-spare: recovered upcloud:prod",
    ]


def test_watcher_repeats_an_alert_after_a_day_and_after_a_failed_push(tmp_path: Path) -> None:
    env, decision, alerts = _notified_liveness(tmp_path)
    _decision(decision, "degraded", 0)
    _run(WATCHER, {**env, "FAKE_CURL_STATUS": "22"})
    _run(WATCHER, env)
    _run(WATCHER, env)
    assert len(alerts.read_text().splitlines()) == 2
    notice = tmp_path / "state" / "last-notice"
    key, sent_at = notice.read_text().split()
    notice.write_text(f"{key}\t{int(sent_at) - 86400}\n")
    _run(WATCHER, env)
    assert len(alerts.read_text().splitlines()) == 3


def test_watcher_sends_a_new_rotation_alert_only_for_a_new_otp(tmp_path: Path) -> None:
    env, decision, alerts = _notified_liveness(tmp_path)
    _decision(decision, "rotation_candidate", 3)
    _run(WATCHER, env)
    _run(WATCHER, env)
    assert len(alerts.read_text().splitlines()) == 1
    (tmp_path / "state" / "pending-otp").unlink()
    _run(WATCHER, env)
    sent = alerts.read_text().splitlines()
    assert len(sent) == 2
    assert sent[0].split("OTP=")[1].split()[0] != sent[1].split("OTP=")[1].split()[0]


def test_legacy_watcher_sends_one_alert_for_an_outage_and_one_recovery(tmp_path: Path) -> None:
    watcher, env, alerts = _legacy_watcher(tmp_path)
    _exe(tmp_path / "bin" / "timeout", '#!/usr/bin/env bash\nexit "$FAKE_REACHABLE_STATUS"\n')
    env["FAIL_THRESHOLD"] = "1"
    for status in ("1", "1", "0", "0"):
        result = _run(watcher, {**env, "FAKE_REACHABLE_STATUS": status})
        assert result.returncode == 0, result.stderr
    sent = alerts.read_text()
    assert sent.count("Title: warm-spare: promote required upcloud:prod") == 1
    assert sent.count("Title: warm-spare: recovered upcloud:prod") == 1


def test_failed_push_logs_the_evidence_but_never_the_otp(tmp_path: Path) -> None:
    env, decision, _alerts = _notified_liveness(tmp_path)
    env["FAKE_CURL_STATUS"] = "22"
    _decision(decision, "degraded", 0)
    assert "Evidence:" in _run(WATCHER, env).stderr
    _decision(decision, "rotation_candidate", 3)
    result = _run(WATCHER, env)
    otp = (tmp_path / "state" / "pending-otp").read_text().split()[0]
    assert "protocol rotation required" in result.stderr
    assert otp not in result.stdout + result.stderr
