"""Real curl/HTTP/TLS/SOCKS evidence plus deterministic classification cases."""
from __future__ import annotations

from contextlib import contextmanager, suppress
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler
import importlib.util
import json
import os
from pathlib import Path
import selectors
import socket
import socketserver
import ssl
import subprocess
import sys
import threading

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/probe-payload-throttle.sh"
sys.path.insert(0, str(ROOT / "scripts"))
import client_payload  # noqa: E402
import payload_probe_content as probe  # noqa: E402

spec = importlib.util.spec_from_file_location("payload_canary", ROOT / "scripts/serve-payload-probe.py")
canary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(canary)


def run_probe(tmp_path, port, *args, env_extra=None):
    env = dict(os.environ, HOME=str(tmp_path), XDG_STATE_HOME=str(tmp_path / "state"))
    env.update(env_extra or {})
    result = subprocess.run(["bash", str(SCRIPT), "--host", "localhost", "--port", str(port),
        "--scheme", "http", "--asn", "AS64500", "--sizes", "1024,16384,32768", "--no-state", *args],
        capture_output=True, text=True, env=env, timeout=40)
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1, result.stdout
    return json.loads(result.stdout)


@contextmanager
def origin(handler=canary.Handler, tls=None, server_type=canary.Server):
    server = server_type(("127.0.0.1", 0), handler)
    if tls:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class Fault(BaseHTTPRequestHandler):
    mode = "empty"
    requests = []

    def do_GET(self):
        type(self).requests.append(self.path)
        size = int(self.path.rsplit("=", 1)[1])
        if self.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "/redirected")
            self.end_headers()
            return
        data = {"empty": b"", "short": probe.payload(size)[:-1], "corrupt": b"x" * size,
                "oversize": probe.payload(size) + b"x", "404": b"missing", "truncated": probe.payload(size)[:-1],
                "chunked": b"x" * (size + 200)}[self.mode]
        self.send_response(404 if self.mode == "404" else 200)
        if self.mode != "chunked":
            self.send_header("Content-Length", str(size if self.mode == "truncated" else len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


@pytest.mark.parametrize("mode", ["empty", "short", "corrupt", "oversize", "404", "redirect", "chunked"])
def test_real_success_status_cannot_fake_payload(tmp_path, mode):
    handler = type("Response", (Fault,), {"mode": mode, "requests": []})
    with origin(handler) as port:
        result = run_probe(tmp_path, port)
    assert result["verdict"] == "error"
    assert not any(row["completed"] for row in result["sizes"])
    assert len(handler.requests) == 3


def test_real_download_and_upload(tmp_path):
    with origin() as port:
        result = run_probe(tmp_path, port, "--upload")
    assert len(result["sizes"]) == 6
    assert all(row["completed"] for row in result["sizes"])
    assert {row["direction"] for row in result["sizes"]} == {"download", "upload"}
    assert all(isinstance(row["rtt_ms"], int) for row in result["sizes"])
    assert not (tmp_path / "state").exists()


def owned_tls(tmp_path):
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost", "-keyout", str(key), "-out", str(cert)],
        check=True, capture_output=True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    return cert, context


def test_tls_verified_with_owned_ca_and_rejected_without_it(tmp_path):
    cert, context = owned_tls(tmp_path)
    with origin(tls=context) as port:
        accepted = run_probe(tmp_path, port, "--scheme", "https", "--ca-file", str(cert), "--upload")
        refused = run_probe(tmp_path, port, "--scheme", "https")
    assert all(row["completed"] for row in accepted["sizes"])
    assert refused["verdict"] == "error"
    assert not any(row["completed"] for row in refused["sizes"])


def receive_exact(connection, count):
    data = b""
    while len(data) < count:
        chunk = connection.recv(count - len(data))
        if not chunk:
            raise ConnectionError("short SOCKS message")
        data += chunk
    return data


class Socks(socketserver.BaseRequestHandler):
    def handle(self):
        client = self.request
        client.settimeout(5)
        version, count = receive_exact(client, 2)
        assert version == 5
        methods = receive_exact(client, count)
        if self.server.account is None:
            assert 0 in methods
            client.sendall(b"\x05\x00")
        elif 2 not in methods:
            client.sendall(b"\x05\xff")
            return
        else:
            client.sendall(b"\x05\x02")
            assert receive_exact(client, 1) == b"\x01"
            account = tuple(receive_exact(client, receive_exact(client, 1)[0]).decode() for _ in range(2))
            client.sendall(b"\x01\x00" if account == self.server.account else b"\x01\x01")
            if account != self.server.account:
                return
        header = receive_exact(client, 4)
        assert header == b"\x05\x01\x00\x03"
        length = receive_exact(client, 1)[0]
        host = receive_exact(client, length).decode()
        port = int.from_bytes(receive_exact(client, 2), "big")
        self.server.targets.append((host, port))
        with socket.create_connection(("127.0.0.1", port), timeout=5) as upstream:
            client.sendall(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x00")
            with selectors.DefaultSelector() as selected:
                selected.register(client, selectors.EVENT_READ, upstream)
                selected.register(upstream, selectors.EVENT_READ, client)
                while True:
                    events = selected.select(timeout=5)
                    if not events:
                        return
                    for key, _ in events:
                        data = key.fileobj.recv(65536)
                        if not data:
                            return
                        key.data.sendall(data)


@contextmanager
def socks(account=None):
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Socks)
    server.daemon_threads = True
    server.targets = []
    server.account = account
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_password_protected_socks_uses_the_account_of_the_client_export(tmp_path):
    account = client_payload._local_proxy_account("11111111-2222-4333-8444-555555555555")
    with origin(canary.Handler) as port, socks((account["user"], account["pass"])) as proxy:
        listener = proxy.server_address[1]
        export = tmp_path / "xray.json"
        export.write_text(json.dumps({"inbounds": [
            {"port": listener + 1, "settings": {"accounts": [{"user": "other", "pass": "other"}]}},
            {"port": listener, "settings": {"auth": "password", "accounts": [account]}}]}))
        request = ("--sizes", "1024", "--upload", "--connection-checks", "--idle", "1", "--timeout", "3",
                   "--asn", "AS64496", "--socks-port", str(listener))
        refused = run_probe(tmp_path, port, *request)
        assert proxy.targets == []
        accepted = run_probe(tmp_path, port, *request, "--socks-config", str(export))
        assert set(proxy.targets) == {("localhost", port)}
    assert not any(row["completed"] for row in refused["sizes"])
    assert {row.get("error_kind") for row in steps(refused).values()} == {"proxy-failure"}
    assert all(row["completed"] for row in [*accepted["sizes"], *steps(accepted).values()])
    assert account["pass"] not in json.dumps(accepted)


@pytest.mark.parametrize("document", ["", "{}", '{"inbounds": [{"port": 1081, "settings": {"accounts": [{"user": "a", "pass": "b"}]}}]}',
                                      '{"inbounds": [{"port": 1080, "settings": {"auth": "noauth"}}]}',
                                      '{"inbounds": [{"port": 1080, "settings": {"accounts": [{"user": "a", "pass": "b\\"\\nurl = x"}]}}]}'])
def test_socks_config_without_a_usable_account_is_refused_before_network(tmp_path, document):
    handler = type("Response", (Fault,), {"requests": []})
    export = tmp_path / "xray.json"
    export.write_text(document)
    with origin(handler) as port:
        result = run_probe(tmp_path, port, "--asn", "AS64496", "--socks-port", "1080", "--socks-config", str(export))
    assert result["verdict"] == "error" and handler.requests == []


def test_real_socks_dns_and_upload_ignore_proxy_environment(tmp_path):
    (tmp_path / ".curlrc").write_text("proxy = http://127.0.0.1:1\nlocation\ninsecure\n")
    with origin() as port, socks() as proxy:
        result = run_probe(tmp_path, port, "--socks-port", str(proxy.server_address[1]), "--upload",
            env_extra={"NO_PROXY": "*", "ALL_PROXY": "http://127.0.0.1:1"})
        assert proxy.targets == [("localhost", port)] * 6
    assert all(row["completed"] for row in result["sizes"])


def test_failed_socks_never_falls_back(tmp_path):
    handler = type("Response", (Fault,), {"requests": []})
    with origin(handler) as port, socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        result = run_probe(tmp_path, port, "--socks-port", str(unavailable.getsockname()[1]))
    assert result["verdict"] == "blocked"
    assert handler.requests == []


def test_direct_ignores_ambient_proxy(tmp_path):
    (tmp_path / ".curlrc").write_text("proxy = http://127.0.0.1:1\n")
    with origin() as port:
        result = run_probe(tmp_path, port, env_extra={"ALL_PROXY": "http://127.0.0.1:1", "http_proxy": "http://127.0.0.1:1"})
    assert all(row["completed"] for row in result["sizes"])


@pytest.mark.parametrize("args", [["--port", "0"], ["--timeout", "31"], ["--socks-port", "65536"],
    ["--asn", "../../escape"], ["--sizes", "1024,1048577"], ["--sizes", "1024,1024"],
    ["--sizes", "32768,1024"], ["--echo-path", "/foo?x=1"], ["--host", "-option"], ["--port"]])
def test_invalid_inputs_before_network(tmp_path, args):
    handler = type("Response", (Fault,), {"requests": []})
    with origin(handler) as port:
        result = run_probe(tmp_path, port, *args)
    assert result["verdict"] == "error"
    assert handler.requests == []
    assert not (tmp_path / "state").exists()


def row(size, duration=10, completed=True, direction="download"):
    result = {"bytes": size, "completed": completed, "rtt_ms": duration if completed else None, "direction": direction}
    if not completed:
        result["error_kind"] = "network"
    return result


@pytest.mark.parametrize("rows,verdict,threshold", [
    ([row(1024), row(32768)], "ok", None),
    ([row(1024), row(32768, 100)], "ok", None),
    ([row(1024), row(32768, 1000)], "throttled", 32768),
    ([row(1024), row(32768, completed=False)], "throttled", 32768),
    ([row(1024, completed=False), row(32768, completed=False)], "blocked", None),
    ([row(1024), row(4096)], "unknown", None),
    ([row(32768)], "unknown", None),
    ([row(1024, completed=False), row(4096), row(32768)], "unknown", None),
])
def test_classification_without_host_timing(rows, verdict, threshold):
    result = probe.classify(rows)
    assert result["verdict"] == verdict
    assert result["threshold_bytes"] == threshold


def test_canary_rejects_corrupt_upload_and_invalid_bounds(tmp_path):
    with origin() as port:
        for query, body in [("1024", b"x" * 1024), ("1048577", b""), ("1&bytes=2", b"x")]:
            result = subprocess.run(["curl", "--disable", "--silent", "--proxy", "", "--noproxy", "*",
                "--max-time", "2", "--data-binary", "@-", "--output", os.devnull, "--write-out", "%{http_code}",
                f"http://127.0.0.1:{port}/__throttle_probe?bytes={query}"], input=body, capture_output=True)
            assert result.stdout == b"400"


def test_hash_manifest_and_state(tmp_path):
    result = subprocess.run([sys.executable, str(ROOT / "scripts/payload_probe_content.py"), "--hashes", "32768,65536"],
        capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == [{"expected_bytes": n, "sha256": hashlib.sha256(probe.payload(n)).hexdigest()} for n in (32768, 65536)]
    with origin() as port:
        args = ["--host", "localhost", "--port", str(port), "--scheme", "http", "--asn", "64500", "--sizes", "1024,32768"]
        result = subprocess.run(["bash", str(SCRIPT), *args], env=dict(os.environ, XDG_STATE_HOME=str(tmp_path)), capture_output=True, text=True)
    state = tmp_path / "vpn-deploy/payload-throttle/AS64500.json"
    assert json.loads(state.read_text()) == json.loads(result.stdout)
    assert state.stat().st_mode & 0o777 == 0o600
    assert list(state.parent.iterdir()) == [state]


def test_fixed_payload_vectors():
    assert hashlib.sha256(probe.payload(32768)).hexdigest() == "80e00fc9e65a58c5ad59c399511a2ed5f27140f43e3b58f93c2f00a0c0df8816"
    assert hashlib.sha256(probe.payload(65536)).hexdigest() == "ed487b9ebb4e4ee04d86b44bc4eff46f6689bae9b8c7d8c598c57b8110a7e993"
    assert hashlib.sha256(probe.payload(262144)).hexdigest() == "b1882646e3ee80170bd9207304f77c71d388b0a786d53e5e7f4e16fb22e8b6dc"


def test_one_mib_verified_tls_download_upload_through_explicit_socks(tmp_path):
    cert, context = owned_tls(tmp_path)
    with origin(tls=context) as port, socks() as proxy:
        result = run_probe(tmp_path, port, "--scheme", "https", "--ca-file", str(cert),
                           "--sizes", "1048576", "--upload", "--socks-port", str(proxy.server_address[1]))
    assert [(row["bytes"], row["direction"], row["completed"]) for row in result["sizes"]] == [
        (1048576, "download", True), (1048576, "upload", True),
    ]
    assert proxy.targets == [("localhost", port), ("localhost", port)]


@pytest.mark.parametrize("size", [1, 32768, 262144, 1048576])
def test_head_returns_exact_object_metadata_without_body(size):
    with origin() as port, socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
        connection.sendall(f"HEAD /__throttle_probe?bytes={size} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode())
        wire = bytearray()
        while chunk := connection.recv(4096):
            wire.extend(chunk)
    headers, body = bytes(wire).split(b"\r\n\r\n", 1)
    assert headers.startswith(b"HTTP/1.1 200 ")
    assert f"Content-Length: {size}\r\n".encode() in headers + b"\r\n"
    assert b"Cache-Control: no-store" in headers
    assert b"Content-Range:" not in headers and b"Content-Encoding:" not in headers
    assert body == b""


def test_head_completes_while_another_worker_receives_a_real_body():
    entered = threading.Event()

    class Receiving(canary.Handler):
        def do_POST(self):
            entered.set()
            super().do_POST()

    data = probe.payload(32768)
    with origin(Receiving) as port, socket.create_connection(("127.0.0.1", port), timeout=2) as upload:
        upload.sendall(b"POST /__throttle_probe?bytes=32768 HTTP/1.1\r\nHost: localhost\r\nContent-Length: 32768\r\n\r\n" + data[:1])
        assert entered.wait(2), "the upload must actually occupy a handler"
        control = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            control.request("HEAD", "/__throttle_probe?bytes=32768")
            response = control.getresponse()
            assert response.status == 200 and response.getheader("Content-Length") == "32768"
            assert response.read() == b""
        finally:
            control.close()
        upload.sendall(data[1:])
        response = http.client.HTTPResponse(upload)
        response.begin()
        assert response.status == 200 and response.read() == data


def test_canary_capacity_refuses_extra_connection_and_recovers_after_deadlines():
    occupied = threading.Barrier(canary.Server.max_workers + 1)
    released = threading.Semaphore(0)
    expired = threading.Semaphore(0)
    stop_upload = threading.Event()

    class ObservedServer(canary.Server):
        def process_request_thread(self, request, client_address):
            super().process_request_thread(request, client_address)
            released.release()

    class Waiting(canary.Handler):
        def expire(self):
            super().expire()
            expired.release()

        def do_POST(self):
            occupied.wait(timeout=2)
            super().do_POST()

    connections = []
    def trickle_upload():
        for value in probe.payload(1024):
            if stop_upload.wait(.1):
                return
            for connection in connections:
                with suppress(OSError):
                    connection.sendall(bytes([value]))

    with origin(Waiting, server_type=ObservedServer) as port:
        uploader = None
        try:
            for _ in range(canary.Server.max_workers):
                connection = socket.create_connection(("127.0.0.1", port), timeout=12)
                connections.append(connection)
                connection.sendall(b"POST /__throttle_probe?bytes=1024 HTTP/1.1\r\nHost: localhost\r\nContent-Length: 1024\r\n\r\n")
            occupied.wait(timeout=2)
            with socket.create_connection(("127.0.0.1", port), timeout=2) as overflow:
                with suppress(ConnectionResetError):
                    overflow.sendall(b"HEAD /__throttle_probe?bytes=1024 HTTP/1.1\r\nHost: localhost\r\n\r\n")
                    assert overflow.recv(1024) == b""
            uploader = threading.Thread(target=trickle_upload)
            uploader.start()
            for connection in connections:
                assert connection.recv(1024) == b""
        finally:
            stop_upload.set()
            if uploader is not None:
                uploader.join(timeout=2)
                assert not uploader.is_alive()
            for connection in connections:
                connection.close()
        for _ in range(canary.Server.max_workers):
            assert expired.acquire(timeout=2), "active bodies must be closed by the total deadline"
            assert released.acquire(timeout=2), "expired workers must return their admission slots"
        control = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            control.request("HEAD", "/__throttle_probe?bytes=1024")
            response = control.getresponse()
            assert response.status == 200 and response.read() == b""
        finally:
            control.close()


def test_real_timeout_and_truncated_body_are_not_completed(tmp_path):
    class Stall(Fault):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "1024")
            self.end_headers()
            threading.Event().wait(1.5)

    with origin(Stall) as port:
        result = run_probe(tmp_path, port, "--sizes", "1024", "--timeout", "1")
    assert result["verdict"] == "blocked"
    assert result["sizes"][0]["error_kind"] == "network"
    with origin(type("Truncated", (Fault,), {"mode": "truncated"})) as port:
        result = run_probe(tmp_path, port, "--sizes", "1024")
    assert not result["sizes"][0]["completed"]


def test_canary_total_deadline_stops_trickled_upload():
    class ShortDeadline(canary.Handler):
        def setup(self):
            super().setup()
            self.deadline.cancel()
            self.deadline = threading.Timer(0.2, self.expire)
            self.deadline.start()

    with origin(ShortDeadline) as port, socket.create_connection(("127.0.0.1", port)) as connection:
        connection.settimeout(2)
        connection.sendall(b"POST /__throttle_probe?bytes=1024 HTTP/1.1\r\nHost: localhost\r\nContent-Length: 1024\r\n\r\nx")
        assert connection.recv(1024) == b""


def test_socks_requires_explicit_asn_before_any_discovery(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("discovery must not execute for an incomplete SOCKS request")
    monkeypatch.setattr(probe.subprocess, "run", forbidden)
    with pytest.raises(ValueError, match="proxy-requires-asn"):
        probe.probe(["--host", "control.example", "--socks-port", "1080", "--no-state"])


def test_constant_transfer_rate_is_not_payload_throttling():
    rows = [row(size, size // 1024 * 10) for size in (1024, 4096, 16384, 32768, 65536)]
    assert probe.classify(rows)["verdict"] == "ok"


def test_upload_has_its_own_rate_baseline():
    rows = [row(size, size // 1024 * 10) for size in (1024, 4096, 32768)]
    rows += [row(1024, 100, direction="upload"), row(32768, 3200, direction="upload")]
    assert probe.classify(rows)["verdict"] == "ok"
    rows[-1]["rtt_ms"] = 10000
    assert probe.classify(rows)["verdict"] == "throttled"


@pytest.mark.parametrize("seed", ["0", "1", "2", "3"])
@pytest.mark.parametrize("direction", ["download", "upload"])
@pytest.mark.parametrize("reverse", [False, True])
def test_proven_cliff_survives_unknown_direction_and_hash_order(seed, direction, reverse):
    other = "upload" if direction == "download" else "download"
    rows = [row(1024, direction=direction), row(32768, completed=False, direction=direction),
            row(1024, completed=False, direction=other), row(32768, direction=other)]
    if reverse:
        rows.reverse()
    result = subprocess.run([sys.executable, "-c",
        ("import json, sys; from payload_probe_content import classify; "
         "print(json.dumps(classify(json.load(sys.stdin))))")],
        input=json.dumps(rows), text=True, capture_output=True, check=True,
        env=dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=str(ROOT / "scripts")), timeout=10)
    classified = json.loads(result.stdout)
    assert classified["verdict"] == "throttled"
    assert classified["threshold_bytes"] == 32768


@pytest.mark.parametrize("direction", ["download", "upload"])
@pytest.mark.parametrize("reverse", [False, True])
def test_multiple_cliffs_report_smallest_proven_threshold(direction, reverse):
    other = "upload" if direction == "download" else "download"
    rows = [row(1024, direction=direction), row(65536, completed=False, direction=direction),
            row(32768, completed=False, direction=direction), row(1024, direction=other),
            row(32768, completed=False, direction=other), row(16384, 1000, direction=other)]
    if reverse:
        rows.reverse()
    result = probe.classify(rows)
    assert result["verdict"] == "throttled"
    assert result["threshold_bytes"] == 16384


@pytest.mark.parametrize("rows,verdict", [
    ([row(1024), row(32768), row(1024, direction="upload")], "unknown"),
    ([row(1024), row(32768), row(32768, direction="upload")], "unknown"),
    ([row(1024), row(32768), row(1024, completed=False, direction="upload"),
      row(32768, direction="upload")], "unknown"),
    ([row(1024, completed=False), row(32768, completed=False),
      row(1024, completed=False, direction="upload"), row(32768, completed=False, direction="upload")], "blocked"),
])
def test_combined_direction_qualification(rows, verdict):
    result = probe.classify(rows)
    assert result["verdict"] == verdict
    assert result["threshold_bytes"] is None


@pytest.mark.parametrize("exit_code,error_kind", [(16, "network"), (92, "network"),
    (28, "network"), (35, "network"), (56, "network"), (60, "unexpected-response"),
    (63, "unexpected-response"), (0, "payload-mismatch")])
def test_injected_curl_exit_classification(tmp_path, monkeypatch, exit_code, error_kind):
    output = b"wrong body\n200 0.01" if exit_code == 0 else b"\n000 0.01"
    real_popen = subprocess.Popen

    def exit_process(command, **kwargs):
        assert command[0] == "curl"
        return real_popen([sys.executable, "-c",
            "import sys; sys.stdout.buffer.write(bytes.fromhex(sys.argv[1])); sys.exit(int(sys.argv[2]))",
            output.hex(), str(exit_code)], **kwargs)

    monkeypatch.setattr(probe.subprocess, "Popen", exit_process)
    args = probe.arguments(["--host", "localhost", "--asn", "64500"])
    failure = probe.transfer(args, 32768, tmp_path)
    assert failure["completed"] is False
    assert failure["error_kind"] == error_kind
    blocked = probe.classify([failure])
    cliff = probe.classify([row(1024), failure])
    if error_kind == "network":
        assert blocked["verdict"] == "blocked"
        assert cliff["verdict"] == "throttled"
        assert cliff["threshold_bytes"] == 32768
    else:
        assert blocked["verdict"] == "error"
        cliff = probe.classify([row(1024), row(65536, completed=False), failure])
        assert cliff["verdict"] == "error"
        assert cliff["error_kind"] == error_kind
        assert cliff["threshold_bytes"] is None


@contextmanager
def cutting_origin(down=None, up=None, end="silence", idle_cut=False):
    """Raw HTTP/1.1 origin that stops answering after a per-connection byte count.

    down/up count cumulative bytes this server sent/received on one connection;
    idle_cut stops answering when a connection pauses between requests.
    """
    listener = socket.create_server(("127.0.0.1", 0))
    release = threading.Event()

    def cut(connection):
        if end == "silence":
            release.wait(5)
        elif end == "rst":
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")

    def serve(connection):
        sent = got = 0
        buffer = b""
        with connection:
            while True:
                connection.settimeout(0.5 if idle_cut and sent else 10)
                while b"\r\n\r\n" not in buffer:
                    try:
                        chunk = connection.recv(4096)
                    except TimeoutError:
                        cut(connection)
                        return
                    if not chunk:
                        return
                    got += len(chunk)
                    buffer += chunk
                    if up is not None and got >= up:
                        cut(connection)
                        return
                head, _, buffer = buffer.partition(b"\r\n\r\n")
                size = int(head.split(b"bytes=")[1].split()[0])
                length = int(head.lower().split(b"content-length:")[1].split()[0]) if b"content-length:" in head.lower() else 0
                while len(buffer) < length:
                    chunk = connection.recv(65536)
                    if not chunk:
                        return
                    got += len(chunk)
                    buffer += chunk
                    if up is not None and got >= up:
                        cut(connection)
                        return
                buffer = buffer[length:]
                response = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % size + probe.payload(size)
                allowed = len(response) if down is None else down - sent
                connection.sendall(response[:allowed])
                sent += min(allowed, len(response))
                if allowed < len(response):
                    cut(connection)
                    return

    def accept():
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=serve, args=(connection,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    try:
        yield listener.getsockname()[1]
    finally:
        release.set()
        listener.close()


def steps(result):
    return {row["mode"] if row["mode"] != "upload" else f"upload-{row['bytes']}": row for row in result["connection"]["steps"]}


def test_connection_checks_pass_against_the_real_canary(tmp_path):
    with origin() as port:
        result = run_probe(tmp_path, port, "--sizes", "1024", "--connection-checks", "--idle", "1", "--timeout", "2")
    assert result["connection"]["verdict"] == "ok"
    rows = steps(result)
    assert set(rows) == {"reuse", "fresh", "upload-20480", "upload-65536", "idle-resume"}
    assert all(row["completed"] and row["end"] is None and row["stall_bytes"] is None for row in rows.values())
    assert rows["reuse"]["requests"] == rows["fresh"]["requests"] == 12


@pytest.mark.parametrize("end", ["silence", "fin", "rst"])
def test_reused_connection_stalls_at_cumulative_byte_while_fresh_connections_pass(tmp_path, end):
    with cutting_origin(down=20000, end=end) as port:
        result = run_probe(tmp_path, port, "--sizes", "1024", "--connection-checks", "--upload-sizes", "4096",
                           "--idle", "1", "--timeout", "1")
    rows = steps(result)
    assert result["connection"]["verdict"] == "per-connection-cut"
    assert rows["fresh"]["completed"] and rows["fresh"]["requests"] == 12
    assert rows["upload-4096"]["completed"] and rows["idle-resume"]["completed"]
    assert not rows["reuse"]["completed"] and rows["reuse"]["direction"] == "download"
    assert rows["reuse"]["end"] == end
    assert 0 < rows["reuse"]["requests"] < 12
    if end != "rst":
        assert rows["reuse"]["stall_bytes"] == 20000


@pytest.mark.parametrize("end", ["silence", "fin"])
def test_large_upload_without_reply_reports_upload_direction(tmp_path, end):
    with cutting_origin(up=20000, end=end) as port:
        result = run_probe(tmp_path, port, "--sizes", "1024", "--connection-checks", "--upload-sizes", "1024,20480",
                           "--idle", "1", "--timeout", "1")
    rows = steps(result)
    assert result["connection"]["verdict"] == "failed"
    assert rows["upload-1024"]["completed"] and rows["reuse"]["completed"] and rows["fresh"]["completed"]
    assert not rows["upload-20480"]["completed"]
    assert rows["upload-20480"]["direction"] == "upload" and rows["upload-20480"]["end"] == end
    assert rows["upload-20480"]["stall_bytes"] >= 20480


def test_idle_then_resume_reports_the_resume_phase(tmp_path):
    with cutting_origin(idle_cut=True) as port:
        result = run_probe(tmp_path, port, "--sizes", "1024", "--connection-checks", "--upload-sizes", "1024",
                           "--idle", "1", "--timeout", "1")
    rows = steps(result)
    assert rows["reuse"]["completed"] and rows["fresh"]["completed"]
    row = rows["idle-resume"]
    assert not row["completed"] and row["phase"] == "resume" and row["end"] == "silence"
    assert row["stall_bytes"] > 8192


def test_keepalive_refusal_is_not_reported_as_a_cut(tmp_path):
    class Closing(canary.Handler):
        def send_header(self, name, value):
            super().send_header(name, value)
            if name == "Content-Length":
                super().send_header("Connection", "close")

    with origin(Closing) as port:
        result = run_probe(tmp_path, port, "--sizes", "1024", "--connection-checks", "--idle", "1", "--timeout", "2")
    rows = steps(result)
    assert all(rows[mode]["error_kind"] == "no-keepalive" and rows[mode]["end"] is None for mode in ("reuse", "idle-resume"))
    assert rows["fresh"]["completed"] and result["connection"]["verdict"] == "failed"


def test_local_proxy_failure_is_not_a_path_reset(tmp_path):
    unused = socket.socket()
    unused.bind(("127.0.0.1", 0))
    proxy = unused.getsockname()[1]
    unused.close()
    with origin(canary.Handler) as port:
        result = run_probe(tmp_path, port, "--sizes", "1024", "--connection-checks", "--idle", "1", "--timeout", "1",
                           "--socks-port", str(proxy), "--asn", "AS64496")
    rows = steps(result)
    assert {row.get("error_kind") for row in rows.values()} == {"proxy-failure"}
    assert all(row["end"] is None for row in rows.values()) and result["connection"]["verdict"] == "failed"


@pytest.mark.parametrize("args", [["--stream-chunk", "200", "--stream-total", "100"], ["--stream-chunk", "1", "--stream-total", "257"],
                                  ["--idle", "0"], ["--idle", "9"], ["--upload-sizes", "20480,1024"],
                                  ["--stream-chunk", "15361", "--stream-total", "98304"]])
def test_invalid_connection_inputs_before_network(tmp_path, args):
    handler = type("Response", (Fault,), {"requests": []})
    with origin(handler) as port:
        result = run_probe(tmp_path, port, "--connection-checks", *args)
    assert result["verdict"] == "error" and handler.requests == []
