"""Static receiver-contract regression tests for the observability control plane."""

import argparse
from contextlib import suppress
from pathlib import Path
import os
import re
import shlex
import socket
import ssl
import subprocess
import sys
import threading
from typing import Callable

import pytest
import yaml

from scripts.template_render import merge_render_vars, render_template

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "ansible/roles/observability_control_plane"


def _fixture_client_namespace() -> dict[str, object]:
    prepare = yaml.safe_load((ROLE / "molecule/enabled/prepare.yml").read_text())
    client = next(
        task
        for task in prepare[0]["tasks"]
        if task["name"] == "Install bounded direct mTLS fixture client"
    )
    namespace: dict[str, object] = {"__name__": "fixture_client"}
    exec(client["ansible.builtin.copy"]["content"], namespace)
    return namespace


def _values() -> dict:
    return {
        "observability_control_plane": {
            "ingress_port": 9443,
            "ingress_address": "10.23.0.2",
            "prometheus_listen": "127.0.0.1:9090",
            "relay_listen": "127.0.0.1:19091",
            "relay_binary_link": "/usr/local/libexec/observability-collector-vmagent",
            "relay_queue_dir": "/var/lib/observability-prometheus/relay-queue",
            "remote_write_path_prefix": "/remote-write/v1/nodes",
            "request_body_limit": "8m",
            "request_concurrency": 4,
            "request_rate": "20r/s",
            "request_rate_burst": 40,
            "config_root": "/etc/observability-control-plane",
            "data_dir": "/var/lib/observability-prometheus",
            "service_user": "prometheus",
            "service_group": "prometheus",
            "binary_link": "/usr/local/libexec/observability-prometheus",
            "tsdb_retention_time": "7d",
            "tsdb_retention_size": "1GB",
            "disk_measured_stop_seconds": 30,
            "ingest_identities": [
                {"node_id": "vpn-p0"},
                {"node_id": "vpn-p2"},
            ],
        }
    }


