#!/usr/bin/env python3
"""Private SOCKS metadata normalization through fixed native gateways only."""
from __future__ import annotations

import argparse
from collections import OrderedDict, deque
from contextlib import suppress
import errno
import json
import os
from pathlib import Path
import re
import selectors
import signal
import socket
import stat
import subprocess
import sys
import threading
import time

from transport_destination_policy import (DestinationPolicy, MAX_ALLOW_NAMES, PolicyError, canonical_name, load_deny_list,
                                          normalize_address, LOCAL_DNS_FORWARDER)
from transport_private_authority import PrivateAuthorityError, read_private_file
from transport_socks import (FAILURE, MAX_HANDSHAKE, NeedMore, WireError, authentication,
                             datagram, encoded_datagram, greeting, reply, request,
                             upstream_auth, upstream_reply, upstream_request)

MAX_CONFIG = 131072
SHA256 = re.compile(r"[0-9a-f]{64}")
MAX_STREAM_BUFFER = 65536
MAX_RESOLVER_RESPONSE = 8192
MAX_WORKER_LOOKUPS = 64
MAX_CONNECT_CANDIDATES = 8
MAX_CONNECT_CONTROLS = 2
CONNECT_STAGGER_SECONDS = 0.25
MAX_PENDING_EVICTIONS = 32
MAX_UNAUTHENTICATED = 32
UDP_RECEIVE_BUFFER_BYTES = 262144
LISTENERS = {"direct_xray": "direct", "direct_hysteria": "direct", "warp_xray": "warp"}


def _wait(readers, writers=(), timeout=0.2):
    """poll/epoll/kqueue rather than select's descriptor-number ceiling."""
    masks = {}
    for value in readers:
        masks[value] = masks.get(value, 0) | selectors.EVENT_READ
    for value in writers:
        masks[value] = masks.get(value, 0) | selectors.EVENT_WRITE
    with selectors.DefaultSelector() as selector:
        for value, events in masks.items():
            selector.register(value, events)
        events = selector.select(timeout)
    return ([key.fileobj for key, mask in events if mask & selectors.EVENT_READ],
            [key.fileobj for key, mask in events if mask & selectors.EVENT_WRITE])


class NormalizerError(ValueError):
    """Public messages never contain input values or exception details."""


