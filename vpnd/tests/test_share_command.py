import asyncio
import fcntl
import io
import os
import re
from html import unescape
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
import pytest
import yaml
from artifact_helpers import SAMPLE, SHARE_TOKEN, with_grant, scaffold, context, private, cli, share_makefile
from vpnd.commands import share
from vpnd.pages import qr


def setup(root, contents=None):
    scaffold(root)
    ctx = context(root)
    private(ctx.sops_file, with_grant(contents or SAMPLE))
    private(root / "token", SHARE_TOKEN + "\n")
    share_makefile(root)
    return ctx


def args(root, out=None):
    return SimpleNamespace(
        client="phone",
        qr=True,
        type="app",
        out=out,
        token_stdin=False,
        token_file=root / "token",
    )


@pytest.mark.parametrize("qr_type", ["app", "uri"])
def test_share_generates_a_bundle_for_a_canonical_xray_client(tmp_path, monkeypatch, qr_type):
    qr_targets = {}
    write_svg = qr.write_svg

    def record_qr_target(value, path):
        qr_targets[path.name] = value
        write_svg(value, path)

    monkeypatch.setattr(qr, "write_svg", record_qr_target)
    ctx = setup(
        tmp_path, SAMPLE + "\nsubscription:\n  server_name: sub.example.com\n  port: 8444\n"
    )
    out = tmp_path / "bundle"
    out.mkdir()
    out.chmod(0o755)
    stale = ["config.singbox.tmp", "index.tmp", "qr.tmp", "qr-ripdpi.tmp"]
    for name in stale:
        (out / name).write_text("interrupted old write")
    options = args(tmp_path, out)
    options.type = qr_type
    asyncio.run(share.run(ctx, options))
    current = out / "current"
    assert (current / "config.singbox.json").read_text() == '{"outbounds":[]}\n'
    page = (current / "index.html").read_text()
    assert "ripdpi://" not in page and "qr-ripdpi.svg" not in page
    assert "phone" in page and f"https://sub.example.com:8444/sub/{SHARE_TOKEN}" in page
    link = re.search(r'href="(sing-box://[^"]+)"', page)
    assert link is not None
    target = parse_qs(urlsplit(unescape(link.group(1))).query)["url"][0]
    assert target == f"https://sub.example.com:8444/sub/{SHARE_TOKEN}"
    assert qr_targets["qr.svg"] == (target if qr_type == "uri" else unescape(link.group(1)))
    assert out.stat().st_mode & 0o777 == 0o755
    assert current.stat().st_mode & 0o777 == 0o700
    for name in ["config.singbox.json", "index.html", "qr.svg"]:
        assert (current / name).stat().st_mode & 0o777 == 0o600
    for name in stale:
        assert (out / name).read_text() == "interrupted old write"
    assert len(list(out.iterdir())) == 6


def test_invalid_tokens_from_stdin_and_file_fail_before_emission(tmp_path):
    setup(tmp_path)
    share_makefile(tmp_path, "touch emitted")
    for source in ["stdin", "token file"]:
        for token in ["", " \n\t", "a" * 15, "a" * 65, "token/invalid", "token<script>", "токен"]:
            private(tmp_path / "token", token)
            option = (
                ["--token-stdin"] if source == "stdin" else ["--token-file", tmp_path / "token"]
            )
            out = cli(tmp_path, "share", "phone", *option, input=token)
            assert out.returncode != 0 and source in out.stderr
            assert not (tmp_path / "emitted").exists() and not (tmp_path / "share").exists()


@pytest.mark.parametrize("fault", ["other", "legacy", "prefix", "duplicate", "expired", "revoked", "inactive",
                                   "format", "format-drift", "expiry-drift"])
