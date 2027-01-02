"""Canonical bounded payloads and the operator payload probe implementation."""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import socket
import ssl
import statistics
import subprocess
import sys
import tempfile
import time

MAX_BYTES = 1048576
PREFIX = b"vpn-deploy-payload-v1:"
MAX_STREAM_CHUNK = 15360
NETWORK_ERRORS = {5, 6, 7, 16, 18, 28, 35, 52, 55, 56, 92, 97}


def payload(size: int) -> bytes:
    if not 1 <= size <= MAX_BYTES:
        raise ValueError("invalid-size")
    return b"".join(hashlib.sha256(PREFIX + counter.to_bytes(8, "big")).digest()
                    for counter in range((size + 31) // 32))[:size]


def sizes_value(value: str) -> list[int]:
    if len(value) > 128 or not re.fullmatch(r"[0-9]+(?:,[0-9]+)*", value):
        raise ValueError("invalid-sizes")
    sizes = [int(part) for part in value.split(",")]
    if not 1 <= len(sizes) <= 16 or sizes != sorted(set(sizes)) or not all(1 <= n <= MAX_BYTES for n in sizes):
        raise ValueError("invalid-sizes")
    return sizes


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid-arguments")


def socks_account(path: Path, port: int | None) -> tuple[str, str]:
    """Return the account of the listener on this port from a native Xray client export."""
    try:
        listener = next(item for item in json.loads(path.read_bytes())["inbounds"] if item["port"] == port)
        account = listener["settings"]["accounts"][0]
        user, password = account["user"], account["pass"]
        if not all(re.fullmatch(r"[A-Za-z0-9_-]{1,255}", value) for value in (user, password)):
            raise ValueError
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration):
        raise ValueError("invalid-proxy-config") from None
    return user, password


def arguments(argv):
    parser = Parser(description="Verify exact payload download and optional upload through an explicit path.")
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=443)
    parser.add_argument("--sizes", default="1024,4096,8192,16384,24576,32768")
    parser.add_argument("--scheme", choices=("http", "https"), default="https")
    parser.add_argument("--echo-path", default="/__throttle_probe")
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--asn")
    parser.add_argument("--no-state", action="store_true")
    parser.add_argument("--socks-port", type=int)
    parser.add_argument("--socks-config", type=Path)
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--ca-file", type=Path)
    parser.add_argument("--connection-checks", action="store_true")
    parser.add_argument("--stream-total", type=int, default=98304)
    parser.add_argument("--stream-chunk", type=int, default=8192)
    parser.add_argument("--upload-sizes", default="20480,65536")
    parser.add_argument("--idle", type=int, default=3)
    args = parser.parse_args(argv)
    args.sizes = sizes_value(args.sizes)
    args.upload_sizes = sizes_value(args.upload_sizes)
    if (not 1 <= args.stream_chunk <= MAX_STREAM_CHUNK or args.stream_chunk > args.stream_total
            or args.stream_total > MAX_BYTES or args.stream_total > 256 * args.stream_chunk):
        raise ValueError("invalid-stream")
    if not 1 <= args.idle <= 8:
        raise ValueError("invalid-idle")
    if not 1 <= args.port <= 65535 or not 1 <= args.timeout <= 30:
        raise ValueError("invalid-bounds")
    if args.socks_port is not None and not 1 <= args.socks_port <= 65535:
        raise ValueError("invalid-proxy")
    args.socks_account = None if args.socks_config is None else socks_account(args.socks_config, args.socks_port)
    host = args.host
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if len(host) > 253 or not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part) for part in host.split(".")):
            raise ValueError("invalid-host") from None
    if not re.fullmatch(r"/[A-Za-z0-9/_-]*", args.echo_path) or len(args.echo_path) > 256:
        raise ValueError("invalid-path")
    if args.asn is not None:
        if not re.fullmatch(r"(?:AS)?[0-9]{1,10}", args.asn):
            raise ValueError("invalid-asn")
        number = int(args.asn.removeprefix("AS"))
        if not 1 <= number <= 4294967295:
            raise ValueError("invalid-asn")
        args.asn = f"AS{number}"
    if args.socks_port is not None and args.asn is None:
        raise ValueError("proxy-requires-asn")
    if args.ca_file is not None and not args.ca_file.is_file():
        raise ValueError("invalid-ca-file")
    return args


