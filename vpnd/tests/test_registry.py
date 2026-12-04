import asyncio
import fcntl
import os
from pathlib import Path
from types import SimpleNamespace
import pytest
from vpnd.commands import host
from vpnd.config import Context
from vpnd.state import Registry, Host, ipv4_limit
from vpnd.state.version import warn_on_skew
from vpnd import version
from concurrent.futures import ThreadPoolExecutor
import threading


def fake_ctx(root=Path("/repo"), explain=False):
    return Context(
        root,
        root / "ansible",
        root / "terraform/providers/upcloud",
        "prod",
        "upcloud",
        Path("/config/prod.secrets.sops.yaml"),
        Path("/tmp/vpn-prod.secrets.yaml"),
        Path("/config"),
        explain,
        True,
    )


def test_resolve_for_rejects_unknown_alias():
    reg = Registry()
    reg.upsert("prod1", Host("prod", "upcloud", "203.0.113.5"))
    with pytest.raises(ValueError, match="not in registry"):
        reg.resolve_for("ghost", "prod", "upcloud")


def test_resolve_for_rejects_env_or_provider_mismatch():
    reg = Registry()
    reg.upsert("box", Host("staging", "hetzner"))
    for env, provider in (("prod", "hetzner"), ("staging", "vultr")):
        with pytest.raises(ValueError):
            reg.resolve_for("box", env, provider)
    assert reg.resolve_for("box", "staging", "hetzner")


def test_ipv4_limit_rejection_table():
    for bad in ("all", "prod:*", "999.1.1.1", "", "203.0.113.5x", "prod:!tag"):
        with pytest.raises(ValueError):
            ipv4_limit("bad-host", Host("prod", "upcloud", bad))


def test_ipv4_limit_rejects_zero_padded_octets():
    with pytest.raises(ValueError):
        ipv4_limit("padded", Host("prod", "upcloud", "203.000.113.005"))


def test_ipv4_limit_accepts_literal():
    assert ipv4_limit("ok", Host("prod", "upcloud", "203.0.113.5")) == "203.0.113.5"


def test_ipv4_limit_requires_an_address():
    with pytest.raises(ValueError, match="no IPv4 limit address"):
        ipv4_limit("noip", Host("prod", "upcloud"))


def test_warn_on_skew_is_silent_when_versions_match(capsys):
    warn_on_skew("myhost", Host("prod", "upcloud", deployed_with=version()))
    assert not capsys.readouterr().err


def test_warn_on_skew_does_not_panic_on_mismatch(capsys):
    warn_on_skew("myhost", Host("prod", "upcloud", deployed_with="0.0.0-old"))
    assert "0.0.0-old" in capsys.readouterr().err


def test_warn_on_skew_is_silent_when_deployed_with_absent(capsys):
    warn_on_skew("myhost", Host("prod", "upcloud"))
    assert not capsys.readouterr().err


def test_production_registry_io_roundtrip_and_fail_closed_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(Registry, "path", staticmethod(lambda: tmp_path / "config/hosts.toml"))
    path = Registry.path()
    assert path.is_relative_to(tmp_path)
    assert not Registry.load().hosts
    host = Host("staging", "upcloud", "192.0.2.1", "2001:db8::1", "1.3.0")
    registry = Registry()
    for name in ("zeta", "alpha", "middle"):
        registry.upsert(name, host)
    registry.save()
    assert path.is_file()
    loaded = Registry.load()
    assert list(loaded.hosts) == ["alpha", "middle", "zeta"]
    assert loaded.get("alpha") == host
    loaded.upsert("alpha", Host("prod", "vultr"))
    removed = loaded.remove("middle")
    missing = loaded.remove("missing")
    assert removed is not None and missing is None
    loaded.save()
    loaded = Registry.load()
    assert (
        len(loaded.hosts) == 2
        and loaded.get("alpha").env == "prod"
        and loaded.get("alpha").ipv4 is None
    )
    Registry().save()
    assert not Registry.load().hosts
    path.write_text("invalid toml")
    with pytest.raises(ValueError):
        Registry.load()
    path.unlink()
    path.mkdir()
    with pytest.raises(OSError):
        Registry.load()
    with pytest.raises(OSError):
        registry.save()
    path.rmdir()
    running = threading.Event()
    running.set()

    def reader():
        count = 0
        while running.is_set():
            Registry.load()
            count += 1
        return count

    def writer(worker):
        for round in range(25):
            Registry({"worker": Host(f"env-{worker}-{round}", "upcloud")}).save()

    with ThreadPoolExecutor(max_workers=5) as pool:
        reading = pool.submit(reader)
        try:
            list(pool.map(writer, range(4)))
        finally:
            running.clear()
        assert reading.result() > 0
    assert path.stat().st_mode & 0o777 == 0o600
    assert len(Registry.load().hosts) == 1
    assert not [p for p in path.parent.iterdir() if ".tmp." in p.name or p.name.endswith(".tmp")]


def test_concurrent_host_adds_keep_both_records(tmp_path, monkeypatch):
    monkeypatch.setattr(Registry, "path", staticmethod(lambda: tmp_path / "config/hosts.toml"))
    both_loaded = threading.Barrier(2, timeout=2)
    save = Registry.save

    def save_after_the_other_writer(registry):
        try:
            both_loaded.wait()
        except threading.BrokenBarrierError:
            # Unlocked writers both get past the barrier with stale loads. A
            # locked writer waits alone until the timeout breaks the barrier,
            # and its peer then finds it broken; both go on to save.
            pass
        save(registry)

    monkeypatch.setattr(Registry, "save", save_after_the_other_writer)

    def add(name):
        args = SimpleNamespace(
            action="add", name=name, host_env="staging", host_provider="upcloud", ipv4=None, ipv6=None
        )
        asyncio.run(host.run(fake_ctx(), args))

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(add, ["one", "two"]))
    assert list(Registry.load().hosts) == ["one", "two"]
    lock = Registry.path().with_name("hosts.toml.lock")
    assert Registry.path().stat().st_mode & 0o777 == 0o600
    assert lock.stat().st_mode & 0o777 == 0o600
    # A corrupt registry fails the load inside the lock; the lock is released.
    Registry.path().write_text("invalid toml")
    with pytest.raises(ValueError), Registry.edit():
        pass
    descriptor = os.open(lock, os.O_RDWR)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(descriptor)