def test_adapter_unit_preserves_empty_expected_target_values_for_parser(
    tmp_path: Path,
) -> None:
    textfile_directory = tmp_path / "textfiles"
    textfile_directory.mkdir()
    values = _values()
    control_plane = values["observability_control_plane"]
    control_plane.update(
        {
            "data_dir": str(tmp_path / "data"),
            "tsdb_required_bytes": 0,
            "expected_targets": {
                "textfile_directory": str(textfile_directory),
                "expected_source_revision": "",
                "observed_source_revision": "",
                "expected_deployable_digest": "",
                "observed_deployable_digest": "",
            },
        }
    )

    rendered = render_template(
        ROLE / "templates/observability-control-plane-adapter.service.j2", values
    )
    exec_start = next(
        line.removeprefix("ExecStart=")
        for line in rendered.splitlines()
        if line.startswith("ExecStart=")
    )
    argv = shlex.split(exec_start)

    for option in (
        "--expected-source-revision",
        "--observed-source-revision",
        "--expected-deployable-digest",
        "--observed-deployable-digest",
    ):
        assert argv[argv.index(option) + 1] == ""

    result = subprocess.run(
        [
            sys.executable,
            str(ROLE / "files/observability-control-plane-adapter.py"),
            *argv[1:],
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 2
    assert "validation failed" in result.stderr
    assert "expected one argument" not in result.stderr
    assert (
        "stale" in (textfile_directory / "observability-control-plane.prom").read_text()
    )


def test_ingress_is_only_the_bounded_authenticated_write_path() -> None:
    rendered = render_template(
        ROLE / "templates/observability-remote-write.conf.j2", _values()
    )

    for required in (
        "listen 10.23.0.2:9443 ssl http2;",
        "ssl_client_certificate /run/credentials/observability-ingress.service/client-ca.crt;",
        "ssl_crl /run/credentials/observability-ingress.service/client.crl;",
        "ssl_verify_client on;",
        "client_max_body_size 8m;",
        "limit_conn observability_remote_write_conn 4;",
        "rate=20r/s;",
        "burst=40 nodelay;",
        'location ~ "^/remote-write/v1/nodes/',
        "if ($request_method != POST) { return 405; }",
        'if ($args != "") { return 400; }',
        "if ($observability_remote_write_node != $1) { return 403; }",
        f"rewrite ^ /api/v1/write?extra_label={INGRESS}=$observability_remote_write_node break;",
        "proxy_pass http://127.0.0.1:19091;",
        'proxy_set_header Host "127.0.0.1:19091";',
        "X-Prometheus-Remote-Write-Version $http_x_prometheus_remote_write_version;",
        "location / { return 404; }",
    ):
        assert required in rendered

    for forbidden in (
        "/api/v1/query",
        "/-/reload",
        "proxy_set_header Authorization",
        "127.0.0.1:9090",
        f"extra_label={INGRESS}=$1",
        "extra_label=ingress_node=",
        "extra_label=node=",
    ):
        assert forbidden not in rendered


def test_ingress_requires_relay_and_relay_writes_only_to_loopback_prometheus() -> None:
    ingress = render_template(
        ROLE / "templates/observability-ingress.service.j2", _values()
    )
    relay = render_template(
        ROLE / "templates/observability-prometheus-relay.service.j2", _values()
    )

    assert "Requires=observability-prometheus-relay.service" in ingress
    assert "observability-prometheus-relay.service" in next(
        line for line in ingress.splitlines() if line.startswith("After=")
    )
    exec_start = next(line for line in relay.splitlines() if line.startswith("ExecStart="))
    argv = shlex.split(exec_start.removeprefix("ExecStart="))
    assert argv[0] == "/usr/local/libexec/observability-collector-vmagent"
    flags = dict(arg.split("=", 1) for arg in argv[1:])
    assert flags == {
        "-httpListenAddr": "127.0.0.1:19091",
        "-remoteWrite.url": "http://127.0.0.1:9090/api/v1/write",
        "-remoteWrite.forcePromProto": "true",
        "-remoteWrite.disableOnDiskQueue": "true",
        "-remoteWrite.queues": "1",
        "-remoteWrite.tmpDataPath": "/var/lib/observability-prometheus/relay-queue",
        "-remoteWrite.maxDiskUsagePerURL": "67108864",
        "-remoteWrite.maxBlockSize": "8388608",
        "-remoteWrite.flushInterval": "1s",
        "-memory.allowedBytes": "33554432",
        "-remoteWrite.relabelConfig": "/etc/observability-control-plane/relay-relabel.yml",
        "-remoteWrite.maxHourlySeries": "4400",
        "-maxLabelsPerTimeseries": "16",
        "-maxLabelNameLen": "64",
        "-maxLabelValueLen": "128",
    }
    assert re.fullmatch(r"ingress_[0-9a-f]{32}", INGRESS)
    for required in (
        "Slice=observability-collector.slice",
        "BindsTo=observability-disk-guard.service",
        "ConditionPathExists=!/var/lib/observability-disk-guard/latched",
        "User=prometheus",
        "MemoryMax=128M",
        "ReadWritePaths=/var/lib/observability-prometheus/relay-queue",
        "ProtectSystem=strict",
        "NoNewPrivileges=true",
    ):
        assert required in relay.splitlines()


def _relay_rules() -> list[dict]:
    values = _values()
    values["observability_alert_policy"] = {"required_systemd_units": ["nginx.service", "xray.service"]}
    values["observability_push"] = {"node_id": "vpn-p2"}
    values["observability_control_plane"]["field_report"] = {"source_nodes": ["vpn-p0"]}
    return yaml.safe_load(render_template(ROLE / "templates/observability-prometheus-relay-relabel.yml.j2", values))


def _ingress_label() -> str:
    """The label name ingress appends, read from the rendered nginx route rather than recomputed."""
    route = render_template(ROLE / "templates/observability-remote-write.conf.j2", _values())
    match = re.search(r"extra_label=([A-Za-z_][A-Za-z0-9_]*)=\$observability_remote_write_node", route)
    assert match is not None
    return match.group(1)


INGRESS = _ingress_label()


def _relabel(rules: list[dict], labels: dict[str, str] | list[tuple[str, str]]) -> dict[str, str] | None:
    """Apply the relay rules with vmagent's list semantics; None means the series is dropped.

    A payload can repeat a label name, and ingress appends its label after the payload
    labels, so the series is a list of pairs. As in vmagent, a read takes the first copy,
    a write overwrites the first copy or appends, and labeldrop or labelkeep removes every
    copy. Prometheus refuses a series that still repeats a name, so the model does too.
    """
    pairs = list(labels.items()) if isinstance(labels, dict) else list(labels)

    def read(name: str) -> str:
        return next((value for key, value in pairs if key == name), "")

    def write(name: str, value: str) -> None:
        for index, (key, _) in enumerate(pairs):
            if key == name:
                pairs[index] = (name, value)
                return
        pairs.append((name, value))

    for rule in rules:
        regex = re.compile(rule["regex"])
        action = rule["action"]
        if action in ("keep", "drop"):
            matched = regex.fullmatch(";".join(read(name) for name in rule["source_labels"])) is not None
            if matched != (action == "keep"):
                return None
        elif action == "labelkeep":
            pairs = [(key, value) for key, value in pairs if regex.fullmatch(key)]
        elif action == "labeldrop":
            pairs = [(key, value) for key, value in pairs if not regex.fullmatch(key)]
        elif action == "replace":
            match = regex.fullmatch(";".join(read(name) for name in rule["source_labels"]))
            if match:
                write(rule["target_label"], match.expand(rule["replacement"].replace("$1", r"\1")))
        elif action == "labelmap":
            for key, value in list(pairs):
                if regex.fullmatch(key):
                    write(rule["replacement"], value)
        else:
            raise AssertionError(action)
    names = [key for key, _ in pairs]
    assert len(names) == len(set(names)), f"Prometheus refuses a repeated label name: {names}"
    return dict(pairs)


@pytest.mark.parametrize(
    "pushed",
    [
        {"__name__": "attacker_series"},
        {"__name__": "node_systemd_unit_state", "name": "other.service", "state": "active"},
        {"__name__": "node_systemd_unit_state", "name": "nginxXservice", "state": "active"},
        {"__name__": "node_systemd_unit_state", "name": "nginx.service", "state": "inactive"},
        {"__name__": "node_cpu_seconds_total", "name": "nginx.service"},
        {"__name__": "node_filesystem_avail_bytes", "mountpoint": "/srv/random-1"},
        {"__name__": "node_network_receive_bytes_total", "device": "veth9f3a"},
        {"__name__": "node_load1", "reason": "random-1"},
        {"__name__": "vpn_burn_x", "name": "a;", "state": "s"},
        {"__name__": "vmagent_remotewrite_packets_dropped_total", "job": "observability-relay"},
        {"__name__": "node_load1", "job": ""},
    ],
    ids=lambda pushed: "-".join(pushed.values()),
)
def test_relay_drops_series_outside_the_sender_allowlist(pushed: dict[str, str]) -> None:
    assert _relabel(_relay_rules(), {"job": "node-exporter", **pushed, INGRESS: "vpn-p0"}) is None


@pytest.mark.parametrize("sender", ["vpn-p2", "vpn-p0"])
@pytest.mark.parametrize("node,role", [
    ("observability-control-plane", "control-plane-adapter"),
    ("protocol-liveness", "liveness-published-evidence"),
])
def test_relay_names_adapter_evidence_by_its_sender(sender: str, node: str, role: str) -> None:
    pushed = {"__name__": "vpn_observability_evidence_timestamp_seconds", "job": "node-exporter", "node": node, "role": role}
    assert _relabel(_relay_rules(), {**pushed, INGRESS: sender}) == {**pushed, "node": sender}


def test_relay_keeps_allowed_series_and_only_allowed_labels() -> None:
    rules = _relay_rules()

    assert _relabel(
        rules,
        {
            "__name__": "node_cpu_seconds_total", "job": "node-exporter", "cpu": "0", "mode": "idle",
            "environment": "prod", "node": "forged-node", "ingress_node": "forged-node", "attacker_label": "random-1",
            INGRESS: "vpn-p0",
        },
    ) == {
        "__name__": "node_cpu_seconds_total", "job": "node-exporter", "cpu": "0", "mode": "idle",
        "environment": "prod", "node": "vpn-p0",
    }
    for kept in (
        {"__name__": "node_systemd_unit_state", "name": "xray.service", "state": "failed"},
        {"__name__": "vm_rows_ignored_total", "reason": "too_many_labels"},
        {"__name__": "up", "instance": "127.0.0.1:9100"},
        {"__name__": "node_filesystem_avail_bytes", "mountpoint": "/", "device": "/dev/vda1", "fstype": "ext4"},
        {"__name__": "node_filesystem_size_bytes", "mountpoint": "/", "device": "/dev/root", "fstype": "ext4"},
    ):
        kept["job"] = "observability-agent"
        assert _relabel(rules, {**kept, INGRESS: "vpn-p0"}) == {**kept, "node": "vpn-p0"}


@pytest.mark.parametrize(
    ("ingress", "name", "expected_node"),
    [
        ("vpn-p2", "vpn_protocol_probe_success", "vpn-path"),
        ("vpn-p2", "vpn_protocol_probe_duration_seconds_bucket", "vpn-path"),
        ("vpn-p0", "vpn_protocol_probe_success", None),
        ("vpn-p0", "vpn_field_report_attempts_total", "vpn-p0"),
        ("vpn-p2", "vpn_field_report_attempts_total", None),
        ("vpn-p0", "vpn_awg_handshake_fresh_peers", "vpn-p0"),
        ("vpn-p0", "vpn_hysteria_online_connections", "vpn-p0"),
        ("vpn-p2", "vpn_observability_evidence_state", "vpn-p2"),
    ],
)
def test_relay_accepts_each_family_only_from_its_owner(ingress: str, name: str, expected_node: str | None) -> None:
    labels = _relabel(
        _relay_rules(),
        {
            "__name__": name, "job": "node-exporter", "node": "vpn-path",
            "protocol": "xhttp", "vantage": "sentinel-a", "le": "0.1", INGRESS: ingress,
        },
    )

    if expected_node is None:
        assert labels is None
        return
    assert labels is not None
    assert labels["node"] == expected_node
    assert INGRESS not in labels and f"{INGRESS}_probe" not in labels
    assert (labels["protocol"], labels["vantage"]) == ("xhttp", "sentinel-a")


@pytest.mark.parametrize(
    "payload",
    [
        [("ingress_node", "vpn-p2")],
        [("ingress_node", "vpn-p2"), ("node", "vpn-path"), ("node", "vpn-other")],
    ],
    ids=["spoofed-ingress-node", "spoofed-ingress-node-and-repeated-node"],
)
def test_an_enrolled_node_cannot_send_probes_by_spoofing_the_collector(payload: list[tuple[str, str]]) -> None:
    series = [("__name__", "vpn_protocol_probe_success"), ("job", "node-exporter"), ("protocol", "xhttp"),
              ("vantage", "sentinel-a"), *payload, (INGRESS, "vpn-p0")]
    assert _relabel(_relay_rules(), series) is None
    other = [(key, "vpn_awg_handshake_fresh_peers" if key == "__name__" else value) for key, value in series]
    assert _relabel(_relay_rules(), other)["node"] == "vpn-p0"


def test_the_ingress_label_name_is_private_and_shared_by_ingress_and_relay() -> None:
    values = _values()
    values["observability_control_plane"]["tls"] = {"server_key_pem": "fixture-key-a"}
    route_a = render_template(ROLE / "templates/observability-remote-write.conf.j2", values)
    values["observability_control_plane"]["tls"] = {"server_key_pem": "fixture-key-b"}
    route_b = render_template(ROLE / "templates/observability-remote-write.conf.j2", values)
    label_a, label_b = (re.search(r"extra_label=([a-z0-9_]+)=", route).group(1) for route in (route_a, route_b))
    assert label_a != label_b and "ingress_node" not in (label_a, label_b)
    relay = _relay_rules()
    assert {"action": "labelmap", "regex": INGRESS, "replacement": "node"} in relay


def test_collector_preserves_expected_targets_and_sender_cannot_publish_them():
    rules = _relay_rules()
    for target in ("vpn-p0", "vpn_p1"):
        labels = {"__name__": "vpn_observability_expected_target", "job": "node-exporter",
                  "role": "watchdog", "node": target}
        assert _relabel(rules, {**labels, INGRESS: "vpn-p2"}) == labels
        assert _relabel(rules, {**labels, INGRESS: "vpn-p0"}) is None


def test_tcp_stall_metrics_survive_sender_and_relay():
    template = ROOT / "ansible/roles/observability_agent/templates/prometheus.yml.j2"
    sender = yaml.safe_load(render_template(template, merge_render_vars()))["scrape_configs"][0]
    relay = _relay_rules()
    for metric in ("vpn_tcp_stall_collection_success", "vpn_tcp_stall_collected_timestamp_seconds",
                   "vpn_tcp_stalled_connections"):
        labels = {"__name__": metric, "job": sender["job_name"]}
        if metric == "vpn_tcp_stalled_connections":
            labels.update(protocol="p0", state="unacked")
        sent = _relabel(sender["metric_relabel_configs"], labels)
        assert sent == labels
        assert _relabel(relay, {**sent, INGRESS: "vpn-p0"}) == {**labels, "node": "vpn-p0"}


def test_root_filesystem_metrics_survive_sender_and_relay_with_the_mount_source_as_device() -> None:
    template = ROOT / "ansible/roles/observability_agent/templates/prometheus.yml.j2"
    sender = yaml.safe_load(render_template(template, merge_render_vars()))["scrape_configs"][0]
    for device in ("/dev/vda1", "/dev/sda1", "/dev/root"):
        labels = {"__name__": "node_filesystem_avail_bytes", "job": sender["job_name"],
                  "mountpoint": "/", "device": device, "fstype": "ext4"}
        sent = _relabel(sender["metric_relabel_configs"], labels)
        assert sent == labels
        assert _relabel(_relay_rules(), {**sent, INGRESS: "vpn-p0"}) == {**labels, "node": "vpn-p0"}
    for name, device in (("node_disk_io_time_seconds_total", "/dev/vda1"), ("node_network_up", "veth9f3a")):
        labels = {"__name__": name, "job": sender["job_name"], "device": device}
        assert _relabel(sender["metric_relabel_configs"], labels) is None


def test_relay_allowlist_matches_the_sender() -> None:
    """The lists are literals in both templates; this fails when one side changes alone."""
    values = merge_render_vars()
    sender = yaml.safe_load(
        render_template(ROOT / "ansible/roles/observability_agent/templates/prometheus.yml.j2", values)
    )
    node, systemd, agent = (job["metric_relabel_configs"] for job in sender["scrape_configs"])
    relay = yaml.safe_load(
        render_template(ROLE / "templates/observability-prometheus-relay-relabel.yml.j2", values)
    )
    relay = relay[next(index for index, rule in enumerate(relay) if rule.get("source_labels") == ["job"]):]

    def inner(regex: str) -> str:
        assert regex.startswith("^(") and regex.endswith(")$")
        return regex[2:-2]

    units = systemd[0]["regex"].removeprefix("^node_systemd_unit_state;").removesuffix("$")
    assert relay[0] == {
        "action": "keep",
        "source_labels": ["job"],
        "regex": "|".join(job["job_name"] for job in sender["scrape_configs"]),
    }
    assert relay[2] == {
        "action": "keep", "source_labels": ["__name__", "name"], "regex": "node_systemd_unit_state;.+|[^;]+;",
    }
    del relay[2], relay[0]
    assert relay[0] == {
        "action": "keep",
        "source_labels": ["__name__", "name", "state"],
        "regex": "node_systemd_unit_state;%s|(up|%s|%s);;.*"
        % (units, inner(node[0]["regex"]), inner(agent[0]["regex"])),
    }
    assert relay[1:4] == [node[1], node[2], agent[1]]
    assert relay[4]["action"] == "labelkeep" and len(relay) == 5
    assert set(inner(relay[4]["regex"]).split("|")) == {"instance", "environment"}.union(
        *(set(inner(job[-1]["regex"]).split("|")) for job in (node, systemd, agent))
    )


def test_ingress_binds_each_certificate_subject_to_exact_node_path() -> None:
    rendered = render_template(
        ROLE / "templates/observability-remote-write.conf.j2", _values()
    )

    assert '"CN=vpn-p0" vpn-p0;' in rendered
    assert '"CN=vpn-p2" vpn-p2;' in rendered
    assert 'default "";' in rendered


def test_ingress_has_no_obsolete_deadman_reverse_receiver() -> None:
    values = _values()
    control = values["observability_control_plane"]
    control["ingest_identities"].append({"node_id": "deadman-control"})
    control["alerting"] = {
        "deadman": {
            "enabled": True,
            "node_id": "deadman-control",
            "reverse_listen": "127.0.0.1:19096",
            "reverse_path": "/observability/v1/deadman/reverse",
        }
    }

    rendered = render_template(
        ROLE / "templates/observability-remote-write.conf.j2", values
    )

    assert "location = /observability/v1/deadman/reverse" not in rendered
    assert "if ($ssl_client_verify != SUCCESS) { return 403; }" in rendered
    assert "proxy_pass http://127.0.0.1:19096/v1/deadman/reverse;" not in rendered


def test_prometheus_service_is_loopback_only_and_storage_is_bounded() -> None:
    rendered = render_template(
        ROLE / "templates/observability-prometheus.service.j2", _values()
    )

    for required in (
        "--web.listen-address=127.0.0.1:9090",
        "--web.enable-remote-write-receiver",
        "--storage.tsdb.retention.time=7d",
        "--storage.tsdb.retention.size=1GB",
        "ProtectSystem=strict",
        "NoNewPrivileges=true",
        "PrivateDevices=true",
        "ProtectKernelTunables=yes",
        "ProtectKernelModules=yes",
        "ProtectControlGroups=yes",
        "ProtectKernelLogs=yes",
        "ProtectClock=yes",
        "LockPersonality=yes",
        "RestrictNamespaces=yes",
        "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
        "ReadWritePaths=/var/lib/observability-prometheus",
    ):
        assert required in rendered
    assert "0.0.0.0:9090" not in rendered


def test_role_defaults_and_tasks_fail_closed_before_host_writes() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())[
        "observability_control_plane"
    ]
    enabled = (ROLE / "tasks/enable.yml").read_text()

    assert defaults["enabled"] is False
    assert defaults["prometheus"]["version"] == ""
    assert defaults["relay"]["version"] == ""
    assert defaults["relay"]["sha256"] == {"amd64": "", "arm64": ""}
    assert defaults["relay_install_root"] != defaults["install_root"]
    assert defaults["tls"]["server_key_pem"] == ""
    assert "requires exact bounded receiver settings" in enabled
    helper = (ROLE / "files/observability-tls-preflight.py").read_text()
    assert "sslclient_public" in enabled
    assert '"-crl_check_all"' in helper
    assert '"-verify_ip"' in helper
    assert "check_mode: false" in enabled
    assert "observability_control_plane.ingress_address" in enabled
    assert "/etc/nginx/sites-enabled/default" not in enabled


def test_enabled_role_refuses_missing_pins_and_mtls_before_mutation(
    tmp_path: Path,
) -> None:
    playbook = tmp_path / "missing-control-plane-contract.yml"
    playbook.write_text("""---
- hosts: localhost
  connection: local
  gather_facts: false
  become: false
  vars:
    observability_control_plane:
      enabled: true
  roles:
    - observability_control_plane
""")

    result = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=ROOT,
        env={**os.environ, "ANSIBLE_ROLES_PATH": str(ROOT / "ansible/roles")},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "changed=0" in result.stdout


@pytest.mark.parametrize(
    ("relay_pinned", "series_per_node"),
    [(True, 2200), (False, 2200), (True, None), (True, 0), (True, "unlimited")],
    ids=["relay-pinned", "relay-unpinned", "series-budget-default", "series-budget-zero", "series-budget-text"],
)
def test_enabled_role_requires_relay_pins_in_the_receiver_contract(
    tmp_path: Path, relay_pinned: bool, series_per_node: object
) -> None:
    role = yaml.safe_load((ROLE / "defaults/main.yml").read_text())["observability_control_plane"]
    archive = {"amd64": "https://example.invalid/a.tar.gz", "arm64": "https://example.invalid/b.tar.gz"}
    digest = {"amd64": "a" * 64, "arm64": "b" * 64}
    role.update(
        enabled=True,
        ingress_address="10.23.0.2",
        tls={key: "fixture" for key in role["tls"]},
        ingest_identities=[{"node_id": "vpn-p0", "client_cert_pem": "fixture"}],
    )
    role["prometheus"].update(
        version="3.17.0", urls=archive, sha256=digest,
        archive_members={"amd64": "prometheus", "arm64": "prometheus"},
    )
    del role["relay_series_per_node"]
    if series_per_node is not None:
        role["relay_series_per_node"] = series_per_node
    if relay_pinned:
        role["relay"] = {
            "version": "v1.159.0", "urls": archive, "sha256": digest,
            "archive_members": {"amd64": "vmagent-prod", "arm64": "vmagent-prod"},
        }
    playbook = tmp_path / "relay-contract.yml"
    playbook.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False, "become": False,
        "vars": {"observability_control_plane": role},
        "roles": ["observability_control_plane"],
    }]))

    result = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=ROOT,
        env={**os.environ, "ANSIBLE_ROLES_PATH": str(ROOT / "ansible/roles")},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "changed=0" in result.stdout
    accepted = relay_pinned and series_per_node in (None, 2200)
    assert ("Enabled collector requires mode-matched alerting" in result.stdout) is accepted