def test_share_checks_full_grant_before_emitting_any_artifact(tmp_path, fault):
    ctx = setup(tmp_path)
    data = yaml.safe_load(ctx.sops_file.read_text())
    registry = data["client_registry"]
    entry = registry["phone"]
    digest = entry["token_sha256"]
    if fault == "other":
        registry["other"] = registry.pop("phone")
    elif fault == "legacy":
        del entry["token_sha256"]
    elif fault == "prefix":
        entry["token_sha256"] = digest[:8] + "0" * 56
    elif fault == "duplicate":
        registry["other"] = dict(entry)
    elif fault == "expired":
        entry["token_expires"] = "2000-01-01T00:00:00Z"
    elif fault == "revoked":
        data["subscription"] = {"revoked_tokens": [digest.upper()]}
    elif fault == "format":
        entry["delivery_options"]["format"] = "native"
    elif fault == "format-drift":
        entry["formats"] = ["ripdpi"]
    elif fault == "expiry-drift":
        entry["delivery_options"]["expires"] = "2000-01-01T00:00:00Z"
    else:
        entry["status"] = "revoked"
    private(ctx.sops_file, yaml.safe_dump(data))
    share_makefile(tmp_path, "touch emitted")
    with pytest.raises(ValueError, match="grant") as error:
        asyncio.run(share.run(ctx, args(tmp_path)))
    assert SHARE_TOKEN not in str(error.value) and digest not in str(error.value)
    assert not (tmp_path / "emitted").exists() and not (tmp_path / "share").exists()


@pytest.mark.parametrize("origin", [None, "", " ", "http://example.test", "https://user@host",
                                     "https://host/path", "https://host?query", "https://host#fragment"])
def test_missing_or_unsafe_grant_origin_fails_before_creating_a_bundle(tmp_path, origin):
    ctx = setup(tmp_path)
    private(ctx.sops_file, with_grant(SAMPLE, origin=origin))
    with pytest.raises(ValueError, match="subscription origin"):
        asyncio.run(share.run(ctx, args(tmp_path)))
    assert not (tmp_path / "share").exists()


@pytest.mark.parametrize("output", ['{"outbounds":[{"tag":"different"}]}', "not-json"])
def test_share_rejects_mismatched_emitter_output_before_switch(tmp_path, output):
    ctx = setup(tmp_path)
    asyncio.run(share.run(ctx, args(tmp_path)))
    current = tmp_path / "share/phone/current"
    old = current.resolve()
    share_makefile(tmp_path, f"printf '%s\\n' '{output}'")
    with pytest.raises(ValueError, match="profile differs"):
        asyncio.run(share.run(ctx, args(tmp_path)))
    assert current.resolve() == old
    assert (current / "config.singbox.json").read_text() == '{"outbounds":[]}\n'


def test_failed_qr_publication_removes_its_temp_file(tmp_path):
    path = tmp_path / "qr.svg"
    path.mkdir()
    with pytest.raises(OSError):
        qr.write_svg("sensitive-payload", path)
    assert len(list(tmp_path.iterdir())) == 1 and path.is_dir()


def test_cli_bundle_artifacts_are_private_even_with_permissive_umask(tmp_path):
    setup(tmp_path)
    out = tmp_path / "bundle"
    old = os.umask(0o022)
    try:
        output = cli(
            tmp_path, "share", "phone", "--qr", "--token-file", tmp_path / "token", "--out", out
        )
    finally:
        os.umask(old)
    assert output.returncode == 0, output.stderr
    assert out.stat().st_mode & 0o777 == 0o700
    assert SHARE_TOKEN not in output.stdout + output.stderr
    assert str((out / "current").resolve()) in output.stdout
    for name in ["config.singbox.json", "index.html", "qr.svg"]:
        assert (out / "current" / name).stat().st_mode & 0o777 == 0o600
    assert len(list((out / "current").iterdir())) == 3


def test_token_file_gate_rejects_symlink(tmp_path):
    private(tmp_path / "real-token", "tok")
    (tmp_path / "link-token").symlink_to(tmp_path / "real-token")
    with pytest.raises((ValueError, OSError)):
        share.load_token_file(tmp_path / "link-token")


def test_token_file_gate_rejects_loose_mode(tmp_path):
    path = private(tmp_path / "token", "tok")
    path.chmod(0o644)
    with pytest.raises(ValueError, match="0600"):
        share.load_token_file(path)


def test_token_file_gate_accepts_0600_raw(tmp_path):
    assert share.load_token_file(private(tmp_path / "token", "  tok-value \n")) == "  tok-value \n"