def transfer(args, size: int, directory: Path, upload: bool = False) -> dict:
    host = f"[{args.host}]" if ":" in args.host else args.host
    url = f"{args.scheme}://{host}:{args.port}{args.echo_path}?bytes={size}"
    command = ["curl", "--disable", "--silent", "--globoff", "--max-time", str(args.timeout),
               "--connect-timeout", str(args.timeout), "--max-filesize", str(size),
               "--proto", "=http,https", "--header", "Accept-Encoding: identity",
               "--write-out", "\n%{http_code} %{time_total}"]
    if args.socks_port is None:
        command += ["--proxy", "", "--noproxy", "*"]
    else:
        command += ["--noproxy", "", "--socks5-hostname", f"127.0.0.1:{args.socks_port}"]
        if args.socks_account is not None:
            settings = directory / "curl"
            settings.write_text('proxy-user = "{}:{}"\n'.format(*args.socks_account))
            command += ["--config", str(settings)]
    if args.ca_file is not None:
        command += ["--cacert", str(args.ca_file)]
    if upload:
        source = directory / "upload"
        source.write_bytes(payload(size))
        command += ["--header", "Content-Type: application/octet-stream", "--data-binary", f"@{source}"]
    command += ["--url", url]
    env = {key: value for key, value in os.environ.items()
           if not key.lower().endswith("_proxy") and key not in {"CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    timed_out = False
    raw = bytearray()
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as process:
        deadline = time.monotonic() + args.timeout + 2
        try:
            with selectors.DefaultSelector() as selected:
                selected.register(process.stdout, selectors.EVENT_READ)
                while len(raw) < size + 128:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selected.select(remaining):
                        timed_out = True
                        break
                    chunk = os.read(process.stdout.fileno(), size + 128 - len(raw))
                    if not chunk:
                        break
                    raw.extend(chunk)
            if timed_out or len(raw) == size + 128:
                process.kill()
            process.wait(timeout=max(0.01, deadline - time.monotonic()))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    raw = bytes(raw)
    result = {"bytes": size, "completed": False, "rtt_ms": None, "direction": "upload" if upload else "download"}
    if timed_out or process.returncode in NETWORK_ERRORS:
        result["error_kind"] = "network"
        return result
    try:
        body, metadata = raw.rsplit(b"\n", 1)
        status, elapsed = metadata.decode("ascii").split()
        ms = round(float(elapsed) * 1000)
    except (ValueError, UnicodeError, OverflowError):
        result["error_kind"] = "unexpected-response"
        return result
    if process.returncode != 0 or status != "200" or body != payload(size):
        result["error_kind"] = "payload-mismatch" if status == "200" else "unexpected-response"
        return result
    result.update(completed=True, rtt_ms=ms)
    return result


def classify_direction(rows: list[dict]) -> tuple[str, int | None]:
    baseline = [row for row in rows if row["bytes"] < 16384]
    suspect = [row for row in rows if row["bytes"] >= 16384]
    if not baseline or not suspect or not all(row["completed"] for row in baseline):
        return "unknown", None
    rates = [row["rtt_ms"] / row["bytes"] for row in baseline if row["rtt_ms"] > 0]
    median = statistics.median(rates) if rates else 0
    thresholds = [row["bytes"] for row in suspect
                  if not row["completed"] or (median > 0 and row["rtt_ms"] / row["bytes"] >= 3 * median)]
    return ("throttled", min(thresholds)) if thresholds else ("ok", None)


def classify(rows: list[dict]) -> dict:
    completed = [row for row in rows if row["completed"]]
    rtt = int(statistics.median(row["rtt_ms"] for row in completed)) if completed else None
    result = {"verdict": "unknown", "rtt_ms": rtt, "threshold_bytes": None, "sizes": rows}
    errors = [row.get("error_kind") for row in rows if row.get("error_kind") not in {None, "network"}]
    if errors:
        result.update(verdict="error", error_kind=errors[0])
        return result
    if not completed:
        result["verdict"] = "blocked"
        return result
    directions = [classify_direction([row for row in rows if row["direction"] == direction])
                  for direction in sorted({row["direction"] for row in rows})]
    thresholds = [threshold for verdict, threshold in directions if verdict == "throttled"]
    if thresholds:
        result.update(verdict="throttled", threshold_bytes=min(thresholds))
    elif all(verdict == "ok" for verdict, _ in directions):
        result["verdict"] = "ok"
    return result


class Cut(Exception):
    """The peer stopped answering: silence (timeout), rst or fin."""

    def __init__(self, end):
        super().__init__(end)
        self.end, self.sent, self.received = end, 0, 0


class Mismatch(Exception):
    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


def guarded(call, *arguments):
    try:
        return call(*arguments)
    except ssl.SSLCertVerificationError:
        raise ValueError("tls-verification") from None
    except TimeoutError:
        raise Cut("silence") from None
    except ssl.SSLEOFError:
        raise Cut("fin") from None
    except OSError:
        raise Cut("rst") from None


def socks_connect(args):
    try:
        sock = socket.create_connection(("127.0.0.1", args.socks_port), args.timeout)
    except OSError:
        raise Mismatch("proxy-failure") from None
    try:
        sock.settimeout(args.timeout)

        def read(count):
            data = b""
            while len(data) < count:
                piece = sock.recv(count - len(data))
                if not piece:
                    raise Mismatch("proxy-failure")
                data += piece
            return data
        method = 0 if args.socks_account is None else 2
        sock.sendall(bytes([5, 1, method]))
        if read(2) != bytes([5, method]):
            raise Mismatch("proxy-failure")
        if args.socks_account is not None:
            user, password = (value.encode() for value in args.socks_account)
            sock.sendall(bytes([1, len(user)]) + user + bytes([len(password)]) + password)
            if read(2) != b"\x01\x00":
                raise Mismatch("proxy-failure")
        name = args.host.encode()
        sock.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + args.port.to_bytes(2, "big"))
        version, status, _, kind = read(4)
        if version != 5 or status != 0 or kind not in (1, 3, 4):
            raise Mismatch("proxy-failure")
        read({1: 4, 4: 16}.get(kind) or read(1)[0])
        read(2)
    except BaseException:
        sock.close()
        raise
    return sock


class Connection:
    """One HTTP/1.1 connection that counts every application byte in each direction."""

    def __init__(self, args):
        self.args, self.sent, self.received, self.buffer, self.closing = args, 0, 0, b"", False
        self.sock = guarded(self.open)

    def open(self):
        context = None
        if self.args.scheme == "https":
            try:
                context = ssl.create_default_context(cafile=None if self.args.ca_file is None else str(self.args.ca_file))
                context.minimum_version = ssl.TLSVersion.TLSv1_2
            except (OSError, ValueError):
                raise Mismatch("tls-config") from None
        sock = socks_connect(self.args) if self.args.socks_port else socket.create_connection(
            (self.args.host, self.args.port), self.args.timeout)
        sock.settimeout(self.args.timeout)
        if context is not None:
            try:
                sock = context.wrap_socket(sock, server_hostname=self.args.host)
            except BaseException:
                sock.close()
                raise
        return sock

    def close(self):
        self.sock.close()

    def send(self, data):
        view = memoryview(data)
        while view:
            count = guarded(self.sock.send, view[:65536])
            self.sent += count
            view = view[count:]

    def receive(self, count):
        data = guarded(self.sock.recv, count)
        if not data:
            raise Cut("fin")
        self.received += len(data)
        return data

    def exchange(self, method, size, close=False):
        try:
            return self.request(method, size, close)
        except Cut as cut:
            cut.sent, cut.received = self.sent, self.received
            raise

    def request(self, method, size, close):
        args = self.args
        host = f"[{args.host}]" if ":" in args.host else args.host
        lines = [f"{method} {args.echo_path}?bytes={size} HTTP/1.1", f"Host: {host}:{args.port}", "Accept-Encoding: identity"]
        if method == "POST":
            lines += ["Content-Type: application/octet-stream", f"Content-Length: {size}"]
        if close:
            lines.append("Connection: close")
        self.send("\r\n".join(lines).encode() + b"\r\n\r\n" + (payload(size) if method == "POST" else b""))
        while b"\r\n\r\n" not in self.buffer:
            if len(self.buffer) > 8192:
                raise Mismatch("unexpected-response")
            self.buffer += self.receive(4096)
        head, _, body = self.buffer.partition(b"\r\n\r\n")
        self.buffer = b""
        status, *fields = head.decode("latin-1").split("\r\n")
        headers = {name.strip().lower(): value.strip() for name, _, value in (field.partition(":") for field in fields)}
        if status.split(" ")[1:2] != ["200"] or headers.get("content-length") != str(size):
            raise Mismatch("unexpected-response")
        self.closing = headers.get("connection", "").lower() == "close"
        while len(body) < size:
            body += self.receive(min(65536, size - len(body)))
        if body != payload(size):
            raise Mismatch("payload-mismatch")


def observe(mode, direction, work, **fields):
    """Run one connection step; report where and how it ended, never an exception."""
    record = {"mode": mode, "direction": direction, **fields, "completed": False, "end": None, "stall_bytes": None}
    try:
        work(record)
        record["completed"] = True
    except Cut as cut:
        record.update(end=cut.end, stall_bytes=cut.received if direction == "download" else cut.sent)
    except Mismatch as bad:
        record["error_kind"] = bad.kind
    return record


def chunk_sizes(total, chunk):
    return [chunk] * (total // chunk) + ([total % chunk] if total % chunk else [])


def connection_checks(args) -> dict:
    sizes = chunk_sizes(args.stream_total, args.stream_chunk)

    def reuse(record):
        connection = Connection(args)
        try:
            for index, size in enumerate(sizes):
                connection.exchange("GET", size)
                if connection.closing and index < len(sizes) - 1:
                    raise Mismatch("no-keepalive")
                record["requests"] += 1
        finally:
            connection.close()

    def fresh(record):
        for size in sizes:
            connection = Connection(args)
            try:
                connection.exchange("GET", size, close=True)
            finally:
                connection.close()
            record["requests"] += 1

    def upload(size):
        def work(record):
            connection = Connection(args)
            try:
                connection.exchange("POST", size, close=True)
            finally:
                connection.close()
        return work

    def resume(record):
        connection = Connection(args)
        try:
            connection.exchange("GET", args.stream_chunk)
            if connection.closing:
                raise Mismatch("no-keepalive")
            record["phase"] = "idle"
            time.sleep(args.idle)
            record["phase"] = "resume"
            connection.exchange("GET", args.stream_chunk)
        finally:
            connection.close()

    common = {"chunk": args.stream_chunk, "total": args.stream_total, "requests": 0}
    steps = [observe("reuse", "download", reuse, **common), observe("fresh", "download", fresh, **common)]
    steps += [observe("upload", "upload", upload(size), bytes=size) for size in args.upload_sizes]
    steps.append(observe("idle-resume", "download", resume, chunk=args.stream_chunk, idle_seconds=args.idle, phase="before-idle"))
    if all(step["completed"] for step in steps):
        verdict = "ok"
    elif steps[0]["end"] is not None and steps[1]["completed"]:
        verdict = "per-connection-cut"
    else:
        verdict = "failed"
    return {"verdict": verdict, "steps": steps}


def probe(argv) -> dict:
    args = arguments(argv)
    if shutil.which("curl") is None:
        raise ValueError("missing-curl")
    prefix = None
    if args.asn is None:
        lookup = Path(__file__).with_name("probe-asn.sh")
        try:
            observed = subprocess.run([str(lookup), args.host], text=True, capture_output=True, timeout=10, check=True)
            columns = observed.stdout.strip().split("\t")
            args.asn = f"AS{int(columns[1])}"
            if not 1 <= int(columns[1]) <= 4294967295:
                raise ValueError
            prefix = str(ipaddress.ip_network(columns[2], strict=False))
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            raise ValueError("asn-lookup-failed") from None
    with tempfile.TemporaryDirectory(prefix="payload-throttle-") as directory:
        rows = []
        for size in args.sizes:
            rows.append(transfer(args, size, Path(directory)))
            if args.upload:
                rows.append(transfer(args, size, Path(directory), upload=True))
        result = classify(rows)
    if args.connection_checks:
        result["connection"] = connection_checks(args)
    result["asn"] = args.asn
    if prefix is not None:
        result["prefix"] = prefix
    if not args.no_state:
        directory = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "vpn-deploy/payload-throttle"
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as stream:
                name = stream.name
                json.dump(result, stream, sort_keys=True)
                stream.write("\n")
            os.replace(name, directory / f"{args.asn}.json")
        finally:
            if name is not None:
                Path(name).unlink(missing_ok=True)
    return result


def main():
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--hashes":
            result = [{"expected_bytes": size, "sha256": hashlib.sha256(payload(size)).hexdigest()}
                      for size in sizes_value(sys.argv[2])]
        else:
            result = probe(sys.argv[1:])
    except (ValueError, OSError, subprocess.SubprocessError):
        result = {"verdict": "error", "rtt_ms": None, "error_kind": "probe-error"}
    print(json.dumps(result, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