def test_enabled_molecule_archive_matches_runtime_release_strip_contract() -> None:
    prepare = (ROLE / "molecule/enabled/prepare.yml").read_text()
    fixture = yaml.safe_load(
        (ROLE / "molecule/enabled/tasks/fixture-contract.yml").read_text()
    )
    config = fixture[-1]["ansible.builtin.set_fact"]["observability_control_plane"]

    assert "prometheus-fixture" not in prepare
    assert ".private-fixture-v3" in prepare
    assert config["prometheus"]["archive_members"] == {
        "amd64": "prometheus-3.17.0.linux-amd64/prometheus",
        "arm64": "prometheus-3.17.0.linux-arm64/prometheus",
    }
    assert config["prometheus"]["promtool_archive_members"] == {
        "amd64": "prometheus-3.17.0.linux-amd64/promtool",
        "arm64": "prometheus-3.17.0.linux-arm64/promtool",
    }
    assert config["alerting"]["alertmanager"]["archive_members"] == {
        "amd64": "alertmanager-0.35.1.linux-amd64/alertmanager",
        "arm64": "alertmanager-0.35.1.linux-arm64/alertmanager",
    }
    assert config["alerting"]["alertmanager"]["amtool_archive_members"] == {
        "amd64": "alertmanager-0.35.1.linux-amd64/amtool",
        "arm64": "alertmanager-0.35.1.linux-arm64/amtool",
    }
    assert (
        "runtime_release_archive_strip_components: 1"
        in (ROLE / "tasks/enable.yml").read_text()
    )


