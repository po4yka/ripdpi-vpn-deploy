"""Issue an opaque-token recipient handoff without exposing bearer URLs."""

import asyncio
from dataclasses import dataclass
from pathlib import Path
import re
import sys
from vpnd.text import trim_whitespace
from vpnd.pages import qr, recipient
from vpnd.pages.generation import generation
from vpnd.protected_file import open_private, write_private
from vpnd.runner import make
from vpnd.runner import Cmd, terraform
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


async def subscription_port(ctx, secrets):
    port = secrets.subscription_port()
    if port is None:
        host = await (
            terraform.base(ctx).args(["output", "-raw", "server_hostname"])
            .describe("resolve the subscription inventory host").capture(False)
        )
        name = host.stdout.strip()
        if not name:
            raise ValueError("missing subscription inventory host")
        result = await (
            Cmd.new(sys.executable)
            .args([ctx.root / "scripts/resolve-subscription-port.py", "--host", name])
            .describe("resolve the effective subscription listener port").capture(False)
        )
        try:
            port = int(result.stdout.strip())
        except ValueError:
            raise ValueError("invalid effective subscription port") from None
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("subscription port must be in 1..65535")
    return port


async def run(ctx, args):
    make.validate_kv("CLIENT", args.client)
    out = Path(args.out) if args.out else ctx.root / "share" / args.client
    if not args.out and out.resolve() != ctx.root.resolve() / "share" / args.client:
        raise ValueError("the default share output must stay inside its own directory")
    token = None if ctx.explain else read_token(args)
    if ctx.secrets_file.is_file():
        return await publish(ctx, args, out, token)
    error = None
    with StopSignals() as stop:
        try:
            await make.target(ctx, "decrypt").run(ctx.explain)
            stop.check()
            await publish(ctx, args, out, token)
            stop.check()
        except (Exception, asyncio.CancelledError) as outcome:
            error = stop.outcome(outcome)
        await stop.cleanup(ctx, error)
    return 0


async def publish(ctx, args, out, token):
    ctx.secure_secrets_file()
    if ctx.explain:
        print("→ would emit: format-specific recipient bundle and optional QR", file=sys.stderr)
        return 0
    secrets = Secrets.load(ctx.secrets_file)
    sub_host = secrets.subscription_host()
    fallback = secrets.nginx_xhttp.server_name
    sub_host = sub_host if sub_host and trim_whitespace(sub_host) else fallback
    if not sub_host or not trim_whitespace(sub_host):
        raise ValueError("missing subscription.server_name or nginx_xhttp.server_name in secrets")
    profile = secrets.require_subscription_grant(args.client, token)
    port = await subscription_port(ctx, secrets)
    base = f"https://{sub_host}" + (f":{port}" if port != 443 else "")
    urls = build_sub_urls(base, token)
    singbox = None
    if profile == "singbox":
        singbox = await make.target_with(ctx, "emit-singbox", [("CLIENT", args.client)]).capture(False)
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

    def emit():
        with generation(out) as stage:
            if singbox:
                write_private(stage / "config.singbox.json", singbox.stdout.encode())
            if args.qr:
                qr.write_svg(urls.qr_uri if args.type == "uri" else deep or urls.qr_singbox, stage / image)
            write_private(stage / "index.html", page.encode())
        return stage

    published = await asyncio.to_thread(emit)
    print(
        f"\nshare bundle: {published}\n  subscription URL: inside the private page\n  local page: {published / 'index.html'}"
    )
    if args.qr:
        print(f"  QR (svg): {published / image}")
    print("\n  The subscription URL serves configuration. Publish the page separately for browser access.")
    return 0
