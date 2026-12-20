"""Published protocol-liveness evidence adapter tests."""

from __future__ import annotations

import importlib.util
import json
import os
import re
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

from jinja2.nativetypes import NativeEnvironment
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "ansible/roles/observability_control_plane"
ADAPTER = ROLE / "files/observability-protocol-liveness-adapter.py"

adapter_spec = importlib.util.spec_from_file_location(
    "observability_protocol_liveness_adapter", ADAPTER
)
adapter = importlib.util.module_from_spec(adapter_spec)
sys.modules[adapter_spec.name] = adapter
adapter_spec.loader.exec_module(adapter)


def _evidence(decision: str = "healthy", observed_at: int = 1_800_000_000) -> dict:
    return {
        "schema_version": 2,
        "evaluated_at": observed_at,
        "decision": decision,
        "candidate_policies": ["vpn-path"] if decision == "rotation_candidate" else [],
        "failed_vantages": {"vpn-path": 2},
        "monitoring_errors": [],
        "evidence": [
            {
                "sentinel": "sentinel-a",
                "policy": "vpn-path",
                "control": "ok",
                "profiles": {
                    "p0-reality": "ok",
                    "p1-xhttp": "blocked",
                    "p2-hysteria2": "throttled",
                    "p2-amneziawg": "error",
                },
                "observed_at": observed_at,
                "endpoint_variants": {
                    "p0-reality": [
                        {"variant": 1, "verdict": "blocked"},
                        {"variant": 2, "verdict": "ok"},
                    ]
                },
            }
        ],
    }