def test_enabled_fixture_declares_a_strictly_verifiable_mtls_certificate_chain() -> (
    None
):
    prepare = (ROLE / "molecule/enabled/prepare.yml").read_text()

    assert "basicConstraints=critical,CA:TRUE" in prepare
    assert "keyUsage=critical,keyCertSign,cRLSign" in prepare
    assert "basicConstraints=critical,CA:FALSE" in prepare
    assert "keyUsage=critical,digitalSignature,keyEncipherment" in prepare
    assert "extendedKeyUsage=serverAuth" in prepare
    assert "extendedKeyUsage=clientAuth" in prepare
    assert "authorityKeyIdentifier=keyid,issuer" in prepare
    assert "subjectKeyIdentifier=hash" in prepare
    assert "openssl verify -x509_strict -purpose sslserver" in prepare
    assert "openssl verify -x509_strict -purpose sslclient" in prepare


def test_enabled_fixture_certificate_extensions_pass_strict_openssl_verification(
    tmp_path: Path,
) -> None:
    def openssl(*arguments: str) -> None:
        subprocess.run(
            ["openssl", *arguments],
            cwd=tmp_path,
            capture_output=True,
            check=True,
        )

    ca = tmp_path / "ca.crt"
    ca_key = tmp_path / "ca.key"
    openssl(
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "1",
        "-subj",
        "/CN=fixture-ca",
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-addext",
        "keyUsage=critical,keyCertSign,cRLSign",
        "-addext",
        "subjectKeyIdentifier=hash",
        "-keyout",
        str(ca_key),
        "-out",
        str(ca),
    )
    for name, subject, purpose, extension in (
        (
            "server",
            "/CN=ingest.fixture.test",
            "sslserver",
            "extendedKeyUsage=serverAuth\n"
            "subjectAltName=DNS:ingest.fixture.test,DNS:control.fixture.test\n",
        ),
        (
            "client",
            "/CN=vpn-p0",
            "sslclient",
            "extendedKeyUsage=clientAuth\n",
        ),
    ):
        key = tmp_path / f"{name}.key"
        request = tmp_path / f"{name}.csr"
        certificate = tmp_path / f"{name}.crt"
        extensions = tmp_path / f"{name}.ext"
        extensions.write_text(
            "basicConstraints=critical,CA:FALSE\n"
            "keyUsage=critical,digitalSignature,keyEncipherment\n"
            f"{extension}"
            "authorityKeyIdentifier=keyid,issuer\n"
            "subjectKeyIdentifier=hash\n",
            encoding="utf-8",
        )
        openssl(
            "req",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-subj",
            subject,
            "-keyout",
            str(key),
            "-out",
            str(request),
        )
        openssl(
            "x509",
            "-req",
            "-days",
            "1",
            "-CA",
            str(ca),
            "-CAkey",
            str(ca_key),
            "-CAcreateserial",
            "-in",
            str(request),
            "-out",
            str(certificate),
            "-extfile",
            str(extensions),
        )
        openssl(
            "verify",
            "-x509_strict",
            "-purpose",
            purpose,
            "-CAfile",
            str(ca),
            str(certificate),
        )


