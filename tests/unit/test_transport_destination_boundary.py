"""Policy and real socket helper behavior; fixture gateways are not native proof."""
from __future__ import annotations

from contextlib import contextmanager, suppress
import copy
import errno
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import time

import pytest

from transport_destination_policy import (DestinationPolicy, IPV4_DENY, IPV6_DENY,
                                          PolicyError, canonical_name, check_deny_data, load_deny_list,
                                          normalize_address)
import transport_egress_normalizer as normalizer
import transport_socks as wire

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def fixture_loopback_transport(monkeypatch):
    if sys.platform == 'darwin':
        bind, connect, connect_ex = socket.socket.bind, socket.socket.connect, socket.socket.connect_ex
        def local(endpoint):
            return ('127.0.0.1', endpoint[1]) if endpoint[0] == '127.0.0.55' else endpoint
        monkeypatch.setattr(socket.socket, 'bind', lambda stream, endpoint: bind(stream, local(endpoint)))
        monkeypatch.setattr(socket.socket, 'connect', lambda stream, endpoint: connect(stream, local(endpoint)))
        monkeypatch.setattr(socket.socket, 'connect_ex', lambda stream, endpoint: connect_ex(stream, local(endpoint)))


def config(port=12080, backend_port=12090):
    return {"schema_version": 1, "runtime_uid": max(os.geteuid(), 501),
            "backends": {"direct": {"address": "127.0.0.55", "port": backend_port,
                                     "username": "gateway-direct", "password": "synthetic-backend-secret-" + "b" * 20,
                                     "udp_source_port_min": 20000, "udp_source_port_max": 20007}},
            "listeners": [{"name": "direct_xray", "address": "127.0.0.1", "port": port,
                           "frontend_uid": max(os.geteuid(), 501) + 1, "username": "normalizer-direct-xray",
                           "password": "synthetic-frontend-secret-" + "a" * 20, "backend": "direct",
                           "udp_port_min": 21000, "udp_port_max": 21007}],
            "resolver": {"nameservers": ["192.0.2.53"], "timeout_seconds": 1,
                         "attempts": 1, "lookup_timeout_seconds": 1, "workers": 2},
            "policy": {"owned_addresses": ["192.0.2.10"], "management_tcp_ports": [22, 12090],
                       "management_udp_ports": [12090]},
            "limits": {"max_connections": 8, "max_associations": 4, "max_pending_packets": 4,
                       "max_datagram_bytes": 4096, "max_bindings_per_association": 4,
                       "handshake_seconds": 1, "connect_seconds": 1, "idle_seconds": 300,
                       "udp_quarantine_seconds": 240}}


@pytest.mark.parametrize("address", ["0.0.0.0", "0.4.3.2", "10.1.2.3", "100.64.1.2", "127.8.9.10",
                                     "169.254.169.254", "172.31.4.5", "192.168.1.1", "224.2.3.4",
                                     "240.1.2.3", "255.255.255.255", "::", "::1", "fc00::2",
                                     "fe80::4", "ff01::2", "::ffff:127.0.0.1", "::ffff:10.1.2.3",
                                     "198.18.0.1", "198.19.255.254", "64:ff9b::a01:203",
                                     "2002:a01:203::1"])
def test_forbidden_representations_share_policy(address):
    assert not DestinationPolicy().allows(address, 443, "tcp")
    assert not DestinationPolicy().allows(address, 53, "udp")


@pytest.mark.parametrize("address", ["192.0.2.80", "198.51.100.4", "8.8.8.8", "2001:db8::80", "::ffff:192.0.2.80"])
def test_public_shaped_fixture_authorities_are_admitted(address):
    assert DestinationPolicy().allows(address, 443, "tcp")


def test_owned_management_and_mixed_answers_keep_public_capability():
    policy = DestinationPolicy(["192.0.2.10"], [22], [22])
    assert not policy.allows("::ffff:192.0.2.10", 22, "tcp")
    assert policy.allows("192.0.2.10", 443, "tcp")
    assert policy.allows("192.0.2.11", 22, "tcp")
    assert policy.admitted_candidates(["127.0.0.1", "::ffff:192.0.2.80"], 443, "tcp") == ("192.0.2.80",)
    with pytest.raises(PolicyError, match="destination-denied"):
        policy.admitted_candidates(["::ffff:127.0.0.1"], 443, "tcp")