def _keys(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise NormalizerError("invalid-config-shape")


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise NormalizerError("invalid-config-number")


def _identity(value):
    _integer(value, 1, 2**32 - 2)


def _credential(value, password=False):
    if (not isinstance(value, str) or not (32 if password else 1) <= len(value) <= (128 if password else 63)
            or not value.isascii() or any(not 32 <= ord(character) <= 126 for character in value)):
        raise NormalizerError("invalid-config-credential")


def _validate_destination_filter(value):
    _keys(value, {"names_path", "names_sha256", "ranges_path", "ranges_sha256", "allow_domains"})
    for name in ("names_path", "ranges_path"):
        if not isinstance(value[name], str) or not value[name].startswith("/"):
            raise NormalizerError("invalid-destination-filter")
    for name in ("names_sha256", "ranges_sha256"):
        if not isinstance(value[name], str) or not SHA256.fullmatch(value[name]):
            raise NormalizerError("invalid-destination-filter")
    allow = value["allow_domains"]
    if not isinstance(allow, list) or len(allow) > MAX_ALLOW_NAMES:
        raise NormalizerError("invalid-destination-filter")
    try:
        for name in allow:
            if "." not in canonical_name(name).rstrip("."):
                raise NormalizerError("invalid-destination-filter")
    except PolicyError:
        raise NormalizerError("invalid-destination-filter") from None


def validate_config(raw, *, input_only=False):
    """Validate complete typed authority; input mode omits uncreated identities."""
    top = {"schema_version", "backends", "listeners", "resolver", "policy", "limits"}
    if isinstance(raw, dict) and "destination_filter" in raw:
        top |= {"destination_filter"}
        _validate_destination_filter(raw["destination_filter"])
    _keys(raw, top if input_only else top | {"runtime_uid"})
    if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
        raise NormalizerError("invalid-config-version")
    if not input_only:
        _identity(raw["runtime_uid"])
    if not isinstance(raw["backends"], dict) or not raw["backends"] or set(raw["backends"]) - {"direct", "warp"}:
        raise NormalizerError("invalid-backends")
    pools, endpoints, passwords = [], set(), []
    for name, backend in raw["backends"].items():
        _keys(backend, {"address", "port", "username", "password", "udp_source_port_min", "udp_source_port_max"})
        try:
            address = normalize_address(backend["address"])
        except PolicyError:
            raise NormalizerError("invalid-backend-address") from None
        if (str(address) != backend["address"] or address.version != 4
                or (name == "direct" and str(address) != "127.0.0.55")
                or (name == "warp" and (address.is_loopback or not address.is_private or address.is_unspecified))):
            raise NormalizerError("invalid-backend-address")
        _integer(backend["port"], 1, 65535)
        _credential(backend["username"])
        _credential(backend["password"], True)
        passwords.append(backend["password"])
        endpoints.add((backend["address"], backend["port"]))
        pools.append((backend["udp_source_port_min"], backend["udp_source_port_max"]))
    listeners = raw["listeners"]
    if not isinstance(listeners, list) or not 1 <= len(listeners) <= 3:
        raise NormalizerError("invalid-listeners")
    names, used_backends = set(), set()
    for listener in listeners:
        fields = {"name", "address", "port", "username", "password", "backend", "udp_port_min", "udp_port_max"}
        _keys(listener, fields if input_only else fields | {"frontend_uid"})
        name = listener["name"]
        if not isinstance(name, str) or name not in LISTENERS or name in names or listener["backend"] != LISTENERS[name]:
            raise NormalizerError("invalid-listener-contract")
        names.add(name)
        used_backends.add(listener["backend"])
        if listener["address"] != "127.0.0.1":
            raise NormalizerError("invalid-listener-address")
        _integer(listener["port"], 1, 65535)
        endpoint = (listener["address"], listener["port"])
        if endpoint in endpoints:
            raise NormalizerError("duplicate-endpoint")
        endpoints.add(endpoint)
        if not input_only:
            _identity(listener["frontend_uid"])
            if listener["frontend_uid"] == raw["runtime_uid"]:
                raise NormalizerError("identity-not-separated")
        _credential(listener["username"])
        _credential(listener["password"], True)
        passwords.append(listener["password"])
        pools.append((listener["udp_port_min"], listener["udp_port_max"]))
    if used_backends != set(raw["backends"]):
        raise NormalizerError("unconsumed-backend")
    if len(set(passwords)) != len(passwords):
        raise NormalizerError("reused-config-credential")
    for low, high in pools:
        _integer(low, 1, 65535)
        _integer(high, low, 65535)
        if high - low > 8191 or any(low <= port <= high for _, port in endpoints):
            raise NormalizerError("invalid-port-pool")
    for index, (low, high) in enumerate(pools):
        if any(low <= other_high and other_low <= high for other_low, other_high in pools[:index]):
            raise NormalizerError("overlapping-port-pools")
    resolver = raw["resolver"]
    _keys(resolver, {"nameservers", "timeout_seconds", "attempts", "lookup_timeout_seconds", "workers"})
    if not isinstance(resolver["nameservers"], list) or not 1 <= len(resolver["nameservers"]) <= 3:
        raise NormalizerError("invalid-resolvers")
    policy = DestinationPolicy()
    for value in resolver["nameservers"]:
        try:
            if str(normalize_address(value)) != value or not (value == LOCAL_DNS_FORWARDER or policy.allows(value, 53, "udp")):
                raise NormalizerError("invalid-resolvers")
        except PolicyError:
            raise NormalizerError("invalid-resolvers") from None
    if len(set(resolver["nameservers"])) != len(resolver["nameservers"]):
        raise NormalizerError("invalid-resolvers")
    for name, low, high in (("timeout_seconds", 1, 5), ("attempts", 1, 2),
                            ("lookup_timeout_seconds", 1, 15), ("workers", 1, 8)):
        _integer(resolver[name], low, high)
    policy_raw = raw["policy"]
    _keys(policy_raw, {"owned_addresses", "management_tcp_ports", "management_udp_ports"})
    if not isinstance(policy_raw["owned_addresses"], list) or len(policy_raw["owned_addresses"]) > 256:
        raise NormalizerError("invalid-owned-addresses")
    try:
        if any(str(normalize_address(value)) != value for value in policy_raw["owned_addresses"]):
            raise NormalizerError("invalid-owned-addresses")
    except PolicyError:
        raise NormalizerError("invalid-owned-addresses") from None
    for name in ("management_tcp_ports", "management_udp_ports"):
        ports = policy_raw[name]
        if not isinstance(ports, list) or len(ports) > 256:
            raise NormalizerError("invalid-management-ports")
        for port in ports:
            _integer(port, 1, 65535)
        if len(set(ports)) != len(ports):
            raise NormalizerError("invalid-management-ports")
    limits = raw["limits"]
    ranges = {"max_connections": (1, 512), "max_associations": (1, 1024),
              "max_pending_packets": (1, 4096), "max_datagram_bytes": (22, 65507),
              "max_bindings_per_association": (1, 128), "handshake_seconds": (1, 60),
              "connect_seconds": (1, 60), "idle_seconds": (1, 86400),
              "udp_quarantine_seconds": (240, 86400)}
    _keys(limits, ranges)
    for name, bounds in ranges.items():
        _integer(limits[name], *bounds)
    return raw


def _duplicate_safe(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise NormalizerError("duplicate-config-field")
        result[key] = value
    return result


def load_config(path, *, input_only=False):
    if path == "-":
        data = sys.stdin.buffer.read(MAX_CONFIG + 1)
    else:
        try:
            data = read_private_file(path, max_bytes=MAX_CONFIG)
        except PrivateAuthorityError:
            raise NormalizerError("unsafe-config-file") from None
    if len(data) > MAX_CONFIG:
        raise NormalizerError("oversized-config")
    try:
        return validate_config(json.loads(data, object_pairs_hook=_duplicate_safe), input_only=input_only)
    except (UnicodeError, json.JSONDecodeError, RecursionError, TypeError):
        raise NormalizerError("invalid-config") from None


def validate_runtime_environment(config):
    if sys.platform != "linux" or os.geteuid() != config["runtime_uid"] or os.geteuid() == 0:
        raise NormalizerError("invalid-runtime-identity")
    for path in ("/etc/resolv.conf", "/etc/nsswitch.conf", "/etc/hosts"):
        metadata = os.stat(path)
        if (metadata.st_uid != 0 or metadata.st_mode & 0o022 or not stat.S_ISREG(metadata.st_mode)
                or metadata.st_size > 16384):
            raise NormalizerError("unsafe-resolver-authority")
    lines = [line.split("#", 1)[0].strip() for line in Path("/etc/resolv.conf").read_text().splitlines()]
    lines = [line for line in lines if line]
    resolver = config["resolver"]
    expected = ["nameserver " + value for value in resolver["nameservers"]]
    expected.append(f"options timeout:{resolver['timeout_seconds']} attempts:{resolver['attempts']}")
    if lines != expected:
        raise NormalizerError("unsealed-resolver-authority")
    hosts = [line.split("#", 1)[0].strip() for line in Path("/etc/hosts").read_text().splitlines()]
    nss = [line.split("#", 1)[0].strip() for line in Path("/etc/nsswitch.conf").read_text().splitlines()]
    if any(hosts) or [line.split() for line in nss if line.partition(":")[0].strip() == "hosts"] != [["hosts:", "dns"]]:
        raise NormalizerError("unsealed-resolver-authority")
    if any(name in os.environ for name in ("LOCALDOMAIN", "RES_OPTIONS", "HOSTALIASES", "PYTHONPATH", "PYTHONHOME")):
        raise NormalizerError("unsealed-resolver-environment")
    try:
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    except OSError as error:
        if error.errno not in (errno.EPERM, errno.EACCES, errno.EAFNOSUPPORT):
            raise NormalizerError("unsealed-resolver-ipc") from None
    else:
        probe.close()
        raise NormalizerError("unsealed-resolver-ipc")


def _answer_lookup(line, output):
    job = {}
    try:
        job = json.loads(line)
        _keys(job, {"id", "host", "port", "network"})
        _integer(job["id"], 1, 2**63 - 1)
        _integer(job["port"], 1, 65535)
        host = canonical_name(job["host"])
        if host != job["host"] or job["network"] not in ("tcp", "udp"):
            raise NormalizerError("invalid-resolver-request")
        rows = socket.getaddrinfo(host, job["port"], socket.AF_UNSPEC,
                                  socket.SOCK_STREAM if job["network"] == "tcp" else socket.SOCK_DGRAM, 0, 0)
        addresses = sorted({str(normalize_address(row[4][0])) for row in rows})
        if len(addresses) > 64:
            raise NormalizerError("oversized-resolver-answer")
        result = {"id": job["id"], "addresses": addresses}
    except (ValueError, KeyError, OSError, TypeError):
        identifier = job.get("id", 0) if isinstance(job, dict) else 0
        result = {"id": identifier if type(identifier) is int and 1 <= identifier < 2**63 else 0,
                  "addresses": []}
    with output:
        sys.stdout.write(json.dumps(result, separators=(",", ":")) + "\n")
        sys.stdout.flush()


def resolver_worker():
    output = threading.Lock()
    while True:
        line = sys.stdin.buffer.readline(1025)
        if not line:
            return 0
        if len(line) > 1024 or not line.endswith(b"\n"):
            return 1
        threading.Thread(target=_answer_lookup, args=(line, output), daemon=True).start()


class _Lookup:
    __slots__ = ("done", "addresses")

    def __init__(self):
        self.done = threading.Event()
        self.addresses = None


class ResolverPool:
    """Fixed subprocesses with bounded parallel lookups; a full pool replaces the one with the oldest lookup."""
    def __init__(self, config, stopped):
        self.config, self.stopped = config, stopped
        self.lock = threading.Lock()
        self.lookups = {}
        self.counter = 0
        try:
            self._fill()
        except (OSError, RuntimeError):
            self.close()
            raise NormalizerError("resolver-unavailable") from None

    def _fill(self):
        while len(self.lookups) < self.config["workers"]:
            process = subprocess.Popen([sys.executable, "-Es", str(Path(__file__).resolve()), "--resolver-worker"],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       close_fds=True)
            self.lookups[process] = {}
            try:
                threading.Thread(target=self._read, args=(process,), daemon=True).start()
            except RuntimeError:
                self._retire(process)
                process.wait()
                process.stdout.close()
                raise

    def _read(self, process):
        with suppress(OSError, ValueError, TypeError, KeyError):
            for line in iter(lambda: process.stdout.readline(MAX_RESOLVER_RESPONSE), b""):
                value = json.loads(line)
                _keys(value, {"id", "addresses"})
                if not isinstance(value["addresses"], list) or len(value["addresses"]) > 64:
                    raise NormalizerError("resolution-unavailable")
                addresses = [str(normalize_address(address)) for address in value["addresses"]]
                with self.lock:
                    lookup = self.lookups[process].pop(value["id"])
                lookup.addresses = addresses
                lookup.done.set()
        with self.lock:
            self._retire(process)
        process.wait()
        process.stdout.close()

    def _retire(self, process):
        for lookup in self.lookups.pop(process, {}).values():
            lookup.done.set()
        process.kill()
        with suppress(OSError):
            process.stdin.close()

    def _submit(self, host, port, network):
        lookup = _Lookup()
        with self.lock:
            if self.stopped.is_set():
                raise NormalizerError("resolution-unavailable")
            if all(len(held) >= MAX_WORKER_LOOKUPS for held in self.lookups.values()) and self.lookups:
                self._retire(min(self.lookups, key=lambda process: min(self.lookups[process])))
            try:
                self._fill()
            except (OSError, RuntimeError):
                if all(len(held) >= MAX_WORKER_LOOKUPS for held in self.lookups.values()):
                    raise
            process = min(self.lookups, key=lambda process: len(self.lookups[process]))
            self.counter += 1
            self.lookups[process][self.counter] = lookup
            process.stdin.write(json.dumps({"id": self.counter, "host": host, "port": port,
                                            "network": network}).encode() + b"\n")
            process.stdin.flush()
        return lookup

    def resolve(self, host, port, network, cancelled=lambda: False):
        deadline = time.monotonic() + self.config["lookup_timeout_seconds"]
        try:
            lookup = self._submit(host, port, network)
        except (OSError, RuntimeError):
            raise NormalizerError("resolution-unavailable") from None
        while not lookup.done.wait(0.1):
            if self.stopped.is_set() or cancelled() or time.monotonic() >= deadline:
                break
        if lookup.addresses is None:
            raise NormalizerError("resolution-unavailable")
        return lookup.addresses

    def close(self):
        with self.lock:
            processes = tuple(self.lookups)
            for process in processes:
                self._retire(process)
        for process in processes:
            process.wait(timeout=1)


def _frame(connection, parser, deadline=None):
    data = bytearray()
    deadline = deadline or time.monotonic() + (connection.gettimeout() or 5)
    while len(data) <= MAX_HANDSHAKE:
        try:
            value = parser(data)
            return value
        except NeedMore:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WireError("handshake-expired")
            connection.settimeout(remaining)
            chunk = connection.recv(1)
            if not chunk:
                raise WireError("control-closed")
            data.extend(chunk)
    raise WireError("oversized-handshake")


def _closed(connection):
    if _wait([connection], timeout=0)[0]:
        return not connection.recv(1, socket.MSG_PEEK)
    return False


def _expected(data, expected):
    if len(data) < len(expected):
        raise NeedMore
    if bytes(data) != expected:
        raise WireError("upstream-authentication-refused")
    return len(data)


class PortPool:
    def __init__(self, low, high, address="127.0.0.1"):
        self.ports = deque(range(low, high + 1))
        self.address = address
        self.lock = threading.Lock()

    def acquire(self):
        with self.lock:
            for _ in range(len(self.ports)):
                port = self.ports.popleft()
                connection = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    connection.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, UDP_RECEIVE_BUFFER_BYTES)
                    connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16384)
                    connection.bind((self.address, port))
                    connection.setblocking(False)
                    return connection, port
                except OSError:
                    connection.close()
                    self.ports.append(port)
            raise NormalizerError("association-capacity")

    def release(self, connection, port):
        connection.close()
        with self.lock:
            self.ports.append(port)


