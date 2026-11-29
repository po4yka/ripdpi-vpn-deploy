"""Per-node deploy inputs in the ops repository become the private files a deploy reads."""

from __future__ import annotations

import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/ops_deploy_inputs.py"
VALIDATOR = ROOT / "scripts/validate-ops-repo.py"
CONTEXTS = [
    {"user": "deploy", "host": "egress", "addr": "198.51.100.10", "laddr": "192.0.2.10", "lport": 22},
    {"user": "deploy", "host": "egress", "addr": "100.64.0.10", "laddr": "100.64.0.20", "lport": 22},
]


EXTRA = "ansible_host: 100.64.0.20\nansible_port: 22\nreality_self_steal_public_site_dir: sites/bundle-a\n"


@pytest.fixture
def ops(tmp_path: Path) -> Path:
    root = (tmp_path / "ops").resolve()
    (root / "config/inventories").mkdir(parents=True)
    (root / "config/inventories/current.ini").write_text(
        "[vpn]\nnode-a ansible_host=192.0.2.10 ansible_port=22 ansible_user=deploy"
        " ansible_ssh_private_key_file=/absent/operator-key\n\n[vpn-p0-self-steal]\nnode-a\n")
    site = root / "sites/bundle-a/site"
    site.mkdir(parents=True)
    (site / "index.html").write_text("<p>index</p>\n")
    (site / "404.html").write_text("<p>missing</p>\n")
    node = root / "config/deploy/node-a"
    node.mkdir(parents=True)
    (node / "ssh-contexts.json").write_text(json.dumps(CONTEXTS))
    (node / "extra-vars.yml").write_text(EXTRA)
    return root


def materialize(ops: Path, tmp_path: Path, alias: str = "node-a") -> tuple[subprocess.CompletedProcess[str], Path]:
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(ops), "--out", str(out), alias],
                            capture_output=True, text=True, check=False)
    return result, out


def test_inputs_become_private_files_with_absolute_site_paths(ops: Path, tmp_path: Path) -> None:
    result, out = materialize(ops, tmp_path)
    assert result.returncode == 0, result.stderr
    written = json.loads(result.stdout)
    assert written == {"ANSIBLE_EXTRA_VARS_FILE": str(out / "extra-vars.yml"),
                       "DEPLOY_SSH_CONTEXTS_FILE": str(out / "ssh-contexts.json")}
    for path in written.values():
        assert stat.S_IMODE(Path(path).stat().st_mode) == 0o600
    extra = yaml.safe_load((out / "extra-vars.yml").read_text())
    assert extra == {"ansible_host": "100.64.0.20", "ansible_port": 22,
                     "reality_self_steal_public_site_dir": str(ops / "sites/bundle-a")}
    assert json.loads((out / "ssh-contexts.json").read_text()) == {"node-a": CONTEXTS}
    assert "198.51.100.10" not in result.stdout + result.stderr


def test_extra_vars_are_optional_when_the_inventory_names_the_management_transport(ops: Path, tmp_path: Path) -> None:
    (ops / "config/deploy/node-a/extra-vars.yml").unlink()
    inventory = ops / "config/inventories/current.ini"
    inventory.write_text(inventory.read_text().replace(
        "ansible_user=deploy",
        "ansible_user=deploy inspection_transport_host=100.64.0.20 inspection_host_key_alias=192.0.2.10"))
    result, _ = materialize(ops, tmp_path)
    assert result.returncode == 0, result.stderr
    assert set(json.loads(result.stdout)) == {"DEPLOY_SSH_CONTEXTS_FILE"}


