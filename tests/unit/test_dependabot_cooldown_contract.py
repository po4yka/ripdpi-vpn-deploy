"""Dependabot covers every update root, waits before a PR, and its issues stay open."""

import re
import subprocess
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
DEPENDABOT = ROOT / ".github/dependabot.yml"


def test_every_dependabot_ecosystem_has_seven_day_default_cooldown():
    config = yaml.safe_load(DEPENDABOT.read_text())
    updates = config["updates"]

    assert {(u['package-ecosystem'], u['directory']) for u in updates} == {
        ('github-actions', '/'), ('opentofu', '/terraform/providers/upcloud'),
        ('opentofu', '/terraform/providers/hetzner'), ('opentofu', '/terraform/providers/vultr'),
        ('opentofu', '/terraform/providers/scaleway'), ('opentofu', '/terraform/ops/egress-proxy'),
        ('opentofu', '/terraform/ops/porkbun'), ('opentofu', '/terraform/exception/cascade-ingress'),
        ('pip', '/'), ('pip', '/vpnd'),
        ('gomod', '/tools/probe-matrix-mtproto'),
    }
    for update in updates:
        assert update["cooldown"] == {"default-days": 7}
        assert update['schedule']['interval'] == 'weekly'
        assert update['groups'] == {'routine': {'patterns': ['*']}}
        assert update['commit-message'] == {'prefix': 'chore', 'include': 'scope'}


def test_schedule_times_are_quoted_strings_for_the_dependabot_parser():
    times = re.findall(r"^\s+time: (.+)$", DEPENDABOT.read_text(), re.MULTILINE)

    assert len(times) == len(yaml.safe_load(DEPENDABOT.read_text())["updates"])
    assert set(times) == {'"09:00"'}


def test_every_opentofu_lock_file_has_a_dependabot_entry():
    locks = subprocess.run(
        ["git", "ls-files", "terraform/**/.terraform.lock.hcl"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.split()
    updates = yaml.safe_load(DEPENDABOT.read_text())["updates"]
    covered = {u["directory"] for u in updates if u["package-ecosystem"] == "opentofu"}

    assert locks
    assert {"/" + str(Path(lock).parent) for lock in locks} == covered


def test_update_bot_issues_stay_open():
    intake = (ROOT / ".github/workflows/issue-intake-policy.yml").read_text()
    for login in ("github-actions[bot]", "dependabot[bot]"):
        assert f"'{login}'" in intake
