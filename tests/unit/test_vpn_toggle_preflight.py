"""The explicit `vpn` toggle map: every playbook that reads it checks it first, and every loader replaces it."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import awg_client  # noqa: E402
import client_payload  # noqa: E402
from opslib.vpn_profile import ProfileRefused  # noqa: E402

PLAYBOOKS = REPO_ROOT / "ansible/playbooks"
PREFLIGHT = "tasks/vpn-toggle-preflight.yml"
TOGGLES = set(yaml.safe_load((REPO_ROOT / "ansible/role-tiers.yml").read_text())["toggle_role_map"])


def _play_reads_toggles(play: dict) -> bool:
    if re.search(r"\bvpn\.enable_|tasks/(?:device-runtime-context|transport-)", yaml.safe_dump(play)):
        return True
    names = [role if isinstance(role, str) else role.get("role") or role.get("name") for role in play.get("roles") or []]
    names += re.findall(r"(?:include|import)_role:\s+(?:\w+: \S+\s+)*?name: ([\w-]+)", yaml.safe_dump(play))
    return any("vpn.enable_" in path.read_text(encoding="utf-8")
               for name in names for path in (REPO_ROOT / "ansible/roles" / name).rglob("*")
               if path.suffix in {".yml", ".j2"} and "molecule" not in path.parts)


def _task_module(task: dict) -> str | None:
    return next((key for key in task if key.startswith("ansible.builtin.")), None)


@pytest.mark.parametrize("name", [
    "backup-configure", "diff-secrets", "os-maintenance", "rotate-credentials", "security-verify", "site",
    "smoke-test", "verify", "xray-diagnostics",
])
def test_playbook_checks_the_toggles_before_it_reads_one_or_changes_a_host(name):
    play = yaml.safe_load((PLAYBOOKS / f"{name}.yml").read_text())[0]
    assert _play_reads_toggles(play)
    tasks = play["pre_tasks"]
    index = next(i for i, task in enumerate(tasks) if task.get("ansible.builtin.import_tasks") == PREFLIGHT)
    assert tasks[index]["tags"] == ["always"] and "when" not in tasks[index]
    for task in tasks[:index]:
        assert not _play_reads_toggles(task)
        assert _task_module(task) in {"ansible.builtin.assert", "ansible.builtin.include_vars",
                                      "ansible.builtin.import_tasks"}
        assert task.get("ansible.builtin.import_tasks") in {None, "tasks/selected-env.yml", "tasks/exact-node.yml"}


def test_no_other_vpn_playbook_reads_a_toggle_without_the_preflight():
    unchecked = []
    for path in sorted(PLAYBOOKS.glob("*.yml")):
        checked = set()
        for play in yaml.safe_load(path.read_text()):
            if PREFLIGHT in yaml.safe_dump(play):
                checked.add(play["hosts"])
            has_map = "vpn" in (play.get("vars") or {})
            if _play_reads_toggles(play) and not has_map and play["hosts"] not in checked:
                unchecked.append(f"{path.name}: {play['name']}")
    assert unchecked == []


def test_molecule_base_map_sets_every_known_toggle():
    base = yaml.safe_load((REPO_ROOT / "ansible/molecule/vars/vpn-toggles.yml").read_text())["vpn_fixture_toggles"]
    assert set(base) == TOGGLES
    assert all(type(value) is bool for value in base.values())


@pytest.mark.parametrize("cohort, overrides, refusal", [
    ("device-full", None, None),
    ("", None, None),
    ("fullstack", None, "Replace vpn-fullstack with vpn-device-full."),
    ("device-full", {"vpn": {toggle: False for toggle in TOGGLES if toggle != "enable_hysteria"}},
     "does not set enable_hysteria."),
])
def test_real_ansible_refuses_an_incomplete_map_and_a_removed_cohort(tmp_path, cohort, overrides, refusal):
    (tmp_path / "inventory.ini").write_text(
        "[vpn]\nnode ansible_connection=local\n" + (f"[vpn-{cohort}]\nnode\n" if cohort else ""))
    ansible = tmp_path / "ansible"
    (ansible / "playbooks").mkdir(parents=True)
    for name in ("role-tiers.yml", "group_vars"):
        (ansible / name).symlink_to(REPO_ROOT / "ansible" / name)
    (ansible / "playbooks/group_vars").symlink_to(REPO_ROOT / "ansible/group_vars")
    (ansible / "playbooks/tasks").symlink_to(PLAYBOOKS / "tasks")
    marker = tmp_path / "changed"
    (ansible / "playbooks/play.yml").write_text(yaml.safe_dump([{
        "hosts": "vpn", "gather_facts": False, "become": False,
        "tasks": [{"ansible.builtin.import_tasks": PREFLIGHT},
                  {"ansible.builtin.copy": {"dest": str(marker), "content": "x", "mode": "0600"}}]}]))
    arguments = []
    if overrides:
        (tmp_path / "overrides.yml").write_text(yaml.safe_dump(overrides))
        arguments = ["-e", f"@{tmp_path / 'overrides.yml'}"]
    result = subprocess.run(
        ["ansible-playbook", "-i", str(tmp_path / "inventory.ini"), str(ansible / "playbooks/play.yml"), *arguments],
        env={**os.environ, "ANSIBLE_NOCOLOR": "1", "ANSIBLE_LOCAL_TEMP": str(tmp_path / "local"),
             "ANSIBLE_PYTHON_INTERPRETER": sys.executable}, capture_output=True, text=True, timeout=120)
    assert (result.returncode == 0) is (refusal is None), result.stdout + result.stderr
    assert marker.exists() is (refusal is None)
    if refusal:
        assert refusal in " ".join((result.stdout + result.stderr).split())


def _profile_root(tmp_path, profile_vpn):
    root = tmp_path / "repo"
    for name in ("snell", "amneziawg"):
        target = root / f"ansible/roles/{name}/defaults/main.yml"
        target.parent.mkdir(parents=True)
        target.write_text((REPO_ROOT / f"ansible/roles/{name}/defaults/main.yml").read_text())
    group_vars = root / "ansible/group_vars"
    group_vars.mkdir()
    group_vars.joinpath("all.yml").write_text((REPO_ROOT / "ansible/group_vars/all.yml").read_text())
    group_vars.joinpath("vpn.yml").write_text((REPO_ROOT / "ansible/group_vars/vpn.yml").read_text())
    group_vars.joinpath("vpn-test.yml").write_text(yaml.safe_dump({"vpn": profile_vpn}))
    return root


def test_profile_loaders_replace_the_vpn_map_like_ansible(tmp_path, monkeypatch):
    vpn = dict.fromkeys(sorted(TOGGLES), False)
    root = _profile_root(tmp_path, vpn)
    monkeypatch.setattr(client_payload, "ROOT", root)
    monkeypatch.setattr(awg_client, "ROOT", root)
    assert client_payload.context("test")["vpn"] == vpn
    assert awg_client.host_context("test")["vpn"] == vpn


def test_client_payload_refuses_an_incomplete_profile_and_names_a_replacement(tmp_path, monkeypatch):
    monkeypatch.setattr(client_payload, "ROOT", _profile_root(tmp_path, {"enable_hysteria": True}))
    with pytest.raises(ProfileRefused, match="^vpn map does not set enable_transport_egress, .*a later vpn map replaces"):
        client_payload.context("test")
    with pytest.raises(ProfileRefused, match="^cohort fullstack was removed; use device-full$"):
        client_payload.context("fullstack")


@pytest.mark.parametrize("command", [
    ["awg_client_cli.py", "config", "device", "--host", "hetzner:prod", "--cohort", "fullstack"],
    ["check-certs.sh", "{secrets}"],
])
def test_operator_commands_print_the_replacement_of_a_removed_cohort(tmp_path, command):
    secrets = tmp_path / "synthetic.yaml"
    secrets.write_text("{}\n")
    interpreter = [sys.executable] if command[0].endswith(".py") else []
    result = subprocess.run([*interpreter, str(REPO_ROOT / "scripts" / command[0]), *(part.format(secrets=secrets) for part in command[1:])],
                            env={**os.environ, "VPN_SECRETS_FILE": str(secrets), "VPN_CERT_COHORTS": "fullstack"},
                            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert result.returncode != 0
    assert "cohort fullstack was removed; use device-full" in result.stderr


def test_client_payload_command_prints_a_profile_refusal(monkeypatch, capsys):
    def refuse(*_args, **_kwargs):
        client_payload.context("fullstack")

    monkeypatch.setattr(client_payload, "options", refuse)
    monkeypatch.setattr(sys, "argv", ["client_payload.py", "device"])
    monkeypatch.setenv("VPN_SECRETS_FILE", "/synthetic")
    assert client_payload.main() == 2
    assert capsys.readouterr().err == "client-payload: cohort fullstack was removed; use device-full\n"