@pytest.mark.parametrize(("change", "finding"), [
    (lambda ops: (ops / "config/deploy/node-a/ssh-contexts.json").unlink(), "ssh-contexts.json: missing"),
    (lambda ops: (ops / "config/deploy/node-a/ssh-contexts.json").write_text(json.dumps(CONTEXTS[:1])),
     "not a valid list of 2-8 SSH contexts"),
    (lambda ops: (ops / "config/deploy/node-a/extra-vars.yml").write_text("reality_self_steal_public_site_dir: /srv/site\n"),
     "reality_self_steal_public_site_dir must name an existing sites/<bundle> directory"),
    (lambda ops: (ops / "config/deploy/node-a/extra-vars.yml").write_text("reality_self_steal_public_site_dir: sites/../x\n"),
     "must name an existing sites/<bundle> directory"),
    (lambda ops: (ops / "sites/bundle-a/site/404.html").unlink(), "requires regular site/index.html and site/404.html"),
    (lambda ops: (ops / "config/deploy/node-a/extra-vars.yml").write_text("vpn_secret_password: x\n"),
     "extra-vars.yml:"),
    (lambda ops: (ops / "config/deploy/node-a/extra-vars.yml").write_text("ansible_port: 22\nansible_port: 23\n"),
     "not valid YAML or has a repeated key"),
    (lambda ops: (ops / "config/deploy/node-a/notes.txt").write_text("x\n"), "unexpected files ['notes.txt']"),
    (lambda ops: (ops / "config/deploy/node-a/extra-vars.yml").write_text(EXTRA.replace("100.64.0.20", "100.64.0.21")),
     "contexts do not match the node's public and management addresses and SSH port"),
    (lambda ops: (ops / "config/deploy/node-a/extra-vars.yml").write_text(EXTRA.replace("ansible_port: 22", "ansible_port: 2222")),
     "contexts do not match the node's public and management addresses and SSH port"),
    (lambda ops: (ops / "config/deploy/node-a/extra-vars.yml").unlink(),
     "contexts do not match the node's public and management addresses and SSH port"),
    (lambda ops: (ops / "config/deploy/node-a/ssh-contexts.json").write_text('[{"user": "a", "user": "b"}]'),
     "not valid JSON or has a repeated key"),
    (lambda ops: ((ops / "config/deploy").rename(ops / "elsewhere"), (ops / "config/deploy").symlink_to(ops / "elsewhere")),
     "symbolic link on its path"),
])
def test_inputs_that_a_deploy_would_refuse_are_refused(ops: Path, tmp_path: Path, change, finding) -> None:
    change(ops)
    result, out = materialize(ops, tmp_path)
    assert result.returncode == 1
    assert finding in result.stderr
    assert list(out.iterdir()) == []
    assert "198.51.100.10" not in result.stderr


def test_unknown_alias_and_unsafe_output_directory_are_refused(ops: Path, tmp_path: Path) -> None:
    result, _ = materialize(ops, tmp_path, alias="node-z")
    assert result.returncode == 1 and "config/deploy/node-z: not a vpn host of an inventory" in result.stderr
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    shared.chmod(0o755)
    refused = subprocess.run([sys.executable, str(SCRIPT), "--root", str(ops), "--out", str(shared), "node-a"],
                             capture_output=True, text=True, check=False)
    assert refused.returncode == 2 and "empty private directory" in refused.stderr


def test_ops_repository_validator_reports_refused_deploy_inputs(ops: Path) -> None:
    for item in (ROOT / "templates/ops-repo").iterdir():
        if item.is_file():
            (ops / item.name).write_bytes(item.read_bytes())
    (ops / "upstream.lock").write_text("repository=https://github.com/po4yka/ripdpi-vpn-deploy\nrevision=" + "a" * 40 + "\n")
    (ops / "catalog.json").write_text(json.dumps({"credentials": []}))
    clean = subprocess.run([sys.executable, str(VALIDATOR), str(ops)], capture_output=True, text=True, check=False)
    assert clean.returncode == 0, clean.stderr
    (ops / "config/deploy/node-b").mkdir()
    refused = subprocess.run([sys.executable, str(VALIDATOR), str(ops)], capture_output=True, text=True, check=False)
    assert refused.returncode == 1
    assert "config/deploy/node-b: not a vpn host of an inventory" in refused.stderr