def _run(
    tmp_path: Path, document: dict, *, now: int = 1_800_000_010, state: Path | None = None
) -> subprocess.CompletedProcess[str]:
    evidence = tmp_path / "last-evidence.json"
    output = tmp_path / "protocol-liveness.prom"
    evidence.write_text(json.dumps(document), encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(ADAPTER),
            "--evidence",
            str(evidence),
            "--output",
            str(output),
            *(["--state", str(state)] if state is not None else []),
            "--now",
            str(now),
            "--stale-after",
            "120",
            "--max-future",
            "30",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.parametrize(
    "decision",
    ["healthy", "degraded", "unknown", "rotation_candidate"],
)
def test_adapter_exports_every_canonical_decision_without_recomputing_it(
    tmp_path: Path, decision: str
) -> None:
    result = _run(tmp_path, _evidence(decision))

    assert result.returncode == 0, result.stderr
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    assert (
        f'role="liveness-decision-{decision.replace("_", "-")}",state="fresh"'
        in metrics
    )
    assert (
        'node="vpn-path",role="liveness-rotation-candidate",state="fresh"' in metrics
    ) is (decision == "rotation_candidate")
    assert "quorum" not in metrics


def test_adapter_exports_one_hot_profile_variant_control_and_timestamp_evidence(
    tmp_path: Path,
) -> None:
    result = _run(tmp_path, _evidence())

    assert result.returncode == 0, result.stderr
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    for role in (
        "liveness-control-ok",
        "liveness-p0-reality-ok",
        "liveness-p1-xhttp-blocked",
        "liveness-p2-hysteria2-throttled",
        "liveness-p2-amneziawg-error",
        "liveness-p0-reality-variant-1-blocked",
        "liveness-p0-reality-variant-2-ok",
        "liveness-evaluated-at",
        "liveness-observed-at",
    ):
        assert f'role="{role}",state="fresh"' in metrics
    assert "1800000000" in metrics
    assert "monitoring_errors" not in metrics


@pytest.mark.parametrize("verdict", ["ok", "blocked", "stalled", "reset", "throttled", "error", "unknown"])
def test_adapter_preserves_each_canonical_profile_verdict_as_one_hot_evidence(
    tmp_path: Path, verdict: str
) -> None:
    document = _evidence()
    document["evidence"][0]["profiles"] = {"p0-reality": verdict}
    document["evidence"][0]["endpoint_variants"] = {}
    document["monitoring_errors"] = ["private-token-marker"]

    result = _run(tmp_path, document)

    assert result.returncode == 0, result.stderr
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    assert f'role="liveness-p0-reality-{verdict}",state="fresh"' in metrics
    assert "private-token-marker" not in metrics


@pytest.mark.parametrize(
    ("now", "expected"),
    [(1_800_000_121, "stale"), (1_799_999_969, "future")],
)
def test_adapter_fails_closed_for_stale_or_future_published_evidence(
    tmp_path: Path, now: int, expected: str
) -> None:
    result = _run(tmp_path, _evidence(), now=now)

    assert result.returncode == 2
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    assert f'role="liveness-published-evidence",state="{expected}"' in metrics
    assert "liveness-decision-healthy" not in metrics


def test_adapter_replaces_prior_verdict_with_malformed_evidence_state(
    tmp_path: Path,
) -> None:
    output = tmp_path / "protocol-liveness.prom"
    output.write_text("stale success\n", encoding="utf-8")
    invalid = _evidence()
    invalid["evidence"][0]["sentinel"] = "not an allowed label!"

    result = _run(tmp_path, invalid)

    assert result.returncode == 2
    assert 'role="liveness-published-evidence",state="malformed"' in output.read_text(
        encoding="utf-8"
    )
    assert "stale success" not in output.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "field", ["decision", "candidate", "control", "profile", "variant"]
)
@pytest.mark.parametrize(
    "nested", [{"private": "synthetic-private-marker"}, ["synthetic-private-marker"]]
)
def test_nested_non_scalar_evidence_replaces_last_good_metrics(tmp_path, field, nested):
    assert _run(tmp_path, _evidence()).returncode == 0
    output = tmp_path / "protocol-liveness.prom"
    assert "liveness-decision-healthy" in output.read_text()
    invalid = _evidence()
    if field == "decision":
        invalid["decision"] = nested
    elif field == "candidate":
        invalid["candidate_policies"] = [nested]
    elif field == "control":
        invalid["evidence"][0]["control"] = nested
    elif field == "profile":
        invalid["evidence"][0]["profiles"]["p0-reality"] = nested
    else:
        invalid["evidence"][0]["endpoint_variants"]["p0-reality"][0]["verdict"] = nested
    result = _run(tmp_path, invalid)
    assert result.returncode == 2
    metrics = output.read_text()
    assert 'liveness-published-evidence",state="malformed"' in metrics
    assert "liveness-decision-healthy" not in metrics
    assert "synthetic-private-marker" not in metrics + result.stdout + result.stderr
    assert "Traceback" not in result.stderr