def test_cli_policy_is_the_exact_canonical_table():
    result = subprocess.run([sys.executable, str(ROOT / "scripts/transport_destination_policy.py"), "--print-policy"],
                            capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == {"ipv4": list(IPV4_DENY), "ipv6": list(IPV6_DENY)}


@pytest.mark.parametrize("value", ["", "a..example", "name\x00.example", "bad name", "-bad.example", "a" * 64 + ".test"])
def test_invalid_names_are_bounded_and_categorical(value):
    with pytest.raises(PolicyError, match="invalid-name"):
        canonical_name(value)


def test_names_are_absolute_canonical_and_idna():
    assert canonical_name("Example.TEST") == "example.test."
    assert canonical_name("bücher.example") == "xn--bcher-kva.example."
    assert canonical_name("_service.example") == "_service.example."
    assert str(normalize_address("::ffff:192.0.2.80")) == "192.0.2.80"


@pytest.mark.parametrize("value", ["faß.de", "FAẞ.de", "Faẞ.de", "faẞ.de", "βόλος.example", "a\u200cb.example", "a\u200db.example",
                                   "fullwidth\uff0eexample", "\uff41.example", "soft\u00adhyphen.example"])
def test_lossy_unicode_names_refuse_in_policy_and_socks_wire(value):
    with pytest.raises(PolicyError, match="invalid-name"):
        canonical_name(value)
    encoded = value.encode("utf-8")
    frame = bytes(3) + bytes([3, len(encoded)]) + encoded + struct.pack("!H", 9000)
    with pytest.raises(wire.WireError, match="invalid-name"):
        wire.datagram(frame, 4096)


@pytest.mark.parametrize("value,expected", [
    ("BÜCHER.example", "xn--bcher-kva.example."), ("xn--fa-hia.de", "xn--fa-hia.de."),
    ("XN--FA-HIA.DE", "xn--fa-hia.de."),
    ("xn--nxasmm1c.example", "xn--nxasmm1c.example."),
])
def test_lossless_names_and_explicit_alabel_identity_remain_supported(value, expected):
    assert canonical_name(value) == expected


@pytest.mark.parametrize("frame", [b"", b"\0\0\1\1" + bytes(6), b"\1\0\0\1" + bytes(6),
                                   b"\0\0\0\x09" + bytes(6), b"\0\0\0\3\xffx", b"\0\0\0\1" + bytes(6)])
def test_malformed_udp_never_becomes_a_destination(frame):
    with pytest.raises(wire.WireError):
        wire.datagram(frame, 4096)


def test_wire_literal_normalization_and_fragmented_authentication():
    frame = b"\0\0\0\4" + socket.inet_pton(socket.AF_INET6, "::ffff:192.0.2.80") + struct.pack("!H", 9000) + b"data"
    assert wire.datagram(frame, 4096) == ("192.0.2.80", 9000, b"data")
    assert wire.encoded_datagram("::ffff:192.0.2.80", 9000, b"data", 4096)[3] == 1
    message = wire.upstream_auth("user", "password")
    for length in range(len(message)):
        with pytest.raises(wire.NeedMore):
            wire.authentication(message[:length], "user", "password")
    assert wire.authentication(message, "user", "password")[1] == b"\1\0"


@pytest.mark.parametrize("mutation", ["boolean", "uid", "wildcard", "password", "pool", "endpoint", "resolver", "lifetime", "unknown"])
def test_strict_configuration_rejects_unsafe_authority(mutation):
    value = config()
    if mutation == "boolean":
        value["schema_version"] = True
    elif mutation == "uid":
        value["listeners"][0]["frontend_uid"] = value["runtime_uid"]
    elif mutation == "wildcard":
        value["listeners"][0]["address"] = "0.0.0.0"
    elif mutation == "password":
        value["listeners"][0]["password"] = value["backends"]["direct"]["password"]
    elif mutation == "pool":
        value["listeners"][0]["udp_port_min"] = 20000
    elif mutation == "endpoint":
        value["listeners"][0]["port"] = 21000
    elif mutation == "resolver":
        value["resolver"]["nameservers"] = ["127.0.0.53"]
    elif mutation == "lifetime":
        value["limits"]["lifetime_seconds"] = 300
    else:
        value["sensitive-marker"] = "sensitive-marker"
    with pytest.raises(normalizer.NormalizerError) as error:
        normalizer.validate_config(value)
    assert "sensitive-marker" not in str(error.value)


def test_early_and_final_cli_validation_remain_read_only_and_redacted(tmp_path):
    value = config()
    for argument, document in (("--validate", value), ("--validate-input", copy.deepcopy(value))):
        if argument == "--validate-input":
            document.pop("runtime_uid")
            document["listeners"][0].pop("frontend_uid")
        result = subprocess.run([sys.executable, str(ROOT / "scripts/transport_egress_normalizer.py"), argument, "--config", "-"],
                                input=json.dumps(document), text=True, capture_output=True, timeout=2)
        assert result.returncode == 0 and result.stdout == "normalizer-config-valid\n"
    result = subprocess.run([sys.executable, str(ROOT / "scripts/transport_egress_normalizer.py"), "--secret-marker"],
                            text=True, capture_output=True)
    assert result.returncode != 0 and "secret-marker" not in result.stdout + result.stderr
    candidate = tmp_path / "config.json"
    candidate.write_text(json.dumps(value))
    candidate.chmod(0o644)
    with pytest.raises(normalizer.NormalizerError, match="unsafe-config-file"):
        normalizer.load_config(str(candidate))


def test_printable_ascii_space_is_valid_private_authority():
    value = config()
    value["listeners"][0]["password"] = "synthetic secret with spaces " + "a" * 20
    assert normalizer.validate_config(value) is value


class Clock:
    def __init__(self):
        self.value = 0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class OwnedResolver:
    def __init__(self):
        self.calls = []
        self.answers = {"public.test.": ["127.0.0.1", "192.0.2.80"],
                        "next.test.": ["192.0.2.81"], "v6.test.": ["2001:db8::80"],
                        "private.test.": ["127.0.0.1"]}

    def resolve(self, name, port, network, cancelled=lambda: False):
        self.calls.append((name, port, network))
        return self.answers.get(name, [])

    def close(self):
        pass


class WireGateway:
    """Real sockets with an explicit fixture protocol peer, not Xray evidence."""
    def __init__(self):
        self.stop = threading.Event()
        for _ in range(32):
            tcp = socket.socket()
            udp = None
            try:
                udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                tcp.bind(("127.0.0.55", 0))
                port = tcp.getsockname()[1]
                udp.bind(("127.0.0.55", port))
            except OSError as error:
                tcp.close()
                if udp is not None:
                    udp.close()
                if error.errno != errno.EADDRINUSE:
                    raise
            else:
                with udp:
                    relay = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    try:
                        relay.bind(("127.0.0.55", 0))
                    except OSError:
                        relay.close()
                        tcp.close()
                        raise
                self.tcp, self.udp, self.port = tcp, relay, port
                self.relay_address = "127.0.0.55"
                self.relay_port = relay.getsockname()[1]
                break
        else:
            raise RuntimeError("fixture-gateway-port-exhausted")
        self.tcp.listen()
        self.tcp.settimeout(0.1)
        self.udp.settimeout(0.1)
        self.records = []
        self.source = None
        self.workers = []
        for target in (self._accept, self._udp):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.workers.append(thread)

    def _accept(self):
        while not self.stop.is_set():
            try:
                connection, _ = self.tcp.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            thread = threading.Thread(target=self._control, args=(connection,), daemon=True)
            thread.start()
            self.workers.append(thread)

    def _control(self, connection):
        with connection:
            connection.settimeout(2)
            try:
                normalizer._frame(connection, wire.greeting)
                connection.sendall(b"\x05")
                connection.sendall(b"\x02")
                normalizer._frame(connection, lambda data: wire.authentication(data, "gateway-direct", "synthetic-backend-secret-" + "b" * 20))
                connection.sendall(b"\x01\x00")
                _, command, host, port = normalizer._frame(connection, wire.request)
                self.records.append((command, host, port))
                connection.sendall(wire.reply(self.relay_address, self.relay_port) if command == 3 else wire.reply("127.0.0.1", self.port))
                while not self.stop.is_set():
                    data = connection.recv(16384)
                    if not data:
                        if command == 1:
                            connection.sendall(b"after-half-close")
                        return
                    if command == 1:
                        connection.sendall(data)
            except (OSError, ValueError):
                return

    def _udp(self):
        while not self.stop.is_set():
            try:
                frame, source = self.udp.recvfrom(65508)
            except socket.timeout:
                continue
            except OSError:
                return
            self.source = source
            host, port, payload = wire.datagram(frame, 65507)
            self.records.append(("udp", host, port, payload))
            self.udp.sendto(frame, source)

    def close(self):
        self.stop.set()
        self.tcp.close()
        self.udp.close()
        for worker in self.workers:
            worker.join(0.2)


def test_gateway_reserves_independent_udp_relay_and_closes_colliding_candidates(monkeypatch):
    original_bind = socket.socket.bind
    owned = []
    blocked = []

    def occupy_udp_after_tcp_bind(stream, address):
        owned.append(stream)
        original_bind(stream, address)
        if (stream.type == socket.SOCK_STREAM and address == ("127.0.0.55", 0)
                and not blocked):
            blocked.append(stream.getsockname()[1])
            occupied = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            owned.append(occupied)
            try:
                original_bind(occupied, stream.getsockname())
            except OSError as error:
                occupied.close()
                if error.errno != errno.EADDRINUSE:
                    raise

    monkeypatch.setattr(socket.socket, "bind", occupy_udp_after_tcp_bind)
    gateway = None
    try:
        gateway = WireGateway()
        assert gateway.port != blocked[0]
        assert gateway.tcp.getsockname()[1] != gateway.udp.getsockname()[1]
        assert owned[0].fileno() == -1
    finally:
        if gateway is not None:
            gateway.close()
        for stream in owned:
            stream.close()


def auth(port, listener):
    connection = socket.create_connection(("127.0.0.1", port), timeout=2)
    connection.sendall(b"\x05\x01\x02")
    normalizer._frame(connection, lambda data: normalizer._expected(data, b"\x05\x02"))
    connection.sendall(wire.upstream_auth(listener["username"], listener["password"]))
    normalizer._frame(connection, lambda data: normalizer._expected(data, b"\x01\x00"))
    return connection


@contextmanager
def running(clock=None, mutate=lambda value: None):
    gateway = WireGateway()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        value = config(probe.getsockname()[1], gateway.port)
    mutate(value)
    resolver = OwnedResolver()
    server = normalizer.Normalizer(value, resolver=resolver, clock=clock or time.monotonic)
    server.start()
    worker = threading.Thread(target=server.serve, daemon=True)
    worker.start()
    try:
        yield server, value, resolver, gateway
    finally:
        server.stop()
        worker.join(2)
        gateway.close()


def udp_control(value):
    listener = value["listeners"][0]
    control = auth(listener["port"], listener)
    control.sendall(wire.upstream_request(3, "0.0.0.0", 0))
    _, host, port = normalizer._frame(control, wire.upstream_reply)
    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(0.5)
    return control, client, (host, port)


def send_name(client, relay, name, marker, port=9000):
    encoded = name.encode("utf-8")
    frame = bytes(3) + bytes([3, len(encoded)]) + encoded + struct.pack("!H", port) + marker
    client.sendto(frame, relay)
    return wire.datagram(client.recv(4096), 4096)


def test_tcp_domain_selection_relay_and_half_close():
    with running() as (_, value, resolver, gateway):
        connection = auth(value["listeners"][0]["port"], value["listeners"][0])
        name = b"public.test"
        connection.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack("!H", 9000))
        normalizer._frame(connection, wire.upstream_reply)
        connection.sendall(b"payload")
        assert connection.recv(7) == b"payload"
        connection.shutdown(socket.SHUT_WR)
        assert connection.recv(1024) == b"after-half-close"
        connection.close()
        assert (1, "192.0.2.80", 9000) in gateway.records
        assert resolver.calls == [("public.test.", 9000, "tcp")]


