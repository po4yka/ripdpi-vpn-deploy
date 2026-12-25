"""The curl config helper keeps the notification destination and token out of argv."""

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ntfy-curl-config.sh"


def run(**env):
    return subprocess.run(
        ["bash", str(SCRIPT)], capture_output=True, text=True, env={"PATH": os.environ["PATH"], **env}
    )


def test_config_carries_destination_and_token_with_curl_quoting():
    result = run(NTFY_URL="https://alerts.example/", NTFY_TOPIC="topic", NTFY_TOKEN='to"k\\en')
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        'url = "https://alerts.example/topic"\n'
        'header = "Authorization: Bearer to\\"k\\\\en"\n'
    )


def test_token_is_optional():
    result = run(NTFY_URL="https://alerts.example", NTFY_TOPIC="topic")
    assert result.stdout == 'url = "https://alerts.example/topic"\n'


def test_there_is_no_default_destination():
    result = run(NTFY_TOPIC="topic")
    assert result.returncode == 1 and not result.stdout


def test_line_break_in_a_value_is_refused():
    result = run(NTFY_URL="https://alerts.example", NTFY_TOPIC="topic", NTFY_TOKEN="a\nurl = x")
    assert result.returncode == 1 and "url = x" not in result.stdout


INSTALLER = SCRIPT.parent / "install-operator-crons.sh"


def test_cron_block_carries_the_operator_destination_and_resolver():
    plan = subprocess.run(
        ["bash", str(INSTALLER), "--dry-run"], capture_output=True, text=True,
        env={**os.environ, "NTFY_URL": "https://alerts.example", "DOH_URL": "https://resolver.example/dns-query"},
    )
    assert 'NTFY_URL="https://alerts.example"\n' in plan.stdout
    assert 'DOH_URL="https://resolver.example/dns-query"\n' in plan.stdout


def test_cron_block_has_no_destination_unless_the_operator_sets_one():
    env = {key: value for key, value in os.environ.items() if key not in {"NTFY_URL", "DOH_URL"}}
    plan = subprocess.run(["bash", str(INSTALLER), "--dry-run"], capture_output=True, text=True, env=env)
    assert "NTFY_URL" not in plan.stdout and "DOH_URL" not in plan.stdout and "ntfy.sh" not in plan.stdout


def test_cron_block_refuses_a_destination_that_is_not_plain_https():
    plan = subprocess.run(
        ["bash", str(INSTALLER), "--dry-run"], capture_output=True, text=True,
        env={**os.environ, "NTFY_URL": 'http://alerts.example" extra'},
    )
    assert plan.returncode != 0 and "extra" not in plan.stdout


def fake_sops(tmp_path, document):
    fake = tmp_path / "bin" / "sops"
    fake.parent.mkdir()
    fake.write_text(f"#!/bin/sh\n[ \"${{SOPS_AGE_KEY_FILE-default}}\" ] || exit 1\ncat <<'DOCUMENT'\n{document}\nDOCUMENT\n")
    fake.chmod(0o755)
    source = tmp_path / "prod.secrets.sops.yaml"
    source.write_text("synthetic")
    return {"PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}", "SOPS_FILE": str(source),
            "NTFY_URL": "https://alerts.example"}


def test_topic_and_token_come_from_the_secrets_document_when_the_environment_has_none(tmp_path):
    result = run(**fake_sops(tmp_path, "watchdog_secrets: {ntfy_topic: private-topic, ntfy_token: private-token}"))
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        'url = "https://alerts.example/private-topic"\n'
        'header = "Authorization: Bearer private-token"\n'
    )


def test_document_topic_needs_no_token(tmp_path):
    result = run(**fake_sops(tmp_path, "watchdog_secrets: {ntfy_topic: private-topic}"))
    assert result.stdout == 'url = "https://alerts.example/private-topic"\n'


def test_environment_topic_does_not_open_the_secrets_document(tmp_path):
    result = run(**fake_sops(tmp_path, "watchdog_secrets: {ntfy_topic: private-topic}"), NTFY_TOPIC="topic")
    assert result.stdout == 'url = "https://alerts.example/topic"\n'


