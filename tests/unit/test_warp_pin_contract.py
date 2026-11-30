"""WARP pins and actual namespace readiness gate recipient activation.

The role ships a real default sha256 for Cloudflare's WARP apt key and
fails closed when the pin is unset or malformed; the checksum verify +
assert pair runs unconditionally under the install toggle.
"""

from __future__ import annotations

import copy
import errno
import functools
import hashlib
import http.server
import importlib.util
import json
import os
import subprocess
import sys
import threading
from types import SimpleNamespace
import re
from pathlib import Path

import yaml

from tests.site_role_graph import site_roles
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ROLE = REPO_ROOT / "ansible" / "roles" / "warp-outbound"
TASKS = ROLE / "tasks" / "prepare.yml"
DEFAULTS = REPO_ROOT / "ansible" / "roles" / "warp-outbound" / "defaults" / "main.yml"


def _tasks() -> list[dict]:
    return yaml.safe_load(TASKS.read_text())


def _task_by_name(name: str) -> dict | None:
    for task in _tasks():
        if isinstance(task, dict) and task.get("name") == name:
            return task
    return None


def test_defaults_ship_a_real_sha256_pin() -> None:
    defaults = yaml.safe_load(DEFAULTS.read_text())
    pin = defaults["warp_outbound"]["pubkey_sha256"]
    assert isinstance(pin, str)
    assert re.fullmatch(
        r"[0-9a-f]{64}", pin
    ), "warp_outbound.pubkey_sha256 must carry a pinned sha256 digest"


def test_pin_presence_assert_fails_closed_when_unset() -> None:
    task = _task_by_name("Assert the repository signing key pin is present")
    assert task is not None, "fail-closed pin assert missing from warp-outbound tasks"
    assert any(
        "^[0-9a-f]{64}$" in clause for clause in task["ansible.builtin.assert"]["that"]
    )


def test_checksum_tasks_are_not_gated_on_the_pin_being_set() -> None:
    content = TASKS.read_text()
    # The old TOFU escape hatch skipped verification when the pin was
    # empty; it must not exist anywhere in the role tasks.
    assert "length > 0" not in content.replace("install_warp_cli", "")
    verify = _task_by_name("Verify Cloudflare WARP GPG key checksum against the pin")
    assert verify is not None
    assert verify["when"] == "warp_outbound.install_warp_cli | default(true)"
    enforce = _task_by_name("Assert GPG key matches pinned sha256")
    assert enforce is not None
    assert enforce["when"] == "warp_outbound.install_warp_cli | default(true)"


_KEY_URL = "https://pkg.cloudflareclient.com/pubkey.gpg"
_KEYRING = "/usr/share/keyrings/cloudflare-warp-archive-keyring.asc"
_OLD_KEY, _NEW_KEY = b"previous signing key\n", b"current signing key\n"


@pytest.mark.parametrize("check_mode,installed,upstream,pin,succeeds,result", [
    (False, _OLD_KEY, _NEW_KEY, _NEW_KEY, True, _NEW_KEY),
    (False, None, _OLD_KEY, _NEW_KEY, False, None),
    (False, _NEW_KEY, None, _NEW_KEY, True, _NEW_KEY),
    (False, None, _NEW_KEY, None, False, None),
    (True, _OLD_KEY, _NEW_KEY, _NEW_KEY, True, _OLD_KEY),
    (True, _OLD_KEY, _OLD_KEY, _NEW_KEY, False, _OLD_KEY),
    (True, _NEW_KEY, None, _NEW_KEY, True, _NEW_KEY),
], ids=["rotated-pin-refreshes-installed-key", "unpinned-download-never-installed", "pinned-key-needs-no-download",
        "missing-pin-refuses-before-download", "check-mode-accepts-pinned-upstream",
        "check-mode-refuses-unpinned-upstream", "check-mode-pinned-key-needs-no-download"])