def test_named_udp_bindings_and_new_families_deliver_exactly_once():
    with running() as (_, value, resolver, gateway):
        control, client, relay = udp_control(value)
        try:
            for number in range(6):
                assert send_name(client, relay, "PUBLIC.test", bytes([number])) == ("192.0.2.80", 9000, bytes([number]))
            resolver.answers["public.test."] = ["127.0.0.1"]
            assert send_name(client, relay, "public.test", b"still-bound")[0] == "192.0.2.80"
            assert send_name(client, relay, "next.test", b"fresh-v4")[0] == "192.0.2.81"
            assert send_name(client, relay, "v6.test", b"fresh-v6")[0] == "2001:db8::80"
            with pytest.raises(socket.timeout):
                send_name(client, relay, "private.test", b"denied")
            assert send_name(client, relay, "v6.test", b"recovered")[2] == b"recovered"
            assert resolver.calls.count(("public.test.", 9000, "udp")) == 1
            records = [item for item in gateway.records if item[0] == "udp"]
            assert len(records) == 10
            assert all(item[1] not in ("127.0.0.1", "public.test.") for item in records)
        finally:
            control.close()
            client.close()


def test_empty_udp_payload_round_trips_and_keeps_destination_and_source_policy():
    with running() as (_, value, resolver, gateway):
        control, client, relay = udp_control(value)
        foreign = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        foreign.settimeout(0.1)
        try:
            assert send_name(client, relay, "public.test", b"") == ("192.0.2.80", 9000, b"")
            assert send_name(client, relay, "v6.test", b"") == ("2001:db8::80", 9000, b"")
            with pytest.raises(socket.timeout):
                send_name(client, relay, "private.test", b"")
            with pytest.raises(socket.timeout):
                send_name(foreign, relay, "public.test", b"")
            assert send_name(client, relay, "public.test", b"after-empty")[2] == b"after-empty"
            assert [record for record in gateway.records if record[0] == "udp"] == [
                ("udp", "192.0.2.80", 9000, b""), ("udp", "2001:db8::80", 9000, b""),
                ("udp", "192.0.2.80", 9000, b"after-empty"),
            ]
            assert resolver.calls.count(("public.test.", 9000, "udp")) == 1
        finally:
            control.close()
            client.close()
            foreign.close()


