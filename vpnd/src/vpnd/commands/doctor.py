"""Resilient local diagnostics with redaction at every export boundary."""

import asyncio
import io
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
from vpnd import docs_bundle
from vpnd.runner import make, Cmd
from vpnd.runner.process import CapturePolicy
from vpnd.state import Registry, ipv4_limit

STEPS = [
    "fleet-status",
    "burn-check",
    "asn-drift",
    "check-ip-reputation",
    "probing-summary",
    "audit-permissions",
]
MARKER = "<redacted: secrets file path>"
VALUE_MARKER = "<redacted: secret value>"
# Shapes of values that secrets/schema.json holds. Each is anchored so that
# commit hashes, digests, timestamps and IPv4 addresses stay readable.
SECRET_VALUES = re.compile(
    "|".join(
        [
            # Share links carry a client UUID, REALITY public key and shortId,
            # a password, or a URL-encoded subscription URL.
            # amneziawg:// carries a whole client configuration.
            r"\b(?:vless|hysteria2|naive\+https|amneziawg|ripdpi|sing-box)://[^\s\"'<>]+",
            # The token of the bare /sub/<token> subscription endpoint.
            r"(?<=/sub/)[A-Za-z0-9_-]+",
            # xray.clients[].uuid
            r"(?<![0-9A-Za-z-])[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}(?![0-9A-Za-z-])",
            # 32 random bytes hold both cases; long identifiers rarely do. An
            # SSH host key fingerprint (SHA256:<43>) is evidence and stays.
            # AmneziaWG private and public keys: 32 bytes in padded base64.
            r"(?<![A-Za-z0-9+/])(?<!SHA256:)(?=[A-Za-z0-9+/]*[A-Z])"
            + r"(?=[A-Za-z0-9+/]*[a-z])[A-Za-z0-9+/]{43}=(?![A-Za-z0-9+/=])",
            # xray.reality_private_key and subscription tokens: 32 bytes in
            # unpadded base64url (`xray x25519`, secrets.token_urlsafe(32)).
            r"(?<![A-Za-z0-9_-])(?<!SHA256:)(?=[A-Za-z0-9_-]*[A-Z])"
            + r"(?=[A-Za-z0-9_-]*[a-z])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_=-])",
            # observability_kuma_secrets.backup.age_identity
            r"AGE-SECRET-KEY-(?:PQ-)?1[0-9A-Z]{58}",
        ]
    )
)


def path_pattern(secrets_path):
    """Match the secrets file and its runtime directory, as given and resolved.

    A shell that joins `$TMPDIR/` (macOS ends it with a slash) prints a doubled
    separator, and a resolved macOS path starts with /private.
    """
    spellings = []
    directory = os.path.dirname(secrets_path)
    # A relative directory such as "run" would match ordinary words.
    for path in (secrets_path, directory if os.path.isabs(directory) else ""):
        # realpath("") is the working directory; "/" would match every path.
        for spelling in (path, os.path.realpath(path)) if path.strip("/") else ():
            if spelling.strip("/") and spelling not in spellings:
                spellings.append(spelling)
    # The end boundary keeps /run/user/1000 from matching /run/user/10001.
    return re.compile(
        "|".join("/+".join(map(re.escape, s.split("/"))) + r"(?![0-9A-Za-z_-])" for s in spellings)
    )


def redact_secrets(text, resolved_secrets_path):
    if resolved_secrets_path and resolved_secrets_path.strip("/"):
        pattern = path_pattern(resolved_secrets_path)
        # Equivalent mutants: search(text, None) is a TypeError, not a scan from 1.
        offset = 0  # pragma: no mutate
        while match := pattern.search(text, offset):
            start, end = match.span()
            line_start = text[:start].rfind("\n") + 1
            line_end = text.find("\n", end)
            # Equivalent mutants: line_end >= end > 0, so < 0, <= 0 and < 1 agree.
            if line_end < 0:  # pragma: no mutate
                line_end = len(text)
            text = text[:line_start] + MARKER + text[line_end:]
            offset = line_start + len(MARKER)
    result = []
    chunks = text.split("\n")
    for index, chunk in enumerate(chunks):
        line = chunk + ("\n" if index < len(chunks) - 1 else "")
        if "/tmp/vpn-" in line and ".secrets.yaml" in line:
            ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
            result.append(MARKER + ending)
        else:
            result.append(line)
    return SECRET_VALUES.sub(VALUE_MARKER, "".join(result))


def render_step_section(explain, stdout, stderr, failed):
    section = f"### {explain}\n\n"
    if failed:
        section += "**Failed**\n\n"
    if stdout:
        section += f"```\n{stdout}```\n\n"
    if stderr:
        section += f"stderr:\n\n```\n{stderr}```\n\n"
    if not stdout and not stderr and not failed:
        section += "```\n(no output)\n```\n\n"
    return section