class _GatewayConnect:
    """One nonblocking authenticated CONNECT; application bytes stay unread."""
    def __init__(self, backend, literal, port, deadline, admitted):
        self.literal, self.port, self.deadline = literal, port, deadline
        self.backend, self.admitted = backend, admitted
        self.pending, self.received, self.stage = b"\x05\x01\x02", bytearray(), 0
        self.connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.connection.setblocking(False)
            result = self.connection.connect_ex((backend["address"], backend["port"]))
            if result not in (0, errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EALREADY, errno.EINTR):
                raise NormalizerError("upstream-unavailable")
            self.connecting = result != 0
        except (OSError, ValueError):
            self.connection.close()
            raise

    @property
    def writing(self):
        return self.connecting or bool(self.pending)

    def advance(self, readable, writable):
        if self.connecting and writable:
            if self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
                raise NormalizerError("upstream-unavailable")
            self.connecting = False
        if self.pending and writable and not self.connecting:
            try:
                sent = self.connection.send(self.pending)
            except BlockingIOError:
                return False
            if not sent:
                raise NormalizerError("upstream-unavailable")
            self.pending = self.pending[sent:]
        if not readable or self.writing:
            return False
        try:
            chunk = self.connection.recv(1)
        except BlockingIOError:
            return False
        if not chunk or len(self.received) >= MAX_HANDSHAKE:
            raise NormalizerError("upstream-unavailable")
        self.received.extend(chunk)
        try:
            if self.stage == 2:
                upstream_reply(self.received)
                return True
            _expected(self.received, b"\x05\x02" if self.stage == 0 else b"\x01\x00")
        except NeedMore:
            return False
        self.received.clear()
        if self.stage == 0:
            self.pending = upstream_auth(self.backend["username"], self.backend["password"])
        else:
            if not self.admitted(self.literal, self.port, "tcp"):
                raise PolicyError("destination-denied")
            self.pending = upstream_request(1, self.literal, self.port)
        self.stage += 1
        return False


