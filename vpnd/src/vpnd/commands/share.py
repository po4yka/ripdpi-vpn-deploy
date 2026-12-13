"""Issue an opaque-token recipient handoff without exposing bearer URLs."""

import asyncio
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
import fcntl
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory
from vpnd.text import trim_whitespace
from vpnd.pages import qr, recipient
from vpnd.pages.generation import generation
from vpnd.protected_file import open_private, write_private
from vpnd.runner import make
from vpnd.secrets import Secrets
from . import StopSignals


@dataclass
class SubUrls:
    subscription_url: str
    singbox_deeplink: str
    qr_singbox: str
    qr_uri: str


def urlencode(value):
    return "".join(
        chr(b) if (48 <= b <= 57 or 65 <= b <= 90 or 97 <= b <= 122) else f"%{b:02X}"
        for b in value.encode("utf-8")
    )


def build_sub_urls(base, segment):
    url = f"{base}/sub/{segment}"
    singbox = "sing-box://import-remote-profile?url=" + urlencode(url)
    return SubUrls(url, singbox, singbox, url)


def validate_token(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token):
        raise ValueError(
            "token must contain 16 to 64 base64url characters [A-Za-z0-9_-]"
        )


def load_token_file(path):
    with open_private(path) as handle:
        return handle.read().decode("utf-8")


def read_token(args):
    if args.token_stdin:
        token = sys.stdin.read()
        source = "stdin"
    elif args.token_file:
        token = load_token_file(args.token_file)
        source = "token file"
    else:
        raise ValueError("provide --token-stdin or --token-file")
    token = trim_whitespace(token)
    try:
        validate_token(token)
    except ValueError as error:
        raise ValueError(f"invalid token from {source}: {error}") from error
    return token


def per_platform_apps():
    return [
        recipient.AppCard(
            "iOS", recipient.Link("App Store", "https://apps.apple.com/app/sing-box/id6451272673")
        ),
        recipient.AppCard(
            "Android",
            recipient.Link("Google Play", "https://play.google.com/store/apps/details?id=io.nekohasekai.sfa"),
            [recipient.Link("GitHub Releases", "https://github.com/SagerNet/sing-box/releases")],
        ),
        recipient.AppCard(
            "macOS / Windows / Linux",
            recipient.Link("Installation instructions", "https://sing-box.sagernet.org/installation/package-manager/"),
        ),
    ]


@contextmanager
def authority_lock(name):
    fd = os.open(name, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600):
            raise ValueError("unsafe subscription authority lock")
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        yield info
    finally:
        os.close(fd)


@contextmanager
def authority(path):
    parent = path.parent.stat()
    if parent.st_uid != os.getuid() or parent.st_mode & 0o022:
        raise ValueError("subscription authority directory must be owner-controlled")
    with ExitStack() as stack:
        locks = {}
        for suffix in (".device-operation.lock", ".new-client.lock"):
            name = path.with_name(path.name + suffix)
            locks[name] = stack.enter_context(authority_lock(name))

        def version():
            if any(not os.path.samestat(info, name.lstat()) for name, info in locks.items()):
                raise ValueError("subscription authority lock changed")
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
                raise ValueError("unsafe subscription authority")
            return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

        before = version()

        def check():
            if version() != before:
                raise ValueError("subscription authority changed during handoff")

        yield check


async def run(ctx, args):
    make.validate_kv("CLIENT", args.client)
    out = Path(args.out) if args.out else ctx.root / "share" / args.client
    if not args.out and out.resolve() != ctx.root.resolve() / "share" / args.client:
        raise ValueError("the default share output must stay inside its own directory")
    if ctx.explain:
        for target in ("_share-authority", "decrypt"):
            await make.target(ctx, target).run(True)
        print("→ would emit: format-specific recipient bundle and optional QR", file=sys.stderr)
        return await make.target(ctx, "clean").run(True)
    token = read_token(args)
    result = await make.target(ctx, "_share-authority").capture()
    source = (ctx.root / result.stdout.removesuffix("\n")).absolute()
    make.validate_kv("SECRETS_FILE", source)
    ctx.secrets_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    error = None
    with StopSignals() as stop, authority(source) as check, TemporaryDirectory(dir=ctx.secrets_file.parent) as tmp:
        ctx = replace(ctx, sops_file=source, secrets_file=Path(tmp) / "secrets.yaml")
        try:
            await make.target(ctx, "decrypt").arg(f"SOPS_FILE={source}").capture()
            stop.check()
            await publish(ctx, args, out, token, check, stop)
            stop.check()
        except (Exception, asyncio.CancelledError) as outcome:
            error = stop.outcome(outcome)
        await stop.cleanup(ctx, error)
    return 0


async def publish(ctx, args, out, token, check, stop):
    ctx.secure_secrets_file()
    secrets = Secrets.load(ctx.secrets_file)
    profile, base, sub_host, digest = secrets.require_subscription_grant(args.client, token)
    urls = build_sub_urls(base, token)
    singbox = None
    if profile == "singbox":
        command = make.target_with(ctx, "emit-singbox", [("CLIENT", args.client)])
        result = await command.env("VPN_SUBSCRIPTION_GRANT", digest).sensitive(digest).capture(False)
        singbox = secrets.verified_singbox(args.client, result.stdout)
    deep = "ripdpi://import?sub=" + urlencode(urls.subscription_url) if profile == "ripdpi" else ""
    page = recipient.render(
        recipient.RecipientCtx(
            args.client,
            sub_host,
            ctx.env,
            ctx.provider,
            urls.subscription_url,
            urls.singbox_deeplink if singbox else "",
            deep,
            per_platform_apps() if singbox else [],
            include_qr=args.qr,
        )
    )

    image = "qr-ripdpi.svg" if deep else "qr.svg"

    def check_authority():
        stop.check()
        current = Secrets.load(ctx.secrets_file)
        current.require_subscription_grant(args.client, token)
        if current != secrets:
            raise ValueError("subscription authority changed during handoff")
        check()

    with generation(out, check_authority) as published:
        if singbox:
            write_private(published / "config.singbox.json", singbox)
        if args.qr:
            qr.write_svg(urls.qr_uri if args.type == "uri" else deep or urls.qr_singbox, published / image)
        write_private(published / "index.html", page.encode())
    print(
        f"\nshare bundle: {published}\n  subscription URL: inside the private page\n  local page: {published / 'index.html'}"
    )
    if args.qr:
        print(f"  QR (svg): {published / image}")
    print("\n  The subscription URL serves configuration. Publish the page separately for browser access.")
    return 0
