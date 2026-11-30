"""Issue an opaque-token recipient handoff without exposing bearer URLs."""

import asyncio
from dataclasses import dataclass
from pathlib import Path
import re
import sys
from vpnd.text import trim_whitespace
from vpnd.pages import qr, recipient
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
    # Match percent_encoding NON_ALPHANUMERIC, including punctuation urllib preserves.
    return "".join(
        chr(b) if (48 <= b <= 57 or 65 <= b <= 90 or 97 <= b <= 122) else f"%{b:02X}"
        for b in value.encode("utf-8")
    )


def build_sub_urls(base, segment):
    url = f"{base}/sub/{segment}"
    singbox = "sing-box://import-remote-profile?url=" + urlencode(url)
    return SubUrls(url, singbox, singbox, url)


def validate_token(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError(
            "token must be non-empty and contain only base64url alphabet [A-Za-z0-9_-]"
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
            "iOS",
            recipient.Link("Streisand", "https://apps.apple.com/app/streisand/id6450534064"),
            [recipient.Link("v2RayTun", "https://apps.apple.com/app/v2raytun/id6476628951")],
        ),
        recipient.AppCard(
            "Android",
            recipient.Link("v2rayNG", "https://github.com/2dust/v2rayNG/releases/latest"),
            [recipient.Link("Hiddify", "https://github.com/hiddify/hiddify-app/releases/latest")],
        ),
        recipient.AppCard(
            "macOS / Windows / Linux",
            recipient.Link(
                "sing-box", "https://sing-box.sagernet.org/installation/package-manager/"
            ),
            [recipient.Link("Hiddify", "https://github.com/hiddify/hiddify-app/releases/latest")],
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
    # Token input keeps default signals, so read it before any plaintext exists.
    token = None if ctx.explain else read_token(args)
    if ctx.secrets_file.is_file():
        # Existing plaintext belongs to the operator: use it and leave it.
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
        # This command decrypted the plaintext, so it removes it on every exit.
        await stop.cleanup(ctx, error)
    return 0


async def publish(ctx, args, out, token):
    ctx.secure_secrets_file()
    if ctx.explain:
        print("→ would emit: sing-box bundle, recipient page, QR (if --qr)", file=sys.stderr)
        return 0
    secrets = Secrets.load(ctx.secrets_file)
    client = secrets.find_client(args.client)
    if client is None:
        raise ValueError(f"client '{args.client}' not found in the decrypted secrets file")
    sub_host = secrets.subscription_host()
    fallback = secrets.nginx_xhttp.server_name
    sub_host = sub_host if sub_host and trim_whitespace(sub_host) else fallback
    if not sub_host or not trim_whitespace(sub_host):
        raise ValueError("missing subscription.server_name or nginx_xhttp.server_name in secrets")
    host = fallback if fallback and trim_whitespace(fallback) else sub_host
    port = await subscription_port(ctx, secrets)
    base = f"https://{sub_host}" + (f":{port}" if port != 443 else "")
    urls = build_sub_urls(base, token)
    singbox = await make.target_with(ctx, "emit-singbox", [("CLIENT", args.client)]).capture(False)
    deep = "ripdpi://import?sub=" + urlencode(urls.subscription_url)
    page = recipient.render(
        recipient.RecipientCtx(
            client.name,
            host,
            ctx.env,
            ctx.provider,
            urls.subscription_url,
            urls.singbox_deeplink,
            deep,
            per_platform_apps(),
            include_qr=args.qr,
        )
    )

    def emit():
        # Only a directory that this command creates is made private: an
        # existing --out (a checkout, a home directory) keeps its mode. The
        # bundle files are 0600 in either case.
        try:
            out.mkdir(parents=True, mode=0o700)
            out.chmod(0o700)
        except FileExistsError:
            if not out.is_dir():
                raise
        if not args.qr:
            for name in ("qr.svg", "qr-ripdpi.svg"):
                path = out / name
                if path.exists() or path.is_symlink():
                    with open_private(path):
                        pass
                    path.unlink()
        write_private(out / "config.singbox.json", singbox.stdout.encode())
        if args.qr:
            qr.write_svg(urls.qr_uri if args.type == "uri" else urls.qr_singbox, out / "qr.svg")
            qr.write_svg(deep, out / "qr-ripdpi.svg")
        write_private(out / "index.html", page.encode())

    await asyncio.to_thread(emit)
    print(
        f"\nshare bundle: {out}\n  recipient URL:  written only into the protected bundle\n  landing page:   {out / 'index.html'}"
    )
    if args.qr:
        print(f"  QR (svg):       {out / 'qr.svg'}")
    print("\n  Hand the recipient the URL — it has the QR, deep link, and per-platform app cards.")
    return 0