class _Slot:
    __slots__ = ("connection", "last", "evicted")

    def __init__(self, connection, last):
        self.connection = connection
        self.last = last
        self.evicted = False


class Normalizer:
    def __init__(self, config, *, resolver=None, clock=time.monotonic):
        self.config = validate_config(config)
        self.limits = config["limits"]
        self.clock = clock
        self.stopped = threading.Event()
        self.resolver = resolver or ResolverPool(config["resolver"], self.stopped)
        try:
            deny = load_deny_list(config["destination_filter"]) if "destination_filter" in config else None
        except PolicyError:
            raise NormalizerError("destination-filter-refused") from None
        self.policy = DestinationPolicy(**config["policy"], deny=deny)
        self.unauthenticated = set()
        self.slots = set()
        self.association_slots = set()
        self.evicting = 0
        self.pending = threading.BoundedSemaphore(self.limits["max_pending_packets"])
        self.front_pools = {item["name"]: PortPool(item["udp_port_min"], item["udp_port_max"])
                            for item in config["listeners"]}
        self.back_pools = {name: PortPool(item["udp_source_port_min"], item["udp_source_port_max"], "0.0.0.0")
                           for name, item in config["backends"].items()}
        self.listeners = []
        self.workers = set()
        self.retired = []
        self.lock = threading.Lock()

    def _evict(self, members):
        if self.evicting >= MAX_PENDING_EVICTIONS:
            return False
        victim = min(members, key=lambda slot: slot.last)
        victim.evicted = True
        with suppress(OSError):
            victim.connection.shutdown(socket.SHUT_RDWR)
        self.slots.discard(victim)
        self.association_slots.discard(victim)
        self.evicting += 1
        return True

    def _admit(self, connection):
        with self.lock:
            if len(self.unauthenticated) >= MAX_UNAUTHENTICATED:
                return None
            slot = _Slot(connection, self.clock())
            self.unauthenticated.add(slot)
            return slot

    def _promote(self, slot):
        with self.lock:
            self.unauthenticated.discard(slot)
            if len(self.slots) >= self.limits["max_connections"] and not self._evict(self.slots):
                return False
            slot.last = self.clock()
            self.slots.add(slot)
            return True

    def _admit_association(self, slot):
        with self.lock:
            if slot.evicted:
                return False
            if len(self.association_slots) >= self.limits["max_associations"] and not self._evict(self.association_slots):
                return False
            self.association_slots.add(slot)
            return True

    def _release(self, slot):
        with self.lock:
            if slot.evicted:
                self.evicting -= 1
            self.unauthenticated.discard(slot)
            self.slots.discard(slot)
            self.association_slots.discard(slot)

    def start(self):
        try:
            for item in self.config["listeners"]:
                connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                connection.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                connection.bind((item["address"], item["port"]))
                connection.listen(min(self.limits["max_connections"], 128))
                connection.setblocking(False)
                self.listeners.append((connection, item))
        except OSError:
            self.stop()
            raise NormalizerError("listener-unavailable") from None

    @staticmethod
    def _release_ports(pair):
        for pool, connection, port in pair:
            pool.release(connection, port)

    def _drain_retired(self, selector, quiet):
        with self.lock:
            retired, self.retired = self.retired, []
        quiet.update(dict.fromkeys(retired, self.clock()))
        for pair in retired:
            for _, connection, _ in pair:
                selector.register(connection, selectors.EVENT_READ, pair)
        cutoff = self.clock() - self.limits["udp_quarantine_seconds"]
        for key, _ in selector.select(0):
            if self.stopped.is_set():
                return
            for _ in range(16):
                try:
                    key.fileobj.recvfrom(1)
                except OSError:
                    break
            quiet[key.data] = self.clock()
            quiet.move_to_end(key.data)
        while quiet and not self.stopped.is_set():
            pair = next(iter(quiet))
            if quiet[pair] > cutoff:
                break
            for _, connection, _ in pair:
                selector.unregister(connection)
            self._release_ports(pair)
            del quiet[pair]

    def serve(self):
        selector = selectors.DefaultSelector()
        quiet = OrderedDict()
        try:
            while not self.stopped.is_set():
                try:
                    ready = _wait([item[0] for item in self.listeners])[0]
                except (OSError, ValueError):
                    if self.stopped.is_set():
                        break
                    raise NormalizerError("listener-unavailable") from None
                self._drain_retired(selector, quiet)
                for listening, item in self.listeners:
                    if listening not in ready:
                        continue
                    try:
                        connection, source = listening.accept()
                    except BlockingIOError:
                        continue
                    slot = self._admit(connection)
                    if slot is None:
                        connection.close()
                        continue
                    worker = threading.Thread(target=self._handle, args=(connection, source, item, slot), daemon=True)
                    try:
                        with self.lock:
                            worker.start()
                            self.workers.add(worker)
                    except RuntimeError:
                        self._release(slot)
                        connection.close()
        finally:
            self.stopped.set()
            selector.close()
            for pair in quiet:
                self._release_ports(pair)
            self.stop()

    def stop(self):
        self.stopped.set()
        for connection, _ in self.listeners:
            connection.close()
        self.listeners.clear()
        self.resolver.close()
        with self.lock:
            workers = tuple(self.workers)
            retired, self.retired = self.retired, []
        for pair in retired:
            self._release_ports(pair)
        deadline = time.monotonic() + 2
        for worker in workers:
            if worker is not threading.current_thread():
                worker.join(timeout=max(0, deadline - time.monotonic()))

    def _destinations(self, host, port, network, control, slot):
        range_exempt = False
        try:
            values = (str(normalize_address(host)),)
        except PolicyError:
            name = canonical_name(host)
            range_exempt = self.policy.admit_name(name)
            values = self.resolver.resolve(name, port, network,
                                           lambda: self.stopped.is_set() or slot.evicted or _closed(control)
                                           or (network == "udp" and bool(_wait([control], timeout=0)[0])))
        return self.policy.admitted_candidates(values, port, network, range_exempt)

    def _connect_candidates(self, item, candidates, port, control, slot):
        backend = self.config["backends"][item["backend"]]
        started = time.monotonic()
        deadline = started + self.limits["connect_seconds"]
        waves = (len(candidates) + MAX_CONNECT_CONTROLS - 1) // MAX_CONNECT_CONTROLS
        attempt_seconds = self.limits["connect_seconds"] / max(1, waves)
        active, index, next_start = {}, 0, started
        try:
            while not self.stopped.is_set() and not slot.evicted and not _closed(control):
                now = time.monotonic()
                if now >= deadline:
                    break
                for connection, attempt in tuple(active.items()):
                    if now >= attempt.deadline:
                        connection.close()
                        del active[connection]
                        next_start = now
                if len(active) < MAX_CONNECT_CONTROLS and index < len(candidates) and now >= next_start:
                    literal = candidates[index]
                    index += 1
                    try:
                        if not self.policy.allows(literal, port, "tcp"):
                            raise PolicyError("destination-denied")
                        attempt = _GatewayConnect(
                            backend, literal, port, min(deadline, now + attempt_seconds),
                            lambda address, target_port, network: self.policy.allows(address, target_port, network))
                    except (OSError, ValueError):
                        next_start = now
                        continue
                    active[attempt.connection] = attempt
                    next_start = now + CONNECT_STAGGER_SECONDS
                if not active:
                    if index == len(candidates):
                        break
                    continue
                waits = [0.05, deadline - now, *(attempt.deadline - now for attempt in active.values())]
                if index < len(candidates) and len(active) < MAX_CONNECT_CONTROLS:
                    waits.append(next_start - now)
                readable, writable = _wait(
                    [connection for connection, attempt in active.items() if not attempt.writing],
                    [connection for connection, attempt in active.items() if attempt.writing],
                    timeout=max(0, min(waits)))
                for connection, attempt in tuple(active.items()):
                    if time.monotonic() >= attempt.deadline:
                        connection.close()
                        del active[connection]
                        next_start = time.monotonic()
                        continue
                    try:
                        complete = attempt.advance(connection in readable, connection in writable)
                    except (OSError, ValueError):
                        connection.close()
                        del active[connection]
                        next_start = time.monotonic()
                        continue
                    if complete:
                        if (self.stopped.is_set() or slot.evicted or _closed(control) or time.monotonic() >= deadline
                                or not self.policy.allows(attempt.literal, port, "tcp")):
                            raise NormalizerError("upstream-unavailable")
                        del active[connection]
                        return connection
            raise NormalizerError("upstream-unavailable")
        finally:
            for connection in active:
                connection.close()

    def _backend(self, item, command, host="0.0.0.0", port=0):
        backend = self.config["backends"][item["backend"]]
        connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            deadline = time.monotonic() + self.limits["connect_seconds"]
            connection.settimeout(self.limits["connect_seconds"])
            connection.connect((backend["address"], backend["port"]))
            connection.sendall(b"\x05\x01\x02")
            _frame(connection, lambda data: _expected(data, b"\x05\x02"), deadline)
            connection.sendall(upstream_auth(backend["username"], backend["password"]))
            _frame(connection, lambda data: _expected(data, b"\x01\x00"), deadline)
            connection.sendall(upstream_request(command, host, port))
            _, address, bound_port = _frame(connection, upstream_reply, deadline)
            if command == 3 and (address != backend["address"] or not bound_port):
                raise WireError("unexpected-upstream-relay")
            return connection, (address, bound_port)
        except (OSError, ValueError):
            connection.close()
            raise NormalizerError("upstream-unavailable") from None

    def _handle(self, connection, source, item, slot):
        backend_control = None
        phase = "greeting"
        try:
            deadline = time.monotonic() + self.limits["handshake_seconds"]
            connection.settimeout(self.limits["handshake_seconds"])
            _, response = _frame(connection, greeting, deadline)
            connection.sendall(response)
            phase = "authentication"
            _, response = _frame(connection, lambda data: authentication(data, item["username"], item["password"]), deadline)
            connection.sendall(response)
            phase = "request"
            if not self._promote(slot):
                raise NormalizerError("connection-capacity")
            _, command, host, port = _frame(connection, request, deadline)
            if command == 1:
                candidates = self._destinations(host, port, "tcp", connection, slot)[:MAX_CONNECT_CANDIDATES]
                backend_control = self._connect_candidates(item, candidates, port, connection, slot)
                connection.settimeout(self.limits["connect_seconds"])
                connection.sendall(reply(item["address"], item["port"]))
                phase = "relay"
                self._relay(connection, backend_control, slot)
            else:
                if item["name"] != "direct_hysteria" and (host not in ("0.0.0.0", "::") or port):
                    raise WireError("invalid-association-metadata")
                self._association(connection, source, item, slot)
        except (OSError, ValueError):
            if phase != "relay":
                with suppress(OSError):
                    connection.sendall(b"\x05\xff" if phase == "greeting" else
                                       b"\x01\x01" if phase == "authentication" else FAILURE)
        finally:
            connection.close()
            if backend_control is not None:
                backend_control.close()
            self._release(slot)
            with self.lock:
                self.workers.discard(threading.current_thread())

    def _relay(self, client, backend, slot):
        slot.last = last = self.clock()
        buffers = {client: bytearray(), backend: bytearray()}
        peers = {client: backend, backend: client}
        read_open, pending_fin = set(peers), set()
        for connection in peers:
            connection.setblocking(False)
        while not self.stopped.is_set() and not slot.evicted and self.clock() - last < self.limits["idle_seconds"]:
            readers = [connection for connection in read_open if len(buffers[peers[connection]]) < MAX_STREAM_BUFFER]
            writers = [connection for connection in peers if buffers[connection]]
            if not readers and not writers:
                return
            readable, writable = _wait(readers, writers)
            for connection in writable:
                try:
                    sent = connection.send(buffers[connection])
                except BlockingIOError:
                    continue
                if not sent:
                    return
                del buffers[connection][:sent]
                slot.last = last = self.clock()
            for connection in readable:
                try:
                    data = connection.recv(min(16384, MAX_STREAM_BUFFER - len(buffers[peers[connection]])))
                except BlockingIOError:
                    continue
                if not data:
                    read_open.remove(connection)
                    pending_fin.add(peers[connection])
                    continue
                buffers[peers[connection]].extend(data)
                slot.last = last = self.clock()
            for connection in tuple(pending_fin):
                if not buffers[connection]:
                    connection.shutdown(socket.SHUT_WR)
                    pending_fin.remove(connection)

    def _association(self, control, source, item, slot):
        if not self._admit_association(slot):
            raise NormalizerError("association-capacity")
        front = upstream = backend_control = None
        front_port = upstream_port = None
        try:
            front, front_port = self.front_pools[item["name"]].acquire()
            backend_control, relay = self._backend(item, 3)
            upstream, upstream_port = self.back_pools[item["backend"]].acquire()
            upstream.connect(relay)
            control.sendall(reply(item["address"], front_port))
            control.setblocking(False)
            backend_control.setblocking(False)
            source_ip = str(normalize_address(source[0]))
            pinned_source = None
            bindings, admitted = {}, set()
            slot.last = last = self.clock()
            maximum = self.limits["max_datagram_bytes"]
            while not self.stopped.is_set() and not slot.evicted and self.clock() - last < self.limits["idle_seconds"]:
                ready = _wait([control, backend_control, front, upstream])[0]
                if control in ready or backend_control in ready:
                    break
                if front in ready:
                    frame, address = front.recvfrom(maximum + 1)
                    if pinned_source is not None and address != pinned_source:
                        continue
                    if str(normalize_address(address[0])) != source_ip or not self.pending.acquire(blocking=False):
                        continue
                    try:
                        host, port, payload = datagram(frame, maximum)
                        key = (host, port)
                        if key not in bindings:
                            if len(bindings) >= self.limits["max_bindings_per_association"]:
                                continue
                            bindings[key] = self._destinations(host, port, "udp", control, slot)[0]
                        literal = bindings[key]
                        if not self.policy.allows(literal, port, "udp"):
                            continue
                        if _wait([control, backend_control], timeout=0)[0] or self.stopped.is_set():
                            break
                        packet = encoded_datagram(literal, port, payload, maximum)
                        upstream.send(packet)
                        admitted.add((literal, port))
                        pinned_source = address
                        slot.last = last = self.clock()
                    except (OSError, ValueError):
                        continue
                    finally:
                        self.pending.release()
                if upstream in ready:
                    frame = upstream.recv(maximum + 1)
                    try:
                        host, port, payload = datagram(frame, maximum)
                        if ((host, port) not in admitted or pinned_source is None
                                or not self.policy.allows(host, port, "udp")):
                            continue
                        front.sendto(encoded_datagram(host, port, payload, maximum), pinned_source)
                        slot.last = last = self.clock()
                    except (OSError, ValueError):
                        continue
        finally:
            if front is not None:
                control.close()
            if backend_control is not None:
                backend_control.close()
            if upstream is not None:
                pair = ((self.front_pools[item["name"]], front, front_port),
                        (self.back_pools[item["backend"]], upstream, upstream_port))
                with self.lock:
                    if self.stopped.is_set():
                        self._release_ports(pair)
                    else:
                        self.retired.append(pair)
            elif front is not None:
                self.front_pools[item["name"]].release(front, front_port)
            with self.lock:
                self.association_slots.discard(slot)


def main():
    class CategoricalParser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(2, "normalizer-unavailable\n")

    parser = CategoricalParser(description=__doc__)
    parser.add_argument("--config")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--validate-input", action="store_true")
    parser.add_argument("--resolver-worker", action="store_true")
    args = parser.parse_args()
    try:
        if args.resolver_worker:
            if args.config or args.validate or args.validate_input:
                raise NormalizerError("invalid-command")
            return resolver_worker()
        if not args.config or (args.validate and args.validate_input):
            raise NormalizerError("invalid-command")
        config = load_config(args.config, input_only=args.validate_input)
        if args.validate or args.validate_input:
            print("normalizer-config-valid")
            return 0
        if args.config == "-":
            raise NormalizerError("runtime-private-config-required")
        validate_runtime_environment(config)
        server = Normalizer(config)
        signal.signal(signal.SIGTERM, lambda *_: server.stopped.set())
        signal.signal(signal.SIGINT, lambda *_: server.stopped.set())
        server.start()
        print("normalizer-ready", flush=True)
        server.serve()
        return 0
    except NormalizerError as error:
        print("normalizer-unavailable:" + str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError) as error:
        print("normalizer-unavailable:" + type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