def test_token_trim_preserves_rejected_control_separators(tmp_path, monkeypatch):
    from vpnd.text import WHITE_SPACE

    for source in ["stdin", "file"]:
        values = args(tmp_path)
        values.token_stdin = source == "stdin"
        for character in ["\x1c", "\x1d", "\x1e", "\x1f"]:
            for text in [character + SHARE_TOKEN, SHARE_TOKEN + character]:
                if source == "stdin":
                    monkeypatch.setattr("sys.stdin", io.StringIO(text))
                else:
                    private(tmp_path / "token", text)
                with pytest.raises(ValueError, match="invalid token"):
                    share.read_token(values)
        if source == "stdin":
            monkeypatch.setattr("sys.stdin", io.StringIO(WHITE_SPACE + SHARE_TOKEN + WHITE_SPACE))
        else:
            private(tmp_path / "token", WHITE_SPACE + SHARE_TOKEN + WHITE_SPACE)
        assert share.read_token(values) == SHARE_TOKEN


@pytest.mark.parametrize('profile', ['ripdpi', 'singbox'])
@pytest.mark.parametrize('port', [8444, 9444])
def test_share_uses_the_publisher_not_the_local_host_or_listener(tmp_path, port, profile, monkeypatch):
    ctx = setup(tmp_path)
    origin = f'https://publisher.example.com:{port}'
    private(ctx.sops_file, with_grant(SAMPLE + '\nsubscription:\n  server_name: worker.example.com\n',
                                         profile=profile, origin=origin))
    (tmp_path / 'ansible/inventory/generated.ini').write_text('[vpn-profile]\nfixture-node\n')
    (tmp_path / 'ansible/group_vars/vpn-profile.yml').write_text('subscription_port: 10444\n')
    (tmp_path / 'scripts/terraform-env.sh').unlink()
    targets = []
    original = qr.write_svg
    def capture(value, path):
        targets.append(value)
        original(value, path)
    monkeypatch.setattr(qr, 'write_svg', capture)
    options = args(tmp_path)
    options.type = 'uri'
    asyncio.run(share.run(ctx, options))
    page = (tmp_path / 'share/phone/current/index.html').read_text()
    assert targets == [f'{origin}/sub/{SHARE_TOKEN}']
    assert targets[0] in page and 'worker.example.com' not in page


def test_explicit_port_wins_and_bad_port_refuses_before_emission(tmp_path):
    ctx = setup(tmp_path)
    private(ctx.sops_file, with_grant(SAMPLE, origin='https://sub.example.com'))
    (tmp_path / 'scripts/terraform-env.sh').unlink()
    asyncio.run(share.run(ctx, args(tmp_path)))
    assert f'https://sub.example.com/sub/{SHARE_TOKEN}' in (tmp_path / 'share/phone/current/index.html').read_text()
    private(ctx.sops_file, with_grant(SAMPLE, origin='https://sub.example.com:65536'))
    share_makefile(tmp_path, "touch emitted")
    with pytest.raises(ValueError, match='1..65535'):
        asyncio.run(share.run(ctx, args(tmp_path)))
    assert not (tmp_path / 'emitted').exists()


def test_share_refuses_a_revoked_grant_even_when_cached_plaintext_is_active(tmp_path):
    ctx = setup(tmp_path)
    cached = with_grant(SAMPLE, profile="ripdpi")
    private(ctx.secrets_file, cached)
    data = yaml.safe_load(cached)
    data["client_registry"]["phone"]["status"] = "revoked"
    private(ctx.sops_file, yaml.safe_dump(data))
    with pytest.raises(ValueError, match="no active subscription grant"):
        asyncio.run(share.run(ctx, args(tmp_path)))
    assert ctx.secrets_file.read_text() == cached and not (tmp_path / "share").exists()
    assert list(ctx.secrets_file.parent.iterdir()) == [ctx.secrets_file]


def test_share_holds_both_writer_locks_through_the_switch(tmp_path, monkeypatch):
    ctx = setup(tmp_path)
    replace = os.replace
    locks = [private(tmp_path / ("encrypted." + name + ".lock"), "")
             for name in ("device-operation", "new-client")]
    switches = []

    def try_writers(src, dest, **kwargs):
        if dest == "current":
            for lock in locks:
                with lock.open("rb+") as writer, pytest.raises(BlockingIOError):
                    fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            switches.append(dest)
        replace(src, dest, **kwargs)

    monkeypatch.setattr(os, "replace", try_writers)
    asyncio.run(share.run(ctx, args(tmp_path)))
    assert switches == ["current"]
    for lock in locks:
        with lock.open("rb+") as writer:
            fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with pytest.raises(BlockingIOError):
                asyncio.run(share.run(ctx, args(tmp_path)))