def test_active_tcp_and_udp_have_idle_not_absolute_age():
    clock = Clock()
    with running(clock) as (_, value, _, _):
        stream = auth(value["listeners"][0]["port"], value["listeners"][0])
        stream.sendall(wire.upstream_request(1, "192.0.2.80", 9000))
        normalizer._frame(stream, wire.upstream_reply)
        control, client, relay = udp_control(value)
        try:
            for _ in range(6):
                clock.advance(150)
                assert send_name(client, relay, "public.test", b"active")[2] == b"active"
                stream.sendall(b"active")
                assert stream.recv(6) == b"active"
            assert clock() > 300
        finally:
            control.close()
            client.close()
            stream.close()


def test_wrong_private_authentication_never_contacts_backend():
    with running() as (_, value, resolver, gateway):
        connection = socket.create_connection(("127.0.0.1", value["listeners"][0]["port"]), timeout=2)
        connection.sendall(b"\x05\x01\x02")
        normalizer._frame(connection, lambda data: normalizer._expected(data, b"\x05\x02"))
        connection.sendall(wire.upstream_auth(value["listeners"][0]["username"], "wrong-private-marker"))
        assert connection.recv(2) == b"\x01\x01"
        connection.close()
        assert gateway.records == [] and resolver.calls == []


def test_handshake_budget_is_absolute_across_frames():
    with running() as (_, value, _, gateway):
        connection = socket.create_connection(("127.0.0.1", value["listeners"][0]["port"]), timeout=2)
        connection.sendall(b"\x05\x01\x02")
        normalizer._frame(connection, lambda data: normalizer._expected(data, b"\x05\x02"))
        connection.sendall(b"\x01")
        time.sleep(1.1)
        assert connection.recv(2) == b"\x01\x01"
        connection.close()
        assert gateway.records == []


def test_fresh_association_resolves_changed_answer_and_existing_policy_is_rechecked():
    with running() as (server, value, resolver, gateway):
        old, client, relay = udp_control(value)
        fresh = fresh_client = None
        try:
            assert send_name(client, relay, "public.test", b"bound")[0] == "192.0.2.80"
            resolver.answers["public.test."] = ["127.0.0.1"]
            fresh, fresh_client, fresh_relay = udp_control(value)
            with pytest.raises(socket.timeout):
                send_name(fresh_client, fresh_relay, "public.test", b"new-private")
            assert send_name(client, relay, "public.test", b"old-public")[0] == "192.0.2.80"
            assert resolver.calls.count(("public.test.", 9000, "udp")) == 2
            server.policy = DestinationPolicy(["192.0.2.80"], [], [9000])
            with pytest.raises(socket.timeout):
                send_name(client, relay, "public.test", b"new-management")
            assert len([item for item in gateway.records if item[0] == "udp"]) == 2
        finally:
            old.close();client.close()
            if fresh:
                fresh.close();fresh_client.close()


def test_binding_exhaustion_and_wrong_source_cannot_reassign_association():
    with running(mutate=lambda value: value["limits"].update(max_bindings_per_association=1)) as (_, value, _, gateway):
        control, client, relay = udp_control(value)
        rogue = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rogue.settimeout(0.2)
        try:
            assert send_name(client, relay, "public.test", b"accepted")[2] == b"accepted"
            with pytest.raises(socket.timeout):
                send_name(rogue, relay, "public.test", b"wrong-source")
            with pytest.raises(socket.timeout):
                send_name(client, relay, "next.test", b"over-budget")
            assert send_name(client, relay, "public.test", b"recover")[2] == b"recover"
            assert len([item for item in gateway.records if item[0] == "udp"]) == 2
        finally:
            rogue.close()
            control.close()
            client.close()