def test_signing_key_install_is_bound_to_the_pin(tmp_path, check_mode, installed, upstream, pin, succeeds, result):
    names = {"Assert the repository signing key pin is present", "Install Cloudflare WARP GPG key",
             "Read the upstream WARP GPG key that check mode would install",
             "Verify Cloudflare WARP GPG key checksum against the pin", "Assert GPG key matches pinned sha256"}
    selected = [task for task in _tasks() if task.get("name") in names]
    text = yaml.safe_dump(selected)
    assert len(selected) == len(names) and text.count(_KEY_URL) == 2 and text.count(_KEYRING) == 2
    served, keyring = tmp_path / "upstream", tmp_path / "keyring.asc"
    served.mkdir()
    if upstream is not None:
        (served / "pubkey.gpg").write_bytes(upstream)
        os.utime(served / "pubkey.gpg", (1_600_000_000, 1_600_000_000))
    if installed is not None:
        # Newer than the upstream Last-Modified: a conditional request alone gets 304 and never refreshes.
        keyring.write_bytes(installed)
        # The task's mode; under another umask get_url reports an attribute change.
        keyring.chmod(0o644)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(served))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/pubkey.gpg"
    play = tmp_path / "key.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False, "become": False,
        "vars": {"ansible_python_interpreter": sys.executable, "warp_outbound": {
            "install_warp_cli": True, "pubkey_sha256": hashlib.sha256(pin).hexdigest() if pin else ""}},
        "tasks": yaml.safe_load(text.replace(_KEY_URL, url).replace(_KEYRING, str(keyring))),
    }]))
    try:
        run = subprocess.run(["ansible-playbook", "-i", "localhost,", str(play), *(["--check"] if check_mode else [])],
                             capture_output=True, text=True, timeout=60,
                             env={**os.environ, "ANSIBLE_CONFIG": str(REPO_ROOT / "ansible/ansible.cfg"),
                                  "ANSIBLE_NOCOLOR": "1", "ANSIBLE_STDOUT_CALLBACK": "default"})
    finally:
        server.shutdown()
        server.server_close()
    assert (run.returncode == 0) is succeeds, run.stdout + run.stderr
    assert (keyring.read_bytes() if keyring.exists() else None) == result


def test_health_gate_runs_before_xray_can_activate_warp_routes() -> None:
    plays = yaml.safe_load((REPO_ROOT / "ansible/playbooks/site.yml").read_text())
    roles = [role for role in site_roles(plays[0]) if role.get("tasks_from", "main") in {"main", "prepare-site"}]
    names = [role["role"] for role in roles]
    protected = roles[names.index("transport-egress")]
    assert protected["tasks_from"] == "prepare-site"
    assert names.index("transport-egress") < names.index("xray")
    assert names.index("transport-egress") < names.index("nginx-xhttp")
    assert set(roles[names.index("xray")]["tags"]) <= set(protected["tags"])
    prepare = yaml.safe_load((REPO_ROOT / "ansible/playbooks/tasks/transport-egress-prepare.yml").read_text())
    adapter = next(task for task in prepare if task.get("ansible.builtin.include_role", {}).get("name") == "warp-outbound")
    stage = next(task for task in prepare if task.get("ansible.builtin.include_role", {}).get("tasks_from") == "stage")
    assert adapter["ansible.builtin.include_role"]["tasks_from"] == "prepare"
    assert prepare.index(adapter) < prepare.index(stage)
    activation = yaml.safe_load((REPO_ROOT / "ansible/playbooks/tasks/transport-egress-activate.yml").read_text())[0]["block"]
    assert [task["ansible.builtin.include_role"] for task in activation[:2]] == [
        {"name": "warp-outbound", "tasks_from": "activate"},
        {"name": "transport-egress", "tasks_from": "activate"},
    ]
    site = plays[0]
    protected_block = next(task for task in site["tasks"] if "block" in task)
    block = protected_block["block"]
    activation = next(task for task in block if task.get("ansible.builtin.import_tasks") == "tasks/transport-egress-activate.yml")
    commit = next(task for task in block if task.get("ansible.builtin.import_tasks") == "tasks/transport-ingress-commit.yml")
    assert block.index(activation) < block.index(commit)
    xray_tags = set(roles[names.index("xray")]["tags"])
    for role in ("transport-egress", "xray", "reality-self-steal", "nginx-xhttp", "hysteria"):
        step = next(task for task in block if task.get("ansible.builtin.import_role", {}).get("name") == role)
        assert xray_tags <= set(step["tags"]), role
    for path in ("tasks/transport-ingress-begin.yml", "tasks/transport-egress-activate.yml",
                 "tasks/transport-ingress-commit.yml"):
        step = next(task for task in block if task.get("ansible.builtin.import_tasks") == path)
        assert xray_tags <= set(step["tags"]), path
    vendor = yaml.safe_load((ROLE / "tasks/activate.yml").read_text())[0]["block"]
    readiness = next(task for task in vendor if task["name"] == "Require actual UP TUN identity before recipient gateway admission")
    identity = next(task for task in vendor if task["name"] == "Retain actual verified tunnel identity")
    assert readiness["ansible.builtin.command"]["argv"][-1] == "refresh"
    assert readiness["until"] == "_warp_tunnel_readiness.rc == 0"
    assert vendor.index(readiness) < vendor.index(identity)