@pytest.mark.parametrize("change", ["revoked", "publisher", "snapshot", "last-moment"])
def test_authority_change_during_render_keeps_the_previous_bundle(tmp_path, monkeypatch, change):
    ctx = setup(tmp_path)
    asyncio.run(share.run(ctx, args(tmp_path)))
    current = tmp_path / "share/phone/current"
    old = current.resolve()
    render = os.symlink if change == "last-moment" else qr.write_svg

    def change_during_render(value, path, **kwargs):
        render(value, path, **kwargs)
        source = ctx.sops_file
        if change == "snapshot":
            source, = ctx.secrets_file.parent.glob("*/secrets.yaml")
        data = yaml.safe_load(source.read_text())
        entry = data["client_registry"]["phone"]
        if change != "publisher":
            data["subscription"] = {"revoked_tokens": [entry["token_sha256"].upper()]}
        else:
            entry["subscription_origin"] = "https://different.example.com"
        private(source, yaml.safe_dump(data))

    if change == "last-moment":
        monkeypatch.setattr(os, "symlink", change_during_render)
    else:
        monkeypatch.setattr(qr, "write_svg", change_during_render)
    with pytest.raises(ValueError, match="no active subscription grant|authority changed"):
        asyncio.run(share.run(ctx, args(tmp_path)))
    assert current.resolve() == old and set(current.parent.iterdir()) == {current, old}


def test_refresh_without_qr_removes_old_token_images(tmp_path):
    ctx = setup(tmp_path)
    options = args(tmp_path)
    asyncio.run(share.run(ctx, options))
    out = tmp_path / 'share/phone/current'
    old = out.resolve()
    assert (out / 'qr.svg').exists()
    private(tmp_path / 'token', 'R' * 64)
    private(ctx.sops_file, with_grant(SAMPLE, 'R' * 64))
    options.qr = False
    asyncio.run(share.run(ctx, options))
    page = (out / 'index.html').read_text()
    assert not old.exists() and out.resolve() != old
    assert 'R' * 64 in page and SHARE_TOKEN not in page
    assert '<img ' not in page
    assert not (out / 'qr.svg').exists() and not (out / 'qr-ripdpi.svg').exists()


@pytest.mark.parametrize('failure', ['page', 'activation'])
def test_interrupted_regeneration_keeps_one_complete_prior_bundle(tmp_path, monkeypatch, failure):
    ctx = setup(tmp_path)
    options = args(tmp_path)
    asyncio.run(share.run(ctx, options))
    root = tmp_path / 'share/phone'
    current = root / 'current'
    before = {item.name: item.read_bytes() for item in current.iterdir()}
    old = current.resolve()
    private(tmp_path / 'token', 'R' * 64)
    private(ctx.sops_file, with_grant(SAMPLE, 'R' * 64))
    write = share.write_private
    replace = os.replace

    def interrupt_page(path, payload):
        if path.name == 'index.html':
            assert (path.parent / 'qr.svg').read_bytes() != before['qr.svg']
            raise OSError('page failure')
        write(path, payload)

    def interrupt_activation(src, dest, **kwargs):
        if dest == 'current':
            raise OSError('activation failure')
        replace(src, dest, **kwargs)

    if failure == 'page':
        monkeypatch.setattr(share, 'write_private', interrupt_page)
    else:
        monkeypatch.setattr(os, 'replace', interrupt_activation)
    with pytest.raises(OSError, match=failure):
        asyncio.run(share.run(ctx, options))
    assert current.resolve() == old
    assert set(root.iterdir()) == {current, old}
    assert {item.name: item.read_bytes() for item in current.iterdir()} == before