@contextmanager
def resolver_pool(monkeypatch, **settings):
    worker = ("import sys,time;sys.path.insert(0,%r);import transport_egress_normalizer as n\n"
              "def answer(host,port,*_):\n"
              " if host.startswith('slow'): time.sleep(30)\n"
              " if host.startswith('broken'): n.os._exit(1)\n"
              " return [(2,1,6,'',('192.0.2.80',port))]\n"
              "n.socket.getaddrinfo=answer;sys.exit(n.resolver_worker())" % str(ROOT / "scripts"))
    actual = subprocess.Popen
    monkeypatch.setattr(normalizer.subprocess, "Popen",
                        lambda *args, **kwargs: actual([sys.executable, "-c", worker], **kwargs))
    stopped = threading.Event()
    pool = normalizer.ResolverPool({**config()["resolver"], **settings}, stopped)
    try:
        yield pool
    finally:
        stopped.set()
        pool.close()


def hold_lookups(pool, count, prefix="slow"):
    before = sum(map(len, pool.lookups.values()))
    release = threading.Event()

    def lookup(name):
        with suppress(normalizer.NormalizerError):
            pool.resolve(name, 9000, "tcp", release.is_set)

    threads = [threading.Thread(target=lookup, args=(f"{prefix}{index}.test.",), daemon=True) for index in range(count)]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + 5
    while sum(map(len, pool.lookups.values())) < before + count and time.monotonic() < deadline:
        time.sleep(0.01)
    return release, threads


def test_unanswered_lookups_leave_places_for_other_recipients(monkeypatch):
    with resolver_pool(monkeypatch, lookup_timeout_seconds=5) as pool:
        processes = set(pool.lookups)
        release, threads = hold_lookups(pool, 2 * normalizer.MAX_WORKER_LOOKUPS - 1)
        for _ in range(3):
            started = time.monotonic()
            assert pool.resolve("public.test.", 9000, "tcp") == ["192.0.2.80"]
            assert time.monotonic() - started < 1
        assert set(pool.lookups) == processes
        release.set()
        for thread in threads:
            thread.join(2)
            assert not thread.is_alive()


def test_full_resolver_replaces_only_the_process_with_the_oldest_lookup(monkeypatch):
    with resolver_pool(monkeypatch, lookup_timeout_seconds=5) as pool:
        release, threads = hold_lookups(pool, 2 * normalizer.MAX_WORKER_LOOKUPS)
        oldest = min(pool.lookups, key=lambda process: min(pool.lookups[process]))
        kept = next(process for process in pool.lookups if process is not oldest)
        assert pool.resolve("public.test.", 9000, "tcp") == ["192.0.2.80"]
        assert oldest.wait(2) != 0 and oldest not in pool.lookups
        assert len(pool.lookups) == 2 and len(pool.lookups[kept]) == normalizer.MAX_WORKER_LOOKUPS
        release.set()
        for thread in threads:
            thread.join(2)
            assert not thread.is_alive()


@pytest.mark.parametrize("failure", ["process", "thread"])
def test_failed_resolver_start_leaves_the_other_process_in_service(monkeypatch, failure):
    with resolver_pool(monkeypatch) as pool:
        lost, kept = pool.lookups
        lost.kill()
        deadline = time.monotonic() + 5
        while lost in pool.lookups and time.monotonic() < deadline:
            time.sleep(0.01)
        started, popen = [], normalizer.subprocess.Popen

        def start_process(*args, **kwargs):
            if failure == "process":
                raise BlockingIOError("synthetic process limit")
            started.append(popen(*args, **kwargs))
            return started[-1]

        def start_thread(_thread):
            raise RuntimeError("synthetic thread limit")

        with monkeypatch.context() as limited:
            limited.setattr(normalizer.subprocess, "Popen", start_process)
            limited.setattr(normalizer.threading.Thread, "start", start_thread)
            for _ in range(3):
                assert pool.resolve("public.test.", 9000, "udp") == ["192.0.2.80"]
                assert list(pool.lookups) == [kept]
        assert len(started) == (3 if failure == "thread" else 0)
        assert all(process.poll() is not None and process.stdout.closed for process in started)
        assert pool.resolve("public.test.", 9000, "udp") == ["192.0.2.80"] and len(pool.lookups) == 2


def test_resolver_bounds_one_lookup_and_survives_a_lost_process(monkeypatch):
    with resolver_pool(monkeypatch) as pool:
        assert pool.resolve("public.test.", 9000, "udp") == ["192.0.2.80"]
        started = time.monotonic()
        with pytest.raises(normalizer.NormalizerError, match="resolution-unavailable"):
            pool.resolve("slow.test.", 9000, "udp")
        assert time.monotonic() - started < 2
        for _ in range(3):
            with pytest.raises(normalizer.NormalizerError, match="resolution-unavailable"):
                pool.resolve("broken.test.", 9000, "udp")
            assert pool.resolve("public.test.", 9000, "udp") == ["192.0.2.80"]
        assert len(pool.lookups) == 2
        processes = tuple(pool.lookups)
    assert all(process.poll() is not None for process in processes)
    with pytest.raises(normalizer.NormalizerError, match="resolution-unavailable"):
        pool.resolve("public.test.", 9000, "udp")