@pytest.mark.parametrize("present,kind,tun_type,flags,admitted", [
    (False, "tun", "tun", ["UP"], False),
    (True, None, None, [], False),
    (True, "dummy", "tun", ["UP"], False),
    (True, "tun", "tap", ["UP"], False),
    (True, "tun", "tun", [], False),
    (True, "tun", "tun", ["UP"], True),
])
def test_health_gate_requires_owned_actual_up_tun_identity(monkeypatch, present, kind, tun_type, flags, admitted):
    # Portable predicate proof; real TUN/native and registered vendor acceptance
    # remain separate gates. HTTP/status text alone never enters this predicate.
    spec = importlib.util.spec_from_file_location("warp_pin_namespace", ROLE / "files/namespace.py")
    namespace = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(namespace)
    monkeypatch.setattr(namespace, "inspect", lambda: {"present": present})
    link = None if kind is None else {"ifindex": 42, "flags": copy.deepcopy(flags),
                                     "linkinfo": {"info_kind": kind, "info_data": {"type": tun_type}}}
    def actual_link(name, inside=False):
        assert name == namespace.TUNNEL and inside is True
        return link
    monkeypatch.setattr(namespace, "link", actual_link)
    if admitted:
        assert namespace.tunnel() == 42
    else:
        with pytest.raises(namespace.Refusal, match="namespace-(absent|tunnel-not-ready)"):
            namespace.tunnel()


@pytest.mark.parametrize("process_state", ["exited", "gone", "live", "permission", "io"])
def test_retirement_tolerates_only_exited_process_namespace(tmp_path, monkeypatch, process_state):
    spec = importlib.util.spec_from_file_location("warp_retire_namespace", ROLE / "files/namespace.py")
    namespace = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(namespace)
    owned = tmp_path / "namespace"
    owned.write_text("owned fixture")
    monkeypatch.setattr(namespace, "NSFILE", owned)
    monkeypatch.setattr(namespace, "inspect", lambda: {"present": True, "record": {"schema": 2}})
    namespace_path = owned if process_state == "live" else tmp_path / "exited"
    if process_state in {"gone", "permission", "io"}:
        def stat_failure():
            if process_state == "gone":
                raise ProcessLookupError(errno.ESRCH, "process-gone")
            if process_state == "permission":
                raise PermissionError("owned-stat-refused")
            raise OSError("owned-stat-failed")
        namespace_path = SimpleNamespace(stat=stat_failure)

    class Process:
        name = "123"

        def __truediv__(self, suffix):
            assert suffix == "ns/net"
            return namespace_path

    def proc_root(path):
        assert path == "/proc"
        return SimpleNamespace(iterdir=lambda: iter([Process()]))

    monkeypatch.setattr(namespace, "Path", proc_root)
    commands, publications = [], []
    def command(argv):
        commands.append(argv)
        return json.dumps([{"ifname": name} for name in ("lo", namespace.PEER, namespace.TUNNEL)])
    monkeypatch.setattr(namespace, "command", command)
    monkeypatch.setattr(namespace, "link", lambda name: None)
    monkeypatch.setattr(namespace, "publish", lambda path, value: publications.append((path, value)))
    if process_state in {"exited", "gone"}:
        changed = namespace.retire()
        assert changed is True
        assert ["ip", "netns", "delete", namespace.NAMESPACE] in commands
        assert len(publications) == 1 and publications[0][1]["namespace_inode"] is None
    else:
        error = namespace.Refusal if process_state == "live" else OSError
        with pytest.raises(error):
            namespace.retire()
        assert commands == [] and publications == []


