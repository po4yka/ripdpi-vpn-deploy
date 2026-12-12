"""Generated recipient targets fetch real payloads through the delivery handler."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

import pytest
import test_subscription_retention
from vpnd.commands.share import build_sub_urls

service = test_subscription_retention.service


@contextmanager
def delivery_server(service):
    server = ThreadingHTTPServer(("127.0.0.1", 0), service.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        assert not thread.is_alive()


def prepare_subscription(service):
    token = "SyntheticDeliveryBoundary00000001"
    digest = service._hash(token)
    body = b'{"outbounds":[]}'
    (service.SUBSCRIPTION_DIR / "sub" / digest).write_bytes(body)
    meta = service.SUBSCRIPTION_DIR / "sub" / (digest + ".meta")
    meta.write_text("{}")
    return token, digest, body, meta


def test_share_redirect_requires_a_live_grant_and_never_returns_profile_bytes(service):
    token, digest, body, _ = prepare_subscription(service)
    document = {"schema_version": 1, "client": "phone", "expires": "",
                "payload_b64": base64.b64encode(body).decode("ascii")}
    service._publish_subscription(digest, json.dumps(document).encode())
    with delivery_server(service) as server:
        base = f"http://127.0.0.1:{server.server_port}/share/{token}/"
        for name in ("", "index.html", "qr.svg", "qr-ripdpi.svg"):
            with urlopen(base + name, timeout=3) as response:
                assert response.headers["X-Accel-Redirect"] == f"/_vpn_share/{digest}/{name or 'index.html'}"
                assert response.read() == b""
        for name in ("config.singbox.json", "../index.html", "nested/qr.svg", "index.html?extra"):
            with pytest.raises(HTTPError) as unknown:
                urlopen(base + name, timeout=3)
            assert unknown.value.code == 404
        path = service.SUBSCRIPTION_DIR / "sub" / (digest + ".document")
        path.write_text(json.dumps(dict(document, expires="2000-01-01T00:00:00Z")))
        with pytest.raises(HTTPError) as expired:
            urlopen(base, timeout=3)
        assert expired.value.code == 410 and not expired.value.headers.get("X-Accel-Redirect")
        path.write_text(json.dumps(document))
        service.REVOKED_FILE.write_text(digest + "\n")
        with pytest.raises(HTTPError) as revoked:
            urlopen(base + "qr.svg", timeout=3)
        assert revoked.value.code == 410 and not revoked.value.headers.get("X-Accel-Redirect")
    audit = subprocess.run(
        [sys.executable, Path(__file__).resolve().parents[2] / "scripts/sub-reads-filter.py", "--route", "share"],
        input=service.READS_LOG.read_text(), capture_output=True, text=True, check=True,
    ).stdout
    assert token not in audit and digest not in audit
    assert [json.loads(line)["outcome"] for line in audit.splitlines()] == ["consumed"] * 4 + ["expired", "revoked"]


def test_generated_import_and_qr_targets_serve_exact_payload_and_retain_authority(service):
    token, digest, body, meta = prepare_subscription(service)
    with delivery_server(service) as server:
        urls = build_sub_urls("http://127.0.0.1:" + str(server.server_port), token)
        imported = parse_qs(urlsplit(urls.singbox_deeplink).query)["url"][0]
        for target in (urls.subscription_url, imported, urls.qr_uri):
            with urlopen(target, timeout=3) as response:
                assert response.status == 200
                assert response.headers.get_content_type() == "application/json"
                assert response.headers["Cache-Control"] == "no-store"
                assert response.headers["Referrer-Policy"] == "no-referrer"
                assert response.read() == body
        meta.write_text(json.dumps({"expires": 0}))
        with pytest.raises(HTTPError) as expired:
            urlopen(imported, timeout=3)
        assert expired.value.code == 410
        meta.write_text("{}")
        service.REVOKED_FILE.write_text(digest + "\n")
        with pytest.raises(HTTPError) as revoked:
            urlopen(urls.qr_uri, timeout=3)
        assert revoked.value.code == 410