def test_short_udp_sessions_release_active_slots_but_keep_both_ports_reserved():
    def small_limits(value):
        value["limits"].update(max_connections=1, max_associations=1)
        value["listeners"][0].update(udp_port_min=25000, udp_port_max=25031)
        value["backends"]["direct"].update(udp_source_port_min=26000, udp_source_port_max=26031)

    clock = Clock()
    with running(clock, small_limits) as (server, value, _, gateway):
        relays, sources = [], []
        for index in range(32):
            control, client, relay = udp_control(value)
            with control, client:
                marker = bytes([index])
                assert send_name(client, relay, "public.test", marker)[2] == marker
                relays.append(relay)
                sources.append(gateway.source)
            deadline = time.monotonic() + 2
            while server.workers and time.monotonic() < deadline:
                time.sleep(0.005)
            assert not server.workers
        assert len(set(relays)) == len(set(sources)) == 32
        listener = value["listeners"][0]
        with auth(listener["port"], listener) as connection:
            connection.sendall(wire.upstream_request(1, "192.0.2.80", 9000))
            normalizer._frame(connection, wire.upstream_reply)
            connection.sendall(b"tcp")
            normalizer._frame(connection, lambda data: normalizer._expected(data, b"tcp"))
        pool = server.front_pools["direct_xray"]
        upstream = server.back_pools["direct"]
        clock.advance(200)
        sent = threading.Event()
        stop = threading.Event()

        def send_late():
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as late:
                while not stop.wait(0.001):
                    late.sendto(b"late", relays[0])
                    sent.set()

        sender = threading.Thread(target=send_late, daemon=True)
        sender.start()
        try:
            assert sent.wait(2)
            clock.advance(100)
            deadline = time.monotonic() + 2
            while len(upstream.ports) < 31 and time.monotonic() < deadline:
                time.sleep(0.01)
            assert set(pool.ports) == {port for _, port in relays[1:]}
            assert set(upstream.ports) == {port for _, port in sources[1:]}
            server.stopped.set()
            deadline = time.monotonic() + 2
            while len(upstream.ports) < 32 and time.monotonic() < deadline:
                time.sleep(0.01)
            assert len(pool.ports) == len(upstream.ports) == 32
        finally:
            stop.set()
            sender.join(1)


def test_sustained_late_packets_keep_paired_tuples_quarantined():
    clock = Clock()
    def one(value):
        value["limits"]["max_associations"] = 1
        value["listeners"][0]["udp_port_max"] = value["listeners"][0]["udp_port_min"]
        value["backends"]["direct"]["udp_source_port_max"] = value["backends"]["direct"]["udp_source_port_min"]
    with running(clock, one) as (server, value, _, gateway):
        control, client, relay = udp_control(value)
        try:
            assert send_name(client, relay, "public.test", b"old")[2] == b"old"
            source = gateway.source
            control.close()
            time.sleep(0.25)
            clock.advance(200)
            gateway.udp.sendto(wire.encoded_datagram("192.0.2.80", 9000, b"late", 4096), source)
            time.sleep(0.1)
            clock.advance(100)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                with pytest.raises(OSError):
                    probe.bind(relay)
            replacement = auth(value["listeners"][0]["port"], value["listeners"][0])
            replacement.sendall(wire.upstream_request(3, "0.0.0.0", 0))
            assert replacement.recv(10) == wire.FAILURE
            replacement.close()
            with pytest.raises(socket.timeout):
                client.recv(4096)
            clock.advance(241)
            new_control, new_client, new_relay = udp_control(value)
            try:
                assert new_relay == relay
                assert send_name(new_client, new_relay, "public.test", b"new")[2] == b"new"
            finally:
                new_control.close()
                new_client.close()
        finally:
            control.close()
            client.close()


def test_disconnected_peer_refusal_releases_connection_and_worker():
    resolver = OwnedResolver()
    value = config()
    server = normalizer.Normalizer(value, resolver=resolver)
    connection, peer = socket.socketpair()
    peer.close()
    worker = threading.current_thread()
    server.workers.add(worker)
    slot = server._admit(connection)
    assert slot is not None
    try:
        server._handle(connection, ("127.0.0.1", 12345), value["listeners"][0], slot)
        assert connection.fileno() == -1
        assert worker not in server.workers
        assert resolver.calls == []
        assert not server.unauthenticated and not server.slots
        assert not server.association_slots and not server.evicting
    finally:
        connection.close()


def test_full_pools_admit_newcomers_by_evicting_the_least_recently_active_slot():
    value = config()
    value["limits"]["max_connections"] = 2
    value["limits"]["max_associations"] = 1
    ticks = iter(range(100))
    server = normalizer.Normalizer(value, resolver=OwnedResolver(), clock=lambda: next(ticks))
    controls = [socket.socketpair() for _ in range(3)]
    for _, peer in controls:
        peer.settimeout(2)
    first, second, third = (server._admit(pair[0]) for pair in controls)
    assert server._promote(first) and server._promote(second)
    assert server.unauthenticated == {third} and not second.evicted
    second.last = -1
    assert server._promote(third)
    assert second.evicted and not first.evicted and not server.unauthenticated
    assert controls[1][1].recv(1) == b""
    assert server.slots == {first, third} and server.evicting == 1
    server._release(second)
    assert server.evicting == 0
    assert server._admit_association(first)
    assert not server._admit_association(second)
    assert server._admit_association(third)
    assert first.evicted and server.association_slots == {third} and server.slots == {third}
    assert controls[0][1].recv(1) == b""
    server._release(first)
    assert server.evicting == 0
    for pair in controls:
        for control in pair:
            control.close()


def test_pending_eviction_budget_refuses_admission_instead_of_unbounded_workers():
    value = config()
    value["limits"]["max_connections"] = 1
    server = normalizer.Normalizer(value, resolver=OwnedResolver())
    with socket.socket() as control, socket.socket() as newcomer:
        held = server._admit(control)
        assert server._promote(held)
        server.evicting = normalizer.MAX_PENDING_EVICTIONS
        waiting = server._admit(newcomer)
        assert not server._promote(waiting)
        assert not held.evicted and server.slots == {held} and not server.unauthenticated


def test_unauthenticated_peers_hold_a_separate_bound_and_displace_nobody():
    value = config()
    value["limits"]["max_connections"] = 1
    server = normalizer.Normalizer(value, resolver=OwnedResolver())
    controls = [socket.socket() for _ in range(normalizer.MAX_UNAUTHENTICATED + 2)]
    try:
        held = server._admit(controls[0])
        assert server._promote(held)
        waiting = [server._admit(control) for control in controls[1:]]
        assert waiting[-1] is None and None not in waiting[:-1]
        assert len(server.unauthenticated) == normalizer.MAX_UNAUTHENTICATED
        assert not held.evicted and server.slots == {held} and not server.evicting
        server._release(waiting[0])
        assert server._admit(controls[-1]) is not None
    finally:
        for control in controls:
            control.close()