@pytest.mark.parametrize("outcome", ["gone", "persistent", "replacement", "alias", "host-probe", "namespace-probe", "delete-oserror"])
def test_retirement_accepts_only_verified_concurrent_veth_disappearance(tmp_path, monkeypatch, outcome):
    spec = importlib.util.spec_from_file_location("warp_retirement_race", ROLE / "files/namespace.py")
    namespace = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(namespace)
    owned = tmp_path / "namespace"
    owned.touch()
    monkeypatch.setattr(namespace, "NSFILE", owned)
    monkeypatch.setattr(namespace, "inspect", lambda: {"present": True, "record": {"schema": 2}})
    monkeypatch.setattr(namespace, "Path", lambda path: SimpleNamespace(iterdir=lambda: iter([])))
    publications = []
    deleting = False

    def command(argv):
        nonlocal deleting
        if argv == ["ip", "netns", "delete", namespace.NAMESPACE]:
            owned.unlink()
            if outcome == "replacement":
                owned.touch()
            elif outcome == "alias":
                owned.symlink_to(tmp_path / "missing")
            return ""
        if argv == ["ip", "link", "delete", namespace.HOST]:
            deleting = True
            if outcome == "delete-oserror":
                raise PermissionError("delete-denied")
            raise namespace.Refusal("namespace-command-failed")
        return json.dumps([{"ifname": "lo"}, {"ifname": namespace.PEER}])

    def link(name):
        assert name == namespace.HOST
        if deleting and outcome == "host-probe":
            raise namespace.Refusal("kernel-probe-failed")
        return {"ifindex": 42} if not deleting or outcome == "persistent" else None

    if outcome == "namespace-probe":
        def denied():
            raise PermissionError("namespace-probe-denied")
        monkeypatch.setattr(namespace, "NSFILE", SimpleNamespace(stat=owned.stat, lstat=denied))
    monkeypatch.setattr(namespace, "command", command)
    monkeypatch.setattr(namespace, "link", link)
    monkeypatch.setattr(namespace, "publish", lambda path, value: publications.append(value))
    if outcome == "gone":
        assert namespace.retire() is True
        assert publications == [{"schema": 2, "unit": "warp-svc.service", "namespace_inode": None,
                                 "host_ifindex": None, "peer_ifindex": None}]
    else:
        error = PermissionError if outcome in {"namespace-probe", "delete-oserror"} else namespace.Refusal
        reason = "kernel-probe-failed" if outcome == "host-probe" else None
        with pytest.raises(error, match=reason):
            namespace.retire()
        assert publications == []


def test_prepare_compensation_preserves_original_failure_after_veth_disappears(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("warp_prepare_race", ROLE / "files/namespace.py")
    namespace = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(namespace)
    owned = tmp_path / "namespace"
    monkeypatch.setattr(namespace, "NSFILE", owned)
    monkeypatch.setattr(namespace, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(namespace, "inspect", lambda: {"present": False, "record": None})
    monkeypatch.setattr(namespace, "publish", lambda path, value: None)
    host_present = True
    monkeypatch.setattr(namespace, "link", lambda name: {"ifindex": 42} if host_present else None)

    def command(argv):
        nonlocal host_present
        if argv == ["ip", "netns", "add", namespace.NAMESPACE]:
            owned.touch()
        elif argv == ["ip", "link", "set", namespace.PEER, "netns", namespace.NAMESPACE]:
            raise namespace.Refusal("prepare-failed")
        elif argv == ["ip", "netns", "delete", namespace.NAMESPACE]:
            owned.unlink()
        elif argv == ["ip", "link", "delete", namespace.HOST]:
            host_present = False
            raise namespace.Refusal("namespace-command-failed")
        return ""

    monkeypatch.setattr(namespace, "command", command)
    with pytest.raises(namespace.Refusal, match="prepare-failed"):
        namespace.prepare()
    assert not owned.exists() and not host_present