def test_disabled_molecule_seeds_retained_tsdb_once_before_idempotence() -> None:
    converge = (ROLE / "molecule/default/converge.yml").read_text()
    prepare = (ROLE / "molecule/default/prepare.yml").read_text()

    assert "Seed historical TSDB marker" not in converge
    assert "Create historical TSDB directory" in prepare
    assert "Seed historical TSDB marker" in prepare


def test_prometheus_restart_is_conditional_on_published_runtime_changes() -> None:
    def flatten(rows):
        for row in rows:
            yield row
            for key in ("block", "rescue", "always"):
                yield from flatten(row.get(key, []))

    tasks = list(flatten(yaml.safe_load((ROLE / "tasks/enable.yml").read_text())))
    nested = [
        child
        for task in tasks
        for section in ("block", "rescue", "always")
        for child in task.get(section, [])
    ]
    by_name = {task["name"]: task for task in [*tasks, *nested]}

    assert by_name["Install Prometheus service unit"]["register"] == (
        "_observability_prometheus_unit"
    )
    assert (
        by_name["Point current configuration at candidate generation"]["register"]
        == "_observability_prometheus_activation"
    )
    service = by_name["Start or restart Prometheus for the published generation"][
        "ansible.builtin.systemd_service"
    ]
    assert service["state"] == (
        "{{ 'restarted' if (_observability_prometheus_unit.changed or "
        "_observability_prometheus_activation.changed or "
        "_observability_prometheus_runtime_changed) else 'started' }}"
    )