def test_failed_worker_start_returns_its_place_and_keeps_serving(monkeypatch):
    with running() as (server, value, _, _):
        started = threading.Thread.start
        refused = []

        def start(worker):
            if worker._target == server._handle and not refused:
                refused.append(worker)
                raise RuntimeError("can't start new thread")
            started(worker)

        monkeypatch.setattr(threading.Thread, "start", start)
        listener = value["listeners"][0]
        with socket.create_connection(("127.0.0.1", listener["port"]), timeout=2) as dropped:
            dropped.settimeout(2)
            assert dropped.recv(1) == b""
        assert refused and not server.unauthenticated and not server.slots and not server.evicting
        auth(listener["port"], listener).close()


@pytest.mark.parametrize("address,port", [("127.0.0.2", None), ("::1", None), ("127.0.0.55", 0)])
def test_udp_relay_refuses_foreign_address_or_zero_port(address, port):
    with running() as (server, value, _, gateway):
        gateway.relay_address = address
        if port is not None:
            gateway.relay_port = port
        control = auth(value["listeners"][0]["port"], value["listeners"][0])
        try:
            control.sendall(wire.upstream_request(3, "0.0.0.0", 0))
            with pytest.raises(wire.WireError, match="control-closed"):
                normalizer._frame(control, wire.upstream_reply)
        finally:
            control.close()
        assert gateway.records == [(3, "0.0.0.0", 0)]
        deadline = time.monotonic() + 2
        while server.workers and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(server.front_pools["direct_xray"].ports) == 8


def deny_spec(tmp_path, names=b"bad.test\n", ranges=b"203.0.113.0/24\n2001:db8:bad::/48\n", allow=()):
    (tmp_path / "names").write_bytes(names)
    (tmp_path / "ranges").write_bytes(ranges)
    return {"names_path": str(tmp_path / "names"), "names_sha256": hashlib.sha256(names).hexdigest(),
            "ranges_path": str(tmp_path / "ranges"), "ranges_sha256": hashlib.sha256(ranges).hexdigest(),
            "allow_domains": list(allow)}


def deny_policy(tmp_path, **kwargs):
    return DestinationPolicy(deny=load_deny_list(deny_spec(tmp_path, **kwargs)))


@pytest.mark.parametrize("requested", ["bad.test", "BAD.test.", "a.b.bad.test"])
def test_listed_name_denies_itself_and_subdomains(tmp_path, requested):
    with pytest.raises(PolicyError, match="^destination-denied$"):
        deny_policy(tmp_path).admit_name(canonical_name(requested))


@pytest.mark.parametrize("requested", ["notbad.test", "bad.test.example", "test"])
def test_name_match_stops_at_label_boundaries(tmp_path, requested):
    assert deny_policy(tmp_path).admit_name(canonical_name(requested)) is False


def test_ranges_filter_literals_and_mixed_answers(tmp_path):
    policy = deny_policy(tmp_path)
    assert policy.admitted_candidates(["203.0.113.9", "192.0.2.80"], 443, "tcp") == ("192.0.2.80",)
    for address in ("203.0.113.9", "::ffff:203.0.113.9", "2001:db8:bad::1"):
        with pytest.raises(PolicyError, match="^destination-denied$"):
            policy.admitted_candidates([address], 443, "tcp")


def test_adjacent_and_nested_ranges_merge_without_gaps(tmp_path):
    policy = deny_policy(tmp_path, ranges=b"203.0.113.128/25\n203.0.113.0/25\n203.0.113.7\n198.51.100.1\n")
    assert policy.deny.ranges[4] == (
        (int(ipaddress.ip_address("198.51.100.1")), int(ipaddress.ip_address("203.0.113.0"))),
        (int(ipaddress.ip_address("198.51.100.1")), int(ipaddress.ip_address("203.0.113.255"))))
    assert policy.admitted_candidates(["198.51.100.2"], 443, "tcp") == ("198.51.100.2",)


def test_allow_list_exempts_name_and_ranges_but_never_isolation(tmp_path):
    policy = deny_policy(tmp_path, allow=["ok.bad.test"])
    assert policy.admit_name(canonical_name("x.ok.bad.test")) is True
    assert policy.admitted_candidates(["203.0.113.9"], 443, "tcp", range_exempt=True) == ("203.0.113.9",)
    with pytest.raises(PolicyError, match="^destination-denied$"):
        policy.admitted_candidates(["127.0.0.1"], 443, "tcp", range_exempt=True)


@pytest.mark.parametrize(("names", "ranges", "category"), [
    (b"bad name.test\n", b"", "invalid-deny-data"),
    (b"-bad.test\n", b"", "invalid-deny-data"),
    (b"\xd0\xb1\xd0\xb0\xd0\xb4.test\n", b"", "invalid-deny-data"),
    (b"bad.test\n", b"203.0.113.0/33\n", "invalid-deny-data"),
    (b"bad.test\n", b"::ffff:203.0.113.0/120\n", "invalid-deny-data"),
    (b"#\n" * 5000, b"", "oversized-deny-data"),
    (b"a.test\nb.test\nc.test\n", b"", "oversized-deny-data"),
    (b"", b"203.0.113.1\n203.0.113.2\n203.0.113.3\n", "oversized-deny-data"),
], ids=["space", "hyphen", "non-ascii", "prefix", "mapped-range", "many-comments", "many-names", "many-ranges"])
def test_malformed_or_oversized_data_is_refused_categorically(tmp_path, monkeypatch, names, ranges, category):
    monkeypatch.setattr("transport_destination_policy.MAX_DENY_NAMES", 2)
    monkeypatch.setattr("transport_destination_policy.MAX_DENY_RANGES", 2)
    with pytest.raises(PolicyError) as refused:
        load_deny_list(deny_spec(tmp_path, names=names, ranges=ranges))
    assert str(refused.value) == category


