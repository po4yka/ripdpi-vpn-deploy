"""Regression coverage for the apt pin drift check, using recorded archive excerpts."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check-apt-pin-drift.py"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "apt-pin-drift"


def _load():
    spec = importlib.util.spec_from_file_location("apt_pin_drift", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


drift = _load()


def _archive(url: str) -> str:
    recorded = {
        drift.POCKETS["noble"][1][1]: "noble-security.Packages",
        drift.POCKETS["trixie"][0][1]: "trixie-security.Packages",
    }
    name = recorded.get(url)
    return (FIXTURES / name).read_text(encoding="utf-8") if name else ""


def _tree(tmp_path: Path, role: str, task: str, defaults: str = "") -> Path:
    tasks = tmp_path / "ansible" / "roles" / role / "tasks"
    tasks.mkdir(parents=True)
    (tasks / "main.yml").write_text(task, encoding="utf-8")
    if defaults:
        (tasks.parent / "defaults").mkdir()
        (tasks.parent / "defaults" / "main.yml").write_text(defaults, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("older", "newer"),
    [
        ("2.9.0-1", "2.9.0-1ubuntu0.1"),
        ("1.0~rc1-1", "1.0-1"),
        ("2.0-1", "1:1.0-1"),
        ("1.26.3-3+deb13u2", "1.26.3-3+deb13u12"),
        ("4.10.3-2", "4.10.3-2ubuntu1"),
        ("1.9-1", "1.10-1"),
    ],
)
def test_compare_versions_orders_dpkg_versions(older: str, newer: str) -> None:
    assert drift.compare_versions(older, newer) < 0
    assert drift.compare_versions(newer, older) > 0
    assert drift.compare_versions(newer, newer) == 0


def test_parse_packages_keeps_newest_version_per_package() -> None:
    text = "Package: a\nVersion: 1.0-1\n\nPackage: a\nVersion: 1.0-1ubuntu0.1\n\nPackage: b\nVersion: 2\n"
    assert drift.parse_packages(text) == {"a": "1.0-1ubuntu0.1", "b": "2"}


def test_stale_ubuntu_pin_reports_package_pin_and_pocket_version() -> None:
    pins = [("tls.yml", "noble", "certbot", "2.9.0-1")]
    assert drift.find_drift(pins, _archive) == [
        "tls.yml: certbot=2.9.0-1 (noble) lags noble-security 2.9.0-1ubuntu0.1"
    ]


def test_current_and_unlisted_pins_pass() -> None:
    pins = [
        ("tls.yml", "noble", "certbot", "2.9.0-1ubuntu0.1"),
        ("tls.yml", "noble", "python3-certbot", "2.9.0-1ubuntu0.1"),
        ("origin.yml", "trixie", "nginx-common", "1.26.3-3+deb13u12"),
        ("origin.yml", "trixie", "unlisted", "1.0-1"),
    ]
    assert drift.find_drift(pins, _archive) == []


def test_repository_pins_are_discovered_with_their_release() -> None:
    pins = {(release, package) for _, release, package, _ in drift.discover_pins(REPO_ROOT)}
    assert ("noble", "certbot") in pins
    assert ("noble", "python3-jsonschema") in pins
    assert ("trixie", "python3-jsonschema") in pins
    assert ("trixie", "nginx") in pins
    assert ("trixie", "squid") in pins
    assert not any(package in {"tailscale", "cloudflare-warp"} for _, package in pins)


def test_discovery_resolves_role_default_templates(tmp_path: Path) -> None:
    root = _tree(
        tmp_path,
        "payload_origin",
        "- ansible.builtin.apt:\n    name: ['nginx={{ v }}', curl]\n",
        "v: '1.26.3-3+deb13u2'\n",
    )
    assert drift.discover_pins(root) == [
        ("ansible/roles/payload_origin/tasks/main.yml", "trixie", "nginx", "1.26.3-3+deb13u2")
    ]


def test_unclassified_role_pin_cannot_run(tmp_path: Path) -> None:
    root = _tree(tmp_path, "new-role", "- ansible.builtin.apt:\n    name: 'curl=1.0-1'\n")
    with pytest.raises(drift.CheckError, match="classify role new-role"):
        drift.discover_pins(root)


def test_main_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    root = _tree(tmp_path, "nginx-xhttp", "- ansible.builtin.apt:\n    name: ['certbot=2.9.0-1']\n")
    monkeypatch.setattr(drift, "fetch_index", _archive)
    assert drift.main(["--root", str(root)]) == 1
    assert "certbot=2.9.0-1 (noble) lags noble-security 2.9.0-1ubuntu0.1" in capsys.readouterr().out

    def unreachable(url: str) -> str:
        raise drift.CheckError(f"cannot fetch {url}")

    monkeypatch.setattr(drift, "fetch_index", unreachable)
    assert drift.main(["--root", str(root)]) == 2