def test_adapter_refuses_symlinked_published_evidence(tmp_path: Path) -> None:
    target = tmp_path / "published.json"
    target.write_text(json.dumps(_evidence()), encoding="utf-8")
    evidence = tmp_path / "last-evidence.json"
    evidence.symlink_to(target)
    output = tmp_path / "protocol-liveness.prom"

    result = subprocess.run(
        [
            sys.executable,
            str(ADAPTER),
            "--evidence",
            str(evidence),
            "--output",
            str(output),
            "--now",
            "1800000010",
            "--stale-after",
            "120",
            "--max-future",
            "30",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 2
    assert 'role="liveness-published-evidence",state="malformed"' in output.read_text(
        encoding="utf-8"
    )


def test_adapter_refuses_duplicate_sentinel_series_before_metric_publication(
    tmp_path: Path,
) -> None:
    document = _evidence()
    duplicate = dict(document["evidence"][0])
    duplicate["profiles"] = {"p2-amneziawg": "ok"}
    document["evidence"].append(duplicate)

    result = _run(tmp_path, document)

    assert result.returncode == 2
    assert 'role="liveness-published-evidence",state="malformed"' in (
        tmp_path / "protocol-liveness.prom"
    ).read_text(encoding="utf-8")


def test_adapter_sets_collector_mode_before_atomic_publication(
    tmp_path: Path, monkeypatch
) -> None:
    output = tmp_path / "protocol-liveness.prom"
    published_modes: list[int] = []
    replace = adapter.os.replace

    def observe_publication(source: Path, destination: Path) -> None:
        published_modes.append(stat.S_IMODE(source.stat().st_mode))
        replace(source, destination)

    monkeypatch.setattr(adapter.os, "replace", observe_publication)

    adapter._atomic_write(output, b"metric 1\n")
    assert published_modes == [0o640]
    assert stat.S_IMODE(output.stat().st_mode) == 0o640


def test_adapter_template_consumes_only_published_evidence() -> None:
    service = (
        ROLE / "templates/observability-protocol-liveness-adapter.service.j2"
    ).read_text()
    assert "observability-protocol-liveness-adapter.py" in service
    assert "--evidence" in service
    assert "protocol-liveness.py" not in service
    assert "vpn-protocol-liveness" not in service


@pytest.mark.native_runtime
def test_adapter_accepts_shared_textfile_directory_and_publishes_collector_readable_output(
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> None:
    if os.geteuid() == 0:
        shared = Path(
            tempfile.mkdtemp(prefix="protocol-liveness-textfile-", dir="/tmp")
        )
        request.addfinalizer(lambda: shutil.rmtree(shared))
    else:
        shared = tmp_path / "textfile"
        shared.mkdir()
    shared.chmod(0o3775)
    evidence = tmp_path / "last-evidence.json"
    evidence.write_text(json.dumps(_evidence()), encoding="utf-8")
    output = shared / "protocol-liveness.prom"

    result = subprocess.run(
        [
            sys.executable,
            str(ADAPTER),
            "--evidence",
            str(evidence),
            "--output",
            str(output),
            "--now",
            "1800000010",
            "--stale-after",
            "120",
            "--max-future",
            "30",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    output_stat = output.stat()
    assert stat.S_IMODE(output_stat.st_mode) == 0o640
    assert output_stat.st_gid == shared.stat().st_gid
    assert output_stat.st_mode & stat.S_IRGRP
    reader_uid = 65534 if output_stat.st_uid != 65534 else 65533
    reader_gid = 65534 if output_stat.st_gid != 65534 else 65533
    assert reader_uid != output_stat.st_uid
    reader = (
        "import os,sys; "
        "group=int(sys.argv[2]); uid=int(sys.argv[3]); gid=int(sys.argv[4]); "
        "\ntry: os.setgroups([group]); os.setgid(gid); os.setuid(uid)"
        "\nexcept PermissionError: "
        "print('capability-unavailable', file=sys.stderr); sys.exit(77)"
        "\nassert os.geteuid() != int(sys.argv[5])"
        "\nassert os.getegid() != group and group in os.getgroups()"
        "\nopen(sys.argv[1]).read()"
    )
    read_result = subprocess.run(
        [
            sys.executable,
            "-c",
            reader,
            str(output),
            str(output_stat.st_gid),
            str(reader_uid),
            str(reader_gid),
            str(output_stat.st_uid),
        ],
        capture_output=True,
        text=True,
    )
    assert read_result.returncode == 0, read_result.stderr


def test_role_wires_the_adapter_only_when_the_explicit_opt_in_is_enabled() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    protocol = defaults["observability_control_plane"]["protocol_liveness"]
    assert protocol["enabled"] is False
    assert (
        protocol["evidence_path"]
        == protocol["evidence_directory"] + "/last-evidence.json"
    )
    assert (
        protocol["output_path"]
        == protocol["output_directory"] + "/protocol-liveness.prom"
    )

    def task_tree(items):
        for task in items:
            yield task
            for section in ("block", "rescue", "always"):
                yield from task_tree(task.get(section, []))

    enable = list(task_tree(yaml.safe_load((ROLE / "tasks/enable.yml").read_text())))
    install = next(
        task for task in enable if task["name"] == "Install protocol-liveness adapter"
    )
    timer = next(
        task
        for task in enable
        if task["name"] == "Enable protocol-liveness adapter timer"
    )
    assert (
        install["when"]
        == "observability_control_plane.protocol_liveness.enabled | bool"
    )
    assert timer["ansible.builtin.systemd_service"]["enabled"] is True
    assert timer["ansible.builtin.systemd_service"]["state"] == "started"

    disable = yaml.safe_load((ROLE / "tasks/disable.yml").read_text())
    stop = next(
        task
        for task in disable
        if task["name"]
        == "Stop and disable collector adapter timers and in-flight services"
    )
    assert "failed_when" not in stop
    assert "item.stat.exists" in stop["when"]
    inspected = next(
        task
        for task in disable
        if task["name"] == "Inspect owned adapter units before disable"
    )
    assert "observability-protocol-liveness-adapter.timer" in inspected["loop"]
    assert "observability-protocol-liveness-adapter.service" in inspected["loop"]
    removal = next(
        task
        for task in disable
        if task["name"] == "Remove protocol-liveness adapter owned surfaces"
    )
    assert (
        "/usr/local/libexec/observability-protocol-liveness-adapter.py"
        in removal["loop"]
    )
    assert (
        "{{ observability_control_plane.protocol_liveness.output_path }}"
        in removal["loop"]
    )
    assert all("evidence" not in path for path in removal["loop"])
    assert (
        "Remove disabled protocol-liveness adapter artifacts"
        in (ROLE / "tasks/enable.yml").read_text()
    )


def test_enabled_molecule_proves_distinct_supplementary_group_read_access() -> None:
    prepare = yaml.safe_load((ROLE / "molecule/enabled/prepare.yml").read_text())
    prepare_tasks = prepare[0]["tasks"]
    textfile_group = next(
        task
        for task in prepare_tasks
        if task["name"] == "Create the observability textfile collector group"
    )
    assert textfile_group["ansible.builtin.group"]["name"] == "observability-textfile"
    textfile_directories = next(
        task
        for task in prepare_tasks
        if task["name"]
        == "Create canonical protocol-liveness publisher and textfile paths"
    )
    textfile_item = next(
        item
        for item in textfile_directories["loop"]
        if item["path"] == "/var/lib/node_exporter/textfile"
    )
    node_exporter_parent = next(
        item
        for item in textfile_directories["loop"]
        if item["path"] == "/var/lib/node_exporter"
    )
    assert node_exporter_parent == {
        "path": "/var/lib/node_exporter",
        "group": "root",
        "mode": "0755",
    }
    assert textfile_item == {
        "path": "/var/lib/node_exporter/textfile",
        "group": "observability-textfile",
        "mode": "3775",
    }
    paths = [item["path"] for item in textfile_directories["loop"]]
    assert paths.index("/var/lib/node_exporter") < paths.index(
        "/var/lib/node_exporter/textfile"
    )

    side_effect = yaml.safe_load(
        (ROLE / "molecule/enabled/side_effect.yml").read_text()
    )
    tasks = side_effect[0]["pre_tasks"]
    names = {task["name"] for task in tasks}
    assert {
        "Create a distinct observability textfile reader identity",
        "Require a distinct primary group and the textfile supplementary group",
        "Require collector-only group readability on generated textfiles",
        "Read generated observability textfiles through only the supplementary group",
    }.issubset(names)

    reader = next(
        task
        for task in tasks
        if task["name"]
        == "Read generated observability textfiles through only the supplementary group"
    )
    identity = next(
        task
        for task in tasks
        if task["name"] == "Create a distinct observability textfile reader identity"
    )
    assert identity["ansible.builtin.user"]["group"] == "observability-molecule-reader"
    assert identity["ansible.builtin.user"]["groups"] == ["observability-textfile"]
    assert identity["ansible.builtin.user"]["append"] is False
    command = reader["ansible.builtin.command"]
    assert reader["become"] is True
    assert reader["become_user"] == "observability-molecule-reader"
    assert command["argv"] == [
        "/usr/bin/cat",
        "/var/lib/node_exporter/textfile/observability-expected-targets.prom",
        "/var/lib/node_exporter/textfile/protocol-liveness.prom",
    ]
    assert reader["changed_when"] is False
    assert "ignore_errors" not in reader
    assert "failed_when" not in reader


def test_enabled_and_disabled_molecule_scenarios_prove_adapter_lifecycle() -> None:
    fixture_contract = yaml.safe_load(
        (ROLE / "molecule/enabled/tasks/fixture-contract.yml").read_text()
    )
    config = fixture_contract[-1]["ansible.builtin.set_fact"][
        "observability_control_plane"
    ]
    assert config["protocol_liveness"]["enabled"] is True
    enabled_verify = (ROLE / "molecule/enabled/verify.yml").read_text()
    assert "observability-protocol-liveness-adapter.timer" in enabled_verify
    assert "protocol-liveness.prom" in enabled_verify
    verify_tasks = yaml.safe_load(enabled_verify)[0]["tasks"]
    names = [task["name"] for task in verify_tasks]
    run_index = names.index(
        "Run protocol-liveness adapter once against canonical evidence"
    )
    clock, publication = verify_tasks[run_index - 2 : run_index]
    assert clock["ansible.builtin.command"]["argv"] == ["date", "+%s"]
    assert clock["changed_when"] is False
    copy = publication["ansible.builtin.copy"]
    assert copy["dest"] == config["protocol_liveness"]["evidence_path"]
    assert (copy["owner"], copy["group"], copy["mode"]) == ("root", "root", "0600")
    environment = NativeEnvironment(autoescape=True)
    environment.filters["to_json"] = json.dumps
    now = 1_800_000_187
    document = environment.from_string(copy["content"]).render(
        ansible_facts={"date_time": {"epoch": str(now - 187)}},
        **{clock["register"]: {"stdout": str(now)}},
    )
    assert document["evaluated_at"] == now
    bounds = {
        "now": now,
        "stale_after": config["protocol_liveness"]["stale_after_seconds"],
        "max_future": config["protocol_liveness"]["max_future_seconds"],
    }
    assert b'state="fresh"' in adapter.render(document, **bounds)
    document["evaluated_at"] -= 187
    with pytest.raises(adapter.AdapterError, match="stale evidence"):
        adapter.render(document, **bounds)

    disabled_verify = (ROLE / "molecule/default/verify.yml").read_text()
    assert "observability-protocol-liveness-adapter.service" in disabled_verify
    assert "protocol-liveness.prom" in disabled_verify


def _probe_evidence(observed_at: int = 1_800_000_000) -> dict:
    document = _evidence(observed_at=observed_at)
    document["evidence"][0]["profiles"] = {
        "p0-reality": "ok",
        "p1-xhttp": "throttled",
        "p2-hysteria2": "ok",
        "p2-amneziawg": "error",
    }
    document["evidence"][0]["profile_durations_ms"] = {
        "p0-reality": 40,
        "p1-xhttp": 3000,
        "p2-hysteria2": 700,
        "p2-amneziawg": 15000,
    }
    return document


def _samples(metrics: str, family: str) -> dict[str, str]:
    return {
        line.split(" ")[0]: line.split(" ")[1]
        for line in metrics.splitlines()
        if line.startswith(family + "{")
    }


def test_probe_success_uses_protocol_node_and_vantage_labels_only(tmp_path: Path) -> None:
    result = _run(tmp_path, _probe_evidence(), state=tmp_path / "state.json")

    assert result.returncode == 0, result.stderr
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    assert _samples(metrics, "vpn_protocol_probe_success") == {
        'vpn_protocol_probe_success{node="vpn-path",protocol="vless-reality",vantage="sentinel-a"}': "1",
        'vpn_protocol_probe_success{node="vpn-path",protocol="xhttp",vantage="sentinel-a"}': "1",
        'vpn_protocol_probe_success{node="vpn-path",protocol="hysteria2",vantage="sentinel-a"}': "1",
        'vpn_protocol_probe_success{node="vpn-path",protocol="amneziawg",vantage="sentinel-a"}': "0",
    }
    assert "# TYPE vpn_protocol_probe_duration_seconds histogram" in metrics


def test_stale_probe_is_unknown_and_leaves_other_vantages_unaffected(tmp_path: Path) -> None:
    document = _probe_evidence(observed_at=1_800_000_000)
    stopped = json.loads(json.dumps(document["evidence"][0]))
    stopped["sentinel"] = "sentinel-b"
    stopped["observed_at"] = 1_800_000_000 - 250
    document["evidence"].append(stopped)

    result = _run(tmp_path, document)

    assert result.returncode == 0, result.stderr
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    success = _samples(metrics, "vpn_protocol_probe_success")
    assert len(success) == 4
    assert all('vantage="sentinel-a"' in series for series in success)
    observed = _samples(metrics, "vpn_protocol_probe_observed_timestamp_seconds")
    assert observed[
        'vpn_protocol_probe_observed_timestamp_seconds{node="vpn-path",protocol="xhttp",vantage="sentinel-b"}'
    ] == str(1_800_000_000 - 250)


def test_unknown_verdict_publishes_no_success_value(tmp_path: Path) -> None:
    document = _probe_evidence()
    document["evidence"][0]["profiles"]["p2-hysteria2"] = "unknown"

    assert _run(tmp_path, document).returncode == 0
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    assert not any(
        'protocol="hysteria2"' in series
        for series in _samples(metrics, "vpn_protocol_probe_success")
    )


@pytest.mark.parametrize(
    ("second_probe", "expected_deadline"),
    [
        ("ok", "1800000110"),
        ("blocked", "0"),
        ("missing", "0"),
        ("stale", "0"),
        ("unknown", "0"),
    ],
)
def test_probe_completeness_requires_every_configured_probe(
    tmp_path: Path, second_probe: str, expected_deadline: str,
) -> None:
    document = _probe_evidence()
    document["expected_probes"] = {
        "sentinel-a": {"policy": "vpn-path", "profiles": ["p1-xhttp"]},
        "sentinel-b": {"policy": "vpn-path", "profiles": ["p1-xhttp"]},
    }
    if second_probe != "missing":
        document["evidence"].append({
            "sentinel": "sentinel-b",
            "policy": "vpn-path",
            "control": "ok",
            "profiles": {"p1-xhttp": "ok" if second_probe == "stale" else second_probe},
            "observed_at": 1_799_999_800 if second_probe == "stale" else 1_799_999_990,
        })

    assert _run(tmp_path, document).returncode == 0
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    assert _samples(metrics, "vpn_protocol_probe_complete_until_seconds") == {
        'vpn_protocol_probe_complete_until_seconds{node="protocol-liveness",protocol="xhttp"}': expected_deadline,
    }


def test_latency_histogram_is_cumulative_and_counts_each_observation_once(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    labels = 'node="vpn-path",protocol="xhttp",vantage="sentinel-a"'
    assert _run(tmp_path, _probe_evidence(1_800_000_000), state=state, now=1_800_000_010).returncode == 0
    assert _run(tmp_path, _probe_evidence(1_800_000_000), state=state, now=1_800_000_020).returncode == 0
    second = _probe_evidence(1_800_000_120)
    second["evidence"][0]["profile_durations_ms"]["p1-xhttp"] = 80
    assert _run(tmp_path, second, state=state, now=1_800_000_130).returncode == 0

    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    buckets = _samples(metrics, "vpn_protocol_probe_duration_seconds_bucket")
    assert buckets[f'vpn_protocol_probe_duration_seconds_bucket{{{labels},le="0.05"}}'] == "0"
    assert buckets[f'vpn_protocol_probe_duration_seconds_bucket{{{labels},le="0.1"}}'] == "1"
    assert buckets[f'vpn_protocol_probe_duration_seconds_bucket{{{labels},le="2.5"}}'] == "1"
    assert buckets[f'vpn_protocol_probe_duration_seconds_bucket{{{labels},le="5.0"}}'] == "2"
    assert buckets[f'vpn_protocol_probe_duration_seconds_bucket{{{labels},le="+Inf"}}'] == "2"
    assert _samples(metrics, "vpn_protocol_probe_duration_seconds_count")[
        f"vpn_protocol_probe_duration_seconds_count{{{labels}}}"
    ] == "2"
    assert _samples(metrics, "vpn_protocol_probe_duration_seconds_sum")[
        f"vpn_protocol_probe_duration_seconds_sum{{{labels}}}"
    ] == "3.08"
    amneziawg = 'node="vpn-path",protocol="amneziawg",vantage="sentinel-a"'
    assert _samples(metrics, "vpn_protocol_probe_duration_seconds_count")[
        f"vpn_protocol_probe_duration_seconds_count{{{amneziawg}}}"
    ] == "0"


def test_malformed_histogram_state_restarts_counts_from_zero(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"xhttp|vpn-path|sentinel-a": {"bins": "forged"}}))
    state.chmod(0o600)

    assert _run(tmp_path, _probe_evidence(), state=state).returncode == 0
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    assert _samples(metrics, "vpn_protocol_probe_duration_seconds_count")[
        'vpn_protocol_probe_duration_seconds_count{node="vpn-path",protocol="xhttp",vantage="sentinel-a"}'
    ] == "1"
    assert "forged" not in state.read_text()


def test_invalid_probe_duration_replaces_metrics_with_malformed_state(tmp_path: Path) -> None:
    document = _probe_evidence()
    document["evidence"][0]["profile_durations_ms"]["p0-reality"] = "40"

    assert _run(tmp_path, document).returncode == 2
    metrics = (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8")
    assert 'state="malformed"' in metrics
    assert "vpn_protocol_probe_success" not in metrics


def test_probe_metric_families_are_declared_in_canonical_manifest(tmp_path: Path) -> None:
    document = _probe_evidence()
    document["expected_probes"] = {
        "sentinel-a": {"policy": "vpn-path", "profiles": ["p1-xhttp"]},
    }
    assert _run(tmp_path, document, state=tmp_path / "state.json").returncode == 0
    manifest = json.loads(
        (ROOT / "contract/observability-metric-manifest.example.json").read_text(encoding="utf-8")
    )
    declared = {family["name"]: family for family in manifest["families"]}
    for line in (tmp_path / "protocol-liveness.prom").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        name = line.split("{", 1)[0].split(" ", 1)[0]
        family = re.sub(r"_(bucket|sum|count)$", "", name) if name.startswith("vpn_protocol_probe_duration") else name
        assert family in declared, name
        labels = set(re.findall(r'([a-z_]+)="', line)) - {"le"}
        assert labels == set(declared[family]["labels"]), line


@pytest.mark.parametrize("age", [-1, 0, 119, 120, 121])
def test_every_probe_metric_uses_the_same_observation_window(age):
    now = 1_800_000_000
    document = _probe_evidence(now)
    document["evidence"][0]["observed_at"] = now - age
    document["expected_probes"] = {"sentinel-a": {"policy": "vpn-path", "profiles": ["p0-reality"]}}
    metrics = adapter.render(document, now=now, stale_after=120, max_future=30).decode()
    fresh = 0 <= age < 120
    assert bool(_samples(metrics, "vpn_protocol_probe_success")) == fresh
    assert list(_samples(metrics, "vpn_protocol_probe_complete_until_seconds").values()) == [
        str(now - age + 120 if fresh else 0)
    ]
    assert ('node="sentinel-a"' in metrics) == fresh
    counts = _samples(metrics, "vpn_protocol_probe_duration_seconds_count")
    assert any(int(n) > 0 for n in counts.values()) == fresh