def test_digest_mismatch_and_comments_in_deny_data(tmp_path):
    spec = deny_spec(tmp_path, names=b"# header\n\nBAD.test\r\n")
    assert load_deny_list(spec).names == frozenset({b"bad.test"})
    Path(spec["ranges_path"]).write_bytes(b"203.0.113.1\n")
    with pytest.raises(PolicyError, match="^deny-digest-mismatch$"):
        load_deny_list(spec)


def test_runtime_refuses_changed_data_with_category_only(tmp_path):
    spec = deny_spec(tmp_path)
    Path(spec["names_path"]).write_bytes(b"other.test\n")
    with pytest.raises(normalizer.NormalizerError, match="^destination-filter-refused$"):
        normalizer.Normalizer({**config(), "destination_filter": spec}, resolver=OwnedResolver())


@pytest.mark.parametrize("change", [
    {"names_sha256": "A" * 64}, {"ranges_sha256": "not-a-digest"}, {"names_path": "relative"},
    {"allow_domains": ["bad name"]}, {"allow_domains": ["test"]}, {"allow_domains": "bad.test"}, {"extra": True},
], ids=["uppercase-digest", "placeholder-digest", "relative-path", "invalid-allow", "bare-suffix-allow", "allow-type", "unknown-key"])
def test_filter_configuration_is_strict(tmp_path, change):
    with pytest.raises(normalizer.NormalizerError, match="^(invalid-destination-filter|invalid-config-shape)$"):
        normalizer.validate_config({**config(), "destination_filter": {**deny_spec(tmp_path), **change}})


def test_tcp_denial_sends_nothing_and_matches_other_denied_destinations(tmp_path, capfd):
    spec = deny_spec(tmp_path)
    with running(mutate=lambda value: value.update(destination_filter=spec)) as (_, value, resolver, gateway):
        listener = value["listeners"][0]
        replies = []
        for name in (b"private.test", b"sub.bad.test"):
            connection = auth(listener["port"], listener)
            connection.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack("!H", 9000))
            replies.append(connection.recv(64))
            connection.close()
        assert replies[0] == replies[1] and replies[0][1] != 0
        assert resolver.calls == [("private.test.", 9000, "tcp")]
        assert gateway.records == []
    output = capfd.readouterr()
    assert "bad.test" not in output.out + output.err


def test_udp_denial_sends_nothing_and_keeps_the_association(tmp_path):
    spec = deny_spec(tmp_path)
    with running(mutate=lambda value: value.update(destination_filter=spec)) as (_, value, resolver, gateway):
        control, client, relay = udp_control(value)
        client.sendto(bytes(3) + bytes([3, 8]) + b"bad.test" + struct.pack("!H", 9000) + b"denied", relay)
        with pytest.raises(socket.timeout):
            client.recv(4096)
        assert resolver.calls == []
        assert [record for record in gateway.records if record[0] == "udp"] == []
        assert send_name(client, relay, "public.test", b"allowed")[-1] == b"allowed"
        client.close()
        control.close()


def run_deny_check(spec, required):
    return subprocess.run([sys.executable, "-Es", str(ROOT / "scripts/transport_destination_policy.py"), "--check-deny-data"],
                          input=json.dumps({**spec, "required_destinations": required}).encode(),
                          capture_output=True, check=False)


def test_candidate_check_reports_counts_for_valid_data(tmp_path):
    result = run_deny_check(deny_spec(tmp_path), ["canary.test", "192.0.2.80"])
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"names": 1, "ranges": 2}


@pytest.mark.parametrize("required", ["sub.bad.test", "203.0.113.5"])
def test_candidate_check_refuses_data_that_denies_control_destinations(tmp_path, required):
    result = run_deny_check(deny_spec(tmp_path), ["canary.test", required])
    assert result.returncode == 1
    assert result.stderr.decode().strip() == "destination-denied"


def test_candidate_check_accepts_control_destination_on_allow_list(tmp_path):
    assert run_deny_check(deny_spec(tmp_path, allow=["bad.test"]), ["sub.bad.test"]).returncode == 0


@pytest.mark.parametrize(("answers", "refused"), [
    (["203.0.113.9"], True), (["203.0.113.9", "192.0.2.80"], False), (["192.0.2.80"], False),
], ids=["all-denied", "mixed", "public"])
def test_candidate_check_resolves_required_names_against_ranges(tmp_path, monkeypatch, answers, refused):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_: [(0, 0, 0, "", (value, 0)) for value in answers])
    request = {**deny_spec(tmp_path), "required_destinations": ["canary.test"]}
    if refused:
        with pytest.raises(PolicyError, match="^destination-denied$"):
            check_deny_data(request)
    else:
        assert check_deny_data(request) == {"names": 1, "ranges": 2}


def test_relay_socket_keeps_a_burst_that_arrives_before_the_relay_reads():
    pool = normalizer.PortPool(41000, 41999)
    relay, port = pool.acquire()
    payload = b"x" * 1350
    received = 0
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            for _ in range(64):
                sender.sendto(payload, ("127.0.0.1", port))
        deadline = time.monotonic() + 5
        while received < 64 and time.monotonic() < deadline:
            try:
                received += relay.recv(2048) == payload
            except BlockingIOError:
                time.sleep(0.01)
    finally:
        pool.release(relay, port)
    assert received == 64
