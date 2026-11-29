#!/usr/bin/env python3
"""Export aggregate counts of stalled established TCP connections for node_exporter textfile.

Reads `ss -H -t -i -n -O state established` and counts connections on the configured public
listener ports that hold data with no progress for the stall window. Peer addresses, peer
ports and per-connection data are parsed in memory and never written; output carries only a
fixed listener label (p0, p1) and a fixed kind label.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KINDS = ("unacked", "unsent", "unread")
LISTENER = re.compile(r"^p[0-9]$")


class CollectionError(RuntimeError):
    """A redacted collector failure safe to report to journald."""


def classify(tokens: list[str], ports: dict[int, str], stall_ms: int) -> tuple[str, str] | None:
    """Return (listener, kind) for a stalled socket on a listener port, else None."""
    if tokens and not tokens[0].isdigit():
        tokens = tokens[1:]  # State column when ss does not drop it
    if len(tokens) < 4:
        raise CollectionError("unexpected ss line")
    try:
        recv_q, send_q = int(tokens[0]), int(tokens[1])
        port = int(tokens[2].rsplit(":", 1)[1])
    except (ValueError, IndexError) as exc:
        raise CollectionError("unexpected ss line") from exc
    listener = ports.get(port)
    if listener is None:
        return None
    info = dict(t.split(":", 1) for t in tokens[4:] if ":" in t)
    try:
        unacked = int(info.get("unacked", 0))
        last = {k: int(info.get(k, 0)) for k in ("lastsnd", "lastrcv", "lastack")}
    except ValueError as exc:
        raise CollectionError("unexpected ss field") from exc
    # lastsnd too: an idle tunnel that just sent has unacked data and an old lastack for about one RTT.
    if unacked > 0 and last["lastack"] >= stall_ms and last["lastsnd"] >= stall_ms:
        return listener, "unacked"
    if send_q > 0 and unacked == 0 and last["lastsnd"] >= stall_ms:
        return listener, "unsent"
    if recv_q > 0 and last["lastrcv"] >= stall_ms:
        return listener, "unread"
    return None


def render_metrics(ss_output: str, ports: dict[int, str], stall_seconds: int, collected_at: int) -> str:
    counts = {(listener, kind): 0 for listener in sorted(set(ports.values())) for kind in KINDS}
    for line in ss_output.splitlines():
        if not line.strip():
            continue
        hit = classify(line.split(), ports, stall_seconds * 1000)
        if hit:
            counts[hit] += 1
    lines = [
        "# HELP vpn_tcp_stall_collection_success Whether the last ss query succeeded.",
        "# TYPE vpn_tcp_stall_collection_success gauge",
        "vpn_tcp_stall_collection_success 1",
        "# HELP vpn_tcp_stall_collected_timestamp_seconds Unix timestamp of the last ss query.",
        "# TYPE vpn_tcp_stall_collected_timestamp_seconds gauge",
        f"vpn_tcp_stall_collected_timestamp_seconds {collected_at}",
        "# HELP vpn_tcp_stalled_connections Established connections holding data with no progress for the stall window.",
        "# TYPE vpn_tcp_stalled_connections gauge",
    ]
    for (listener, kind), value in sorted(counts.items()):
        lines.append(f'vpn_tcp_stalled_connections{{protocol="{listener}",state="{kind}"}} {value}')
    return "\n".join(lines) + "\n"


def render_failure(collected_at: int) -> str:
    return "\n".join(
        [
            "# HELP vpn_tcp_stall_collection_success Whether the last ss query succeeded.",
            "# TYPE vpn_tcp_stall_collection_success gauge",
            "vpn_tcp_stall_collection_success 0",
            "# HELP vpn_tcp_stall_collected_timestamp_seconds Unix timestamp of the last ss query attempt.",
            "# TYPE vpn_tcp_stall_collected_timestamp_seconds gauge",
            f"vpn_tcp_stall_collected_timestamp_seconds {collected_at}",
            "",
        ]
    )


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as handle:
            temporary = handle.name
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)


def parse_listener(value: str) -> tuple[str, int]:
    name, _, port = value.partition("=")
    if not LISTENER.fullmatch(name) or not port.isdigit() or not 0 < int(port) < 65536:
        raise argparse.ArgumentTypeError("expected pN=PORT")
    return name, int(port)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ss-bin", default="/usr/bin/ss")
    parser.add_argument("--listener", action="append", type=parse_listener, default=[])
    parser.add_argument("--stall-seconds", type=int, default=60)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)

    if args.stall_seconds < 1:
        parser.error("stall-seconds must be positive")
    ports = {port: name for name, port in args.listener}

    collected_at = int(time.time())
    try:
        # One port may serve one protocol only; a conflict publishes the failure metric instead of a guess.
        if len({(name, port) for name, port in args.listener}) != len(ports):
            raise CollectionError("listener port assigned to two protocols")
        try:
            result = subprocess.run(
                [args.ss_bin, "-H", "-t", "-i", "-n", "-O", "state", "established"],
                check=True, capture_output=True, text=True, timeout=args.timeout,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise CollectionError(type(exc).__name__) from exc
        atomic_write(args.output, render_metrics(result.stdout, ports, args.stall_seconds, collected_at))
    except CollectionError as exc:
        try:
            atomic_write(args.output, render_failure(collected_at))
        except OSError as write_exc:
            print(f"tcp-stall-exporter: failure metric update failed ({type(write_exc).__name__})", file=sys.stderr)
        print(f"tcp-stall-exporter: collection failed ({exc})", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"tcp-stall-exporter: output update failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