def test_missing_topic_fails_without_a_config(tmp_path):
    result = run(**fake_sops(tmp_path, "watchdog_secrets: {}"))
    assert result.returncode == 1 and not result.stdout
    assert "no alert was sent" in result.stderr


def test_lookup_alone_never_prints_the_credentials(tmp_path):
    helper = SCRIPT.parent / "opslib" / "ntfy_credentials.py"
    env = fake_sops(tmp_path, "watchdog_secrets: {ntfy_topic: private-topic, ntfy_token: private-token}")
    for arguments, status in (([], 2), (["--check"], 0)):
        result = subprocess.run(["python3", str(helper), *arguments], capture_output=True, text=True, env=env)
        assert result.returncode == status, result.stderr
        assert "private-" not in result.stdout + result.stderr


def test_line_break_in_a_document_value_is_refused(tmp_path):
    result = run(**fake_sops(tmp_path, 'watchdog_secrets: {ntfy_topic: "topic\\nurl = x"}'))
    assert result.returncode == 1 and not result.stdout


def install(tmp_path, **env):
    fake = tmp_path / "cron" / "crontab"
    fake.parent.mkdir()
    fake.write_text('#!/bin/sh\necho "crontab: no crontab for $(id -un)" >&2\nexit 1\n')
    fake.chmod(0o755)
    keep = {key: value for key, value in os.environ.items() if not key.startswith("NTFY_")}
    env = {**keep, **env}
    env["PATH"] = f"{fake.parent}{os.pathsep}{env['PATH']}"
    return subprocess.run(["bash", str(INSTALLER), "--preview"], capture_output=True, text=True, env=env)


def test_alerting_jobs_get_the_secrets_document_and_never_the_topic(tmp_path):
    state = tmp_path / "state.sops.json"
    state.write_text("synthetic")
    key = tmp_path / "age key.txt"
    inputs = fake_sops(tmp_path, "watchdog_secrets: {ntfy_topic: private-topic, ntfy_token: private-token}")
    plan = install(tmp_path, **inputs, SOPS_AGE_KEY_FILE=str(key), WARM_SPARE_ENV="spare",
                   MONITOR_STATE_IDENTITY_SOPS_FILE=str(state), STATE_PASSPHRASE_SOPS_FILE=str(state))
    assert plan.returncode == 0, plan.stderr
    jobs = {line.rsplit("make ", 1)[1]: line for line in plan.stdout.splitlines() if "cron-log.sh" in line}
    for goal in ("tspu-canary", "asn-drift", "check-ip-reputation", "watch-spare"):
        assert f"SOPS_FILE={inputs['SOPS_FILE']} " in jobs[goal]
        assert jobs[goal].count("SOPS_AGE_KEY_FILE=") == 1 and "age\\ key.txt" in jobs[goal]
    assert "private-topic" not in plan.stdout + plan.stderr
    assert "private-token" not in plan.stdout + plan.stderr
    assert "cannot deliver" not in plan.stderr


def test_empty_age_key_variable_does_not_hide_the_default_sops_key(tmp_path):
    inputs = fake_sops(tmp_path, "watchdog_secrets: {ntfy_topic: private-topic}")
    plan = install(tmp_path, **inputs, SOPS_AGE_KEY_FILE="")
    assert plan.returncode == 0 and "cannot deliver" not in plan.stderr


def test_installer_reports_a_destination_without_a_readable_topic(tmp_path):
    inputs = fake_sops(tmp_path, "watchdog_secrets: {}")
    plan = install(tmp_path, **inputs, NTFY_TOPIC="only-in-this-shell")
    assert plan.returncode == 0
    assert "ntfy_topic cannot be read from SOPS_FILE" in plan.stderr


def test_installer_refuses_a_secrets_path_that_cron_would_cut(tmp_path):
    plan = install(tmp_path, SOPS_FILE=str(tmp_path / "a%b.sops.yaml"))
    assert plan.returncode != 0 and "must not contain %" in plan.stderr