def test_enabled_receiver_waits_for_the_exact_get_refusal_before_red_path_checks() -> (
    None
):
    verify = yaml.safe_load((ROLE / "molecule/enabled/verify.yml").read_text())
    tasks = verify[0]["tasks"]
    by_name = {task["name"]: task for task in tasks}
    readiness = by_name[
        "Wait for the receiver and assert the authenticated GET refusal"
    ]
    command = readiness["ansible.builtin.command"]["argv"]

    assert command[0] == "/var/tmp/observability-control-plane-fixture/mtls-client.py"
    assert command[command.index("--server-name") + 1] == "10.23.0.2"
    assert command[command.index("--path") + 1] == "/remote-write/v1/nodes/vpn-p0"
    assert readiness["failed_when"] is False
    assert readiness["retries"] == 10
    assert readiness["delay"] == 1
    assert readiness["until"] == "get_request.stdout == '405'"

    names = [task["name"] for task in tasks]
    for red_path in (
        "Assert remote-write receiver rejects a missing or wrong SNI",
        "Assert remote-write receiver rejects a CN path mismatch",
        "Submit an oversized request and require exact server-side 413",
        "Assert invalid protobuf reaches the node-label relay and is rejected",
    ):
        assert names.index(readiness["name"]) < names.index(red_path)