@pytest.mark.parametrize("failure", ["sync", "cleanup"])
def test_committed_generation_is_reconciled_after_interrupted_cleanup(tmp_path, monkeypatch, failure):
    ctx = setup(tmp_path)
    options = args(tmp_path)
    asyncio.run(share.run(ctx, options))
    root = tmp_path / "share/phone"
    current = root / "current"
    old = current.resolve()
    unrelated = root / ("generation-" + "f" * 32)
    unrelated.mkdir(mode=0o700)
    private(unrelated / "index.html", "unmanaged")
    sync, unlink = os.fsync, os.unlink

    def fail_after_switch(fd):
        if os.path.samestat(os.fstat(fd), root.stat()) and current.resolve() != old:
            raise OSError("directory sync failed")
        sync(fd)

    def fail_retire(path, *, dir_fd=None):
        if dir_fd is not None and os.path.samestat(os.fstat(dir_fd), old.stat()):
            raise OSError("retire failed")
        unlink(path, dir_fd=dir_fd)

    with monkeypatch.context() as change:
        if failure == "sync":
            change.setattr(os, "fsync", fail_after_switch)
        else:
            change.setattr(os, "unlink", fail_retire)
        with pytest.raises(RuntimeError, match="bundle activated") as error:
            asyncio.run(share.run(ctx, options))
    active = current.resolve()
    assert active != old and str(active) in str(error.value)
    assert old.is_dir() and (active / "index.html").is_file()
    if failure == "cleanup":
        retained = old.rename(root / "retained")
        old.mkdir(mode=0o700)
        private(old / "index.html", "replacement")
        with pytest.raises(ValueError, match="unsafe retired bundle"):
            asyncio.run(share.run(ctx, options))
        assert current.resolve() == active and (old / "index.html").read_text() == "replacement"
        old.rename(tmp_path / "replacement")
        retained.rename(old)
    asyncio.run(share.run(ctx, options))
    assert not old.exists() and not active.exists()
    assert set(root.iterdir()) == {unrelated, current, current.resolve()}
    assert (unrelated / "index.html").read_text() == "unmanaged"


def test_ripdpi_grant_emits_only_its_own_import_without_xray_or_singbox(tmp_path):
    ctx = setup(tmp_path)
    private(ctx.sops_file, with_grant('subscription:\n  server_name: sub.example.com\n  port: 443\n',
                                         profile='ripdpi'))
    share_makefile(tmp_path, "exit 1")
    asyncio.run(share.run(ctx, args(tmp_path)))
    current = tmp_path / 'share/phone/current'
    assert {item.name for item in current.iterdir()} == {'index.html', 'qr-ripdpi.svg'}
    page = (current / 'index.html').read_text()
    assert 'ripdpi://import?sub=' in page and 'qr-ripdpi.svg' in page
    assert 'sing-box' not in page and 'qr.svg' not in page


def test_share_refuses_current_link_outside_the_bundle(tmp_path):
    ctx = setup(tmp_path)
    out = tmp_path / 'bundle'
    out.mkdir()
    foreign = tmp_path / 'foreign'
    foreign.mkdir()
    retained = private(foreign / 'index.html', 'keep')
    (out / 'current').symlink_to(foreign)
    with pytest.raises(ValueError, match='target'):
        asyncio.run(share.run(ctx, args(tmp_path, out)))
    assert retained.read_text() == 'keep'


def test_share_refuses_foreign_qr_symlink_without_deleting_target(tmp_path):
    ctx = setup(tmp_path)
    out = tmp_path / 'bundle'
    out.mkdir()
    target = private(tmp_path / 'retained.svg', 'retained')
    (out / 'qr.svg').symlink_to(target)
    options = args(tmp_path, out)
    options.qr = False
    with pytest.raises(ValueError, match='symlink'):
        asyncio.run(share.run(ctx, options))
    assert target.read_text() == 'retained'
    assert not (out / 'index.html').exists()


def test_share_default_output_allows_symlinked_root_and_refuses_escaped_share_dir(tmp_path):
    real_root = tmp_path / 'real-root'
    real_root.mkdir()
    setup(real_root)
    link_root = tmp_path / 'link-root'
    link_root.symlink_to(real_root)
    ctx = context(link_root)
    private(ctx.secrets_file, with_grant(SAMPLE))
    options = args(real_root)
    options.qr = False
    asyncio.run(share.run(ctx, options))
    assert (real_root / 'share/phone/current/index.html').is_file()

    outside = tmp_path / 'outside'
    outside.mkdir()
    escaped_root = tmp_path / 'escaped-root'
    escaped_root.mkdir()
    setup(escaped_root)
    (escaped_root / 'share').symlink_to(outside)
    escaped_ctx = context(escaped_root)
    private(escaped_ctx.secrets_file, SAMPLE)
    with pytest.raises(ValueError, match='stay inside its own directory'):
        asyncio.run(share.run(escaped_ctx, args(escaped_root)))
    assert list(outside.iterdir()) == []