def ai_prompt(ctx, host, report, excerpts):
    prompt = f"""You are debugging a vpn-deploy host running a four-tier multi-profile VPN
stack (P0 VLESS+REALITY+Vision, P1 nginx+XHTTP direct, P2 Hysteria2 + AmneziaWG).

Context:
- env: {ctx.env}
- provider: {ctx.provider}
- host: {host or "(active env)"}
- threat model: active L7 fingerprinting and aggressive QoS. CDN is NOT the baseline; see docs/decisions/0001-cdn-not-filtered-path-baseline.md.
- relevant runbooks: docs/how-to/incident.md, docs/how-to/rollback.md.

Below is the output of `vpnd doctor`. Please identify the most likely root cause,
propose the smallest safe remediation, and cite which runbook or script applies.

{report}{excerpts}
"""
    return redact_secrets(prompt, str(ctx.secrets_file))


async def run_capture(program, args):
    try:
        return (
            await Cmd.new(program)
            .args(args)
            .capture_policy(CapturePolicy.OWNED_PROCESS_GROUP)
            .capture_detailed()
        ).stdout
    except OSError as error:
        return f"({program} unavailable: {error})\n"


async def write_bundle(ctx, report, out_path):
    from vpnd import version

    __version__ = version()
    entries = [("vpnd-version.txt", f"vpnd {__version__}\n")]
    for name, program, args in [
        ("uname.txt", "uname", ["-a"]),
        ("tofu-version.txt", "tofu", ["--version"]),
        ("ansible-version.txt", "ansible", ["--version"]),
    ]:
        entries.append((name, await run_capture(program, args)))
    try:
        audit = (
            await make.target(ctx, "audit-log")
            .capture_policy(CapturePolicy.OWNED_PROCESS_GROUP)
            .capture()
        ).stdout
    except Exception as error:
        audit = f"(audit-log unavailable: {error})\n"
    entries += [("audit-log.txt", audit), ("doctor-report.md", report)]

    def encode():
        with tarfile.open(out_path, mode="w:gz") as archive:
            for name, value in entries:
                data = redact_secrets(value, str(ctx.secrets_file)).encode()
                info = tarfile.TarInfo(name)
                info.size, info.mode = len(data), 0o644
                archive.addfile(info, io.BytesIO(data))

    await asyncio.to_thread(encode)


async def try_copy_to_clipboard(text):
    for argv in [("pbcopy",), ("wl-copy",), ("xclip", "-selection", "clipboard"), ("xsel", "-b")]:
        if shutil.which(argv[0]):
            child = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE)
            try:
                await child.communicate(text.encode())
            finally:
                if child.returncode is None:
                    child.kill()
                    await child.wait()
            if child.returncode:
                raise RuntimeError(f"{argv[0]} failed")
            return
    raise RuntimeError("no clipboard binary found (tried pbcopy, wl-copy, xclip, xsel)")


async def run(ctx, args):
    address = (
        ipv4_limit(args.host, Registry.load().resolve_for(args.host, ctx.env, ctx.provider))
        if args.host is not None else None
    )
    report, failed = "", 0
    for step in STEPS:
        command = make.target(ctx, step).capture_policy(CapturePolicy.OWNED_PROCESS_GROUP)
        if address is not None and step not in {"fleet-status", "audit-permissions"}:
            command.env("IP", address)
        scope = " (global check)" if step in {"fleet-status", "audit-permissions"} else ""
        try:
            result = await command.capture_detailed(ctx.explain)
            stdout, stderr, ok = result.stdout, result.stderr, result.rc == 0
        except Exception as error:
            stdout, stderr, ok = "", f"(capture failed: {error})", False
        failed += not ok
        report += render_step_section(command.redacted_explain() + scope, stdout, stderr, not ok)
    if ctx.explain:
        return 0
    if args.bundle:
        await write_bundle(ctx, report, Path(args.bundle))
        print(f"ok: bundle written to {args.bundle}", file=sys.stderr)
    if args.ai:
        prompt = ai_prompt(ctx, args.host, report, docs_bundle.relevant_runbook_excerpts(report))
        if args.clip:
            try:
                await try_copy_to_clipboard(prompt)
                print("AI prompt copied to clipboard", file=sys.stderr)
            except Exception as error:
                print(f"note: {error}; printing to stdout", file=sys.stderr)
                print(prompt)
        else:
            print(prompt)
    elif not args.bundle:
        print("Doctor report\n\n" + redact_secrets(report, str(ctx.secrets_file)))
    if failed:
        raise RuntimeError(f"{failed} of {len(STEPS)} doctor diagnostic steps failed")
    return 0