def test_enabled_receiver_checks_use_the_bounded_direct_fixture_client() -> None:
    verify = yaml.safe_load((ROLE / "molecule/enabled/verify.yml").read_text())
    client_tasks = [
        task
        for task in verify[0]["tasks"]
        if task.get("ansible.builtin.command", {}).get("argv", [None])[0]
        == "/var/tmp/observability-control-plane-fixture/mtls-client.py"
    ]
    prepare_text = (ROLE / "molecule/enabled/prepare.yml").read_text(encoding="utf-8")
    assert "except ssl.SSLError:\n                  return 60" in prepare_text
    assert (
        "except (OSError, http.client.HTTPException, ValueError):\n                  return 2"
        in prepare_text
    )

    wrong_sni = next(
        task
        for task in client_tasks
        if task["name"] == "Assert remote-write receiver rejects a missing or wrong SNI"
    )
    assert wrong_sni["failed_when"] == "wrong_sni.rc != 60"

    mismatched_cn = next(
        task
        for task in client_tasks
        if task["name"] == "Assert remote-write receiver rejects a CN path mismatch"
    )
    mismatch_command = mismatched_cn["ansible.builtin.command"]["argv"]
    assert mismatch_command[mismatch_command.index("--method") + 1] == "POST"
    assert mismatched_cn["failed_when"] == (
        "mismatched_cn.stdout != '403' and mismatched_cn.rc != 60"
    )
    assert mismatch_command[mismatch_command.index("--cert") + 1].endswith(
        "client-vpn-p0.crt"
    )
    assert mismatch_command[mismatch_command.index("--path") + 1].endswith("/vpn-p1")

    assert len(client_tasks) == 6
    for task in client_tasks:
        command = task["ansible.builtin.command"]["argv"]
        assert (
            command[0] == "/var/tmp/observability-control-plane-fixture/mtls-client.py"
        )
        assert "--server-name" in command
        assert "--path" in command

    readiness_name = "Wait for the receiver and assert the authenticated GET refusal"
    for task in client_tasks:
        if task["name"] == readiness_name:
            continue
        result = task["register"]
        assert task["retries"] == 2
        assert task["delay"] == 1
        if result == "oversized_request":
            assert task["until"] == (
                "oversized_request.stdout == '413' and oversized_request.rc == 0"
            )
        else:
            assert task["until"] == (
                f"({result}.msg | default('')) != 'Error executing command.'"
            )


def test_enabled_receiver_fixture_normalizes_tls_rejections_only() -> None:
    verify = yaml.safe_load((ROLE / "molecule/enabled/verify.yml").read_text())
    client_tasks = [
        task
        for task in verify[0]["tasks"]
        if task.get("ansible.builtin.command", {}).get("argv", [None])[0]
        == "/var/tmp/observability-control-plane-fixture/mtls-client.py"
    ]
    prepare = yaml.safe_load((ROLE / "molecule/enabled/prepare.yml").read_text())
    curl_dependency = next(
        task
        for task in prepare[0]["tasks"]
        if task["name"] == "Install curl for the bounded mTLS fixture client"
    )
    assert curl_dependency["ansible.builtin.apt"] == {
        "name": ["curl", "logrotate"],
        "state": "present",
        "update_cache": True,
        "cache_valid_time": 3600,
    }
    client = next(
        task
        for task in prepare[0]["tasks"]
        if task["name"] == "Install bounded direct mTLS fixture client"
    )
    content = client["ansible.builtin.copy"]["content"]

    assert "subprocess.run(" in content
    assert '"curl",' in content
    assert content[content.index('"curl",') :].startswith(
        '"curl",\n        "--disable",'
    )
    assert '"--noproxy",' in content
    assert '"--resolve",' in content
    assert '"--cacert",' in content
    assert '"--cert",' in content
    assert '"--key",' in content
    assert '"--max-time",' in content
    assert '"--output",' in content
    assert '"%{http_code}",' in content
    assert '"--data-binary",' in content
    assert '"@-",' in content
    assert 'input=b"x" * args.body_size' in content
    assert "stderr=subprocess.DEVNULL" in content
    assert 'raise FixtureTransportError("curl_unavailable")' in content
    assert "print(str(error), file=sys.stderr)" in content
    assert "asyncio" not in content
    assert "threading" not in content
    assert "makefile" not in content
    assert "select" not in content
    assert 'if status != "413":' in content
    assert "MAX_BODY_SIZE = 8 * 1024 * 1024 + 1" in content

    oversized = next(
        task for task in client_tasks if task["name"].startswith("Submit an oversized")
    )
    oversized_command = oversized["ansible.builtin.command"]["argv"]
    assert oversized_command[oversized_command.index("--body-size") + 1] == "8388609"
    assert oversized["failed_when"] == (
        "oversized_request.stdout != '413' or oversized_request.rc != 0"
    )


def test_enabled_fixture_classifies_a_missing_curl_binary_without_raw_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    namespace = _fixture_client_namespace()

    def unavailable(*_args: object, **_kwargs: object) -> object:
        raise FileNotFoundError("do not expose this path")

    monkeypatch.setattr(namespace["subprocess"], "run", unavailable)
    args = argparse.Namespace(
        server_name="fixture.test",
        path="/remote-write/v1/nodes/fixture",
        method="POST",
        ca="ca.pem",
        cert="cert.pem",
        key="key.pem",
        body_size=1,
    )
    with pytest.raises(OSError, match="curl_unavailable"):
        namespace["send_oversized_request"](args, None)


