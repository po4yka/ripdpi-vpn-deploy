"""Aggregate-only stalled established TCP connection exporter."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPORTER = ROOT / "ansible/roles/monitoring/files/tcp-stall-exporter.py"
MANIFEST = ROOT / "contract/observability-metric-manifest.example.json"

# One socket per line, as printed by `ss -H -t -i -n -O state established`.
SS_FIXTURE = """\
0      0      10.0.0.5:443   198.51.100.7:50001 cubic rto:204 rtt:20/5 unacked:3 lastsnd:90000 lastrcv:90000 lastack:90000
0      0      10.0.0.5:443   198.51.100.8:50002 cubic rto:204 unacked:3 lastsnd:200 lastrcv:200 lastack:200
0      4096   10.0.0.5:443   198.51.100.9:50003 cubic rto:204 lastsnd:70000 lastrcv:70000 lastack:70000
0      4096   10.0.0.5:443   198.51.100.10:50004 cubic rto:204 lastsnd:100 lastrcv:100 lastack:100
2048   0      [::ffff:10.0.0.5]:8443   [::ffff:198.51.100.11]:50005 cubic rto:204 lastsnd:61000 lastrcv:61000 lastack:61000
0      0      10.0.0.5:8443  198.51.100.12:50006 cubic rto:204 lastsnd:900000 lastrcv:900000 lastack:900000
0      0      10.0.0.5:22    198.51.100.13:50007 cubic rto:204 unacked:5 lastsnd:900000 lastrcv:900000 lastack:900000
"""


def _run(tmp_path: Path, ss_output: str, *extra: str) -> tuple[subprocess.CompletedProcess[str], str]:
    stub = tmp_path / "ss"
    (tmp_path / "ss.out").write_text(ss_output, encoding="utf-8")
    stub.write_text(
        "#!/bin/sh\n"
        '[ "$*" = "-H -t -i -n -O state established" ] || exit 64\n'
        f'cat "{tmp_path / "ss.out"}"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    out = tmp_path / "vpn_tcp_stall.prom"
    result = subprocess.run(
        [sys.executable, str(EXPORTER), "--ss-bin", str(stub), "--stall-seconds", "60",
         "--listener", "p0=443", "--listener", "p1=8443", "--output", str(out), *extra],
        capture_output=True, text=True, timeout=10,
    )
    return result, out.read_text(encoding="utf-8") if out.exists() else ""


def _samples(text: str) -> dict[str, str]:
    return dict(line.split(" ", 1) for line in text.splitlines() if line and not line.startswith("#"))


def test_counts_only_stalled_flows_on_listener_ports_without_peer_identity(tmp_path: Path) -> None:
    result, metrics = _run(tmp_path, SS_FIXTURE)

    assert result.returncode == 0, result.stderr
    samples = _samples(metrics)
    assert samples['vpn_tcp_stalled_connections{protocol="p0",state="unacked"}'] == "1"
    assert samples['vpn_tcp_stalled_connections{protocol="p0",state="unsent"}'] == "1"
    assert samples['vpn_tcp_stalled_connections{protocol="p0",state="unread"}'] == "0"
    assert samples['vpn_tcp_stalled_connections{protocol="p1",state="unread"}'] == "1"
    assert samples['vpn_tcp_stalled_connections{protocol="p1",state="unacked"}'] == "0"
    assert samples["vpn_tcp_stall_collection_success"] == "1"
    assert "198.51.100" not in metrics and "5000" not in metrics


def test_series_match_the_declared_manifest_labels(tmp_path: Path) -> None:
    _, metrics = _run(tmp_path, SS_FIXTURE)
    families = {f["name"]: f for f in json.loads(MANIFEST.read_text(encoding="utf-8"))["families"]}
    for series in _samples(metrics):
        name = series.split("{", 1)[0]
        assert set(re.findall(r'([a-z_]+)="', series)) == set(families[name]["labels"])
    assert len([s for s in _samples(metrics) if s.startswith("vpn_tcp_stalled")]) <= families["vpn_tcp_stalled_connections"]["max_series"]


def test_unparseable_ss_output_publishes_failure_metric(tmp_path: Path) -> None:
    result, metrics = _run(tmp_path, "garbage\n")

    assert result.returncode == 1
    assert _samples(metrics)["vpn_tcp_stall_collection_success"] == "0"
    assert "vpn_tcp_stalled_connections" not in metrics


def test_port_assigned_to_two_protocols_publishes_failure_metric(tmp_path: Path) -> None:
    result, metrics = _run(tmp_path, "", "--listener", "p2=443")

    assert result.returncode == 1
    assert _samples(metrics)["vpn_tcp_stall_collection_success"] == "0"


def test_unacked_data_just_sent_on_an_idle_tunnel_is_not_stalled(tmp_path: Path) -> None:
    line = "0 0 10.0.0.5:443 198.51.100.7:50001 cubic unacked:3 lastsnd:20 lastrcv:90000 lastack:90000\n"
    result, metrics = _run(tmp_path, line)

    assert result.returncode == 0, result.stderr
    assert _samples(metrics)['vpn_tcp_stalled_connections{protocol="p0",state="unacked"}'] == "0"


def test_a_second_port_of_one_protocol_is_counted(tmp_path: Path) -> None:
    line = "0 4096 10.0.0.5:8444 198.51.100.7:50001 cubic lastsnd:70000 lastrcv:70000 lastack:70000\n"
    result, metrics = _run(tmp_path, line, "--listener", "p0=8444")

    assert result.returncode == 0, result.stderr
    assert _samples(metrics)['vpn_tcp_stalled_connections{protocol="p0",state="unsent"}'] == "1"