def _read_headers(connection: socket.socket) -> bytes:
    received = b""
    while b"\r\n\r\n" not in received:
        received += connection.recv(4096)
    return received.split(b"\r\n\r\n", 1)[1]


def _tls_fixture_server(
    tmp_path: Path, handler: Callable[[ssl.SSLSocket], None]
) -> tuple[int, Path, Path, threading.Thread]:
    certificate = tmp_path / "certificate.pem"
    private_key = tmp_path / "private-key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=fixture.test",
            "-addext",
            "subjectAltName=DNS:fixture.test",
            "-keyout",
            str(private_key),
            "-out",
            str(certificate),
        ],
        capture_output=True,
        check=True,
    )
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(certificate, private_key)

    def serve() -> None:
        connection, _ = listener.accept()
        tls_connection = server_context.wrap_socket(connection, server_side=True)
        try:
            handler(tls_connection)
        finally:
            with suppress(OSError):
                tls_connection.close()
            listener.close()

    thread = threading.Thread(target=serve)
    thread.start()
    return listener.getsockname()[1], certificate, private_key, thread


def _run_oversized_request(
    namespace: dict[str, object],
    port: int,
    certificate: Path,
    private_key: Path,
    body_size: int,
    timeout: float = 5,
) -> int:
    namespace["DIRECT_PORT"] = port
    namespace["DIRECT_ADDRESS"] = "127.0.0.1"
    namespace["CURL_MAX_TIME"] = timeout
    namespace["CURL_PROCESS_TIMEOUT"] = timeout + 1
    args = argparse.Namespace(
        server_name="fixture.test",
        path="/remote-write/v1/nodes/fixture",
        method="POST",
        ca=str(certificate),
        cert=str(certificate),
        key=str(private_key),
        body_size=body_size,
    )
    return namespace["send_oversized_request"](args, None)


@pytest.mark.parametrize("_attempt", range(2))
def test_enabled_fixture_accepts_413_returned_during_streaming_upload(
    tmp_path: Path, _attempt: int
) -> None:
    namespace = _fixture_client_namespace()
    response = b"HTTP/1.1 413 Request Entity Too Large\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"

    def reject_after_headers(server: ssl.SSLSocket) -> None:
        _read_headers(server)
        server.sendall(response)
        server.close()

    port, certificate, private_key, thread = _tls_fixture_server(
        tmp_path, reject_after_headers
    )
    try:
        assert (
            _run_oversized_request(namespace, port, certificate, private_key, 65537)
            == 413
        )
    finally:
        thread.join(timeout=1)
    assert not thread.is_alive()


@pytest.mark.parametrize("_attempt", range(2))
def test_enabled_fixture_accepts_413_returned_after_streaming_body(
    tmp_path: Path, _attempt: int
) -> None:
    namespace = _fixture_client_namespace()
    body_size = 65537
    response = b"HTTP/1.1 413 Request Entity Too Large\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"

    def reject_after_body(server: ssl.SSLSocket) -> None:
        received = _read_headers(server)
        server.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
        while len(received) < body_size:
            received += server.recv(body_size - len(received))
        server.sendall(response)
        server.close()

    port, certificate, private_key, thread = _tls_fixture_server(
        tmp_path, reject_after_body
    )
    try:
        assert (
            _run_oversized_request(namespace, port, certificate, private_key, body_size)
            == 413
        )
    finally:
        thread.join(timeout=1)
    assert not thread.is_alive()


@pytest.mark.parametrize("_attempt", range(2))
@pytest.mark.parametrize(
    "response",
    [b"", b"HTTP/1.1 413 Request Entity Too Large\r\nContent-Length: 2\r\n\r\nx"],
    ids=["no-response", "partial-413-body"],
)
def test_enabled_fixture_refuses_tls_truncation(
    tmp_path: Path, _attempt: int, response: bytes
) -> None:
    namespace = _fixture_client_namespace()

    def reject_and_truncate(server: ssl.SSLSocket) -> None:
        _read_headers(server)
        server.sendall(response)
        server.shutdown(socket.SHUT_WR)

    port, certificate, private_key, thread = _tls_fixture_server(
        tmp_path, reject_and_truncate
    )
    try:
        with pytest.raises(OSError, match="curl_failed"):
            _run_oversized_request(namespace, port, certificate, private_key, 65537)
    finally:
        thread.join(timeout=1)
    assert not thread.is_alive()


def test_enabled_fixture_refuses_a_non_413_tls_response(tmp_path: Path) -> None:
    namespace = _fixture_client_namespace()

    def respond_ok(server: ssl.SSLSocket) -> None:
        _read_headers(server)
        server.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        server.close()

    port, certificate, private_key, thread = _tls_fixture_server(tmp_path, respond_ok)
    try:
        with pytest.raises(ValueError, match="unexpected HTTP response status"):
            _run_oversized_request(namespace, port, certificate, private_key, 1)
    finally:
        thread.join(timeout=1)
    assert not thread.is_alive()


def test_enabled_fixture_refuses_a_silent_tls_response(tmp_path: Path) -> None:
    namespace = _fixture_client_namespace()
    release = threading.Event()

    def hold_open(server: ssl.SSLSocket) -> None:
        _read_headers(server)
        release.wait(1)

    port, certificate, private_key, thread = _tls_fixture_server(tmp_path, hold_open)
    try:
        with pytest.raises(OSError, match="curl_timeout"):
            _run_oversized_request(
                namespace, port, certificate, private_key, 1, timeout=0.05
            )
    finally:
        release.set()
        thread.join(timeout=1)
    assert not thread.is_alive()
