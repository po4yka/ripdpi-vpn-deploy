"""Contract checks for the observability agent sender role."""

from __future__ import annotations

import builtins
import contextlib
import io
import json
import re
from pathlib import Path
from types import SimpleNamespace

from jinja2 import Environment, StrictUndefined
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "ansible" / "roles" / "observability_agent"


def _readiness_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "agent_readiness", ROLE / "files/observability-agent-readiness.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("owned", [True, False])
def test_readiness_requires_socket_held_by_exact_managed_executable(tmp_path, owned):
    module = _readiness_module()
    module.PROC = tmp_path / "proc"
    module.BIN = tmp_path / "bin"
    module.BIN.mkdir()
    binary = module.BIN / "vmagent-observability-agent"
    binary.write_text("fixture executable inode, not a runtime proof")
    process = module.PROC / "123"
    (process / "fd").mkdir(parents=True)
    (process / "net").mkdir()
    (process / "exe").symlink_to(binary)
    (process / "fd/5").symlink_to("socket:[12345]" if owned else "socket:[99999]")
    (process / "net/tcp").write_text(
        "header\n 0: 0100007F:4A92 00000000:0000 0A 0:0 0:0 0 0 0 12345\n"
    )
    if owned:
        module.owns_listener(123, "vmagent", 19090)
        binary.unlink()
        binary.write_text("replacement inode")
        # exe is normally a kernel-backed symlink retaining the running inode.
        wrong_binary = tmp_path / "wrong-runtime"
        wrong_binary.write_text("different executable")
        (process / "exe").unlink()
        (process / "exe").symlink_to(wrong_binary)
        with pytest.raises(ValueError, match="executable_mismatch"):
            module.owns_listener(123, "vmagent", 19090)
    else:
        with pytest.raises(ValueError, match="does_not_own_listener"):
            module.owns_listener(123, "vmagent", 19090)


@pytest.mark.parametrize("runtime", ["vmagent", "prometheus"])
@pytest.mark.parametrize("changed", [False, True])
def test_readiness_checks_stable_identity_around_proxy_free_http(
    monkeypatch, runtime, changed
):
    module = _readiness_module()
    identities = iter([(123, "456"), (123, "457" if changed else "456")])
    monkeypatch.setattr(module, "identity", lambda: next(identities))
    checked = []
    monkeypatch.setattr(module, "owns_listener", lambda *args: checked.append(args))

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

    class Opener:
        def open(self, url, timeout):
            endpoint = "/ready" if runtime == "vmagent" else "/-/ready"
            assert url == f"http://127.0.0.1:19090{endpoint}"
            assert timeout == 2
            return Response()

    def opener(handler):
        assert handler.proxies == {}
        return Opener()

    monkeypatch.setattr(module.urllib.request, "build_opener", opener)
    if changed:
        with pytest.raises(ValueError, match="changed_during_readiness"):
            module.ready("127.0.0.1:19090", runtime)
    else:
        module.ready("127.0.0.1:19090", runtime)
        assert checked == [(123, runtime, 19090)] * 2


@pytest.mark.parametrize(
    "listener", ["0.0.0.0:19090", "127.0.0.1:0", "127.0.0.1:65536"]
)
def test_readiness_rejects_non_loopback_or_invalid_listener(listener):
    with pytest.raises(ValueError):
        _readiness_module().ready(listener, "vmagent")


@pytest.mark.parametrize(
    "runtime,listener,active,unit_present,expected",
    [
        ("vmagent", "127.0.0.1:19093", 0, True, True),
        ("prometheus", "127.0.0.1:19094", 0, True, True),
        ("vmagent", "127.0.0.1:19095", 3, True, False),
        ("vmagent", "127.0.0.1:19096", 0, False, False),
    ],
)
def test_exact_runtime_and_listener_rollback_predicate(
    tmp_path, runtime, listener, active, unit_present, expected
):
    import base64
    import subprocess

    def flatten(tasks):
        for task in tasks:
            yield task
            for key in ("block", "rescue", "always"):
                yield from flatten(task.get(key, []))

    tasks = {
        task.get("name"): task
        for task in flatten(yaml.safe_load((ROLE / "tasks/main.yml").read_text()))
    }
    selected = [
        dict(tasks[name])
        for name in [
            "Identify the exact captured runtime for rollback readiness only",
            "Refuse an unrecognized captured sender runtime",
            "Require coherent previously active runtime for live rollback",
        ]
    ]
    flag = "-httpListenAddr=" if runtime == "vmagent" else "--web.listen-address="
    unit = f"ExecStart=/usr/local/bin/{runtime}-observability-agent \\\n  {flag}{listener} \\\n  -other=value\n"
    selected.append(
        {
            "ansible.builtin.assert": {
                "that": [
                    "_observability_agent_can_restore_runtime == expected_restore",
                    "not previous_unit_present or _observability_agent_previous_listeners == [expected_listener]",
                    "not previous_unit_present or _observability_agent_previous_runtimes == [expected_runtime]",
                    "_observability_agent_previous_ready_path == expected_ready_path",
                ]
            }
        }
    )
    play = tmp_path / "rollback.yml"
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "gather_facts": False,
                    "vars": {
                        "_observability_agent_previous_unit": {
                            "stat": {"exists": unit_present}
                        },
                        "_observability_agent_previous_unit_bytes": {
                            "content": base64.b64encode(unit.encode()).decode()
                        },
                        "_observability_agent_previous_generation": {
                            "stat": {"islnk": True}
                        },
                        "_observability_agent_service_active": {"rc": active},
                        "previous_unit_present": unit_present,
                        "expected_restore": expected,
                        "expected_listener": listener,
                        "expected_runtime": runtime,
                        "expected_ready_path": (
                            "/-/ready"
                            if runtime == "prometheus" and unit_present
                            else "/ready"
                        ),
                    },
                    "tasks": selected,
                }
            ]
        )
    )
    result = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", "-c", "local", str(play)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _run_embedded_verification_script(
    script: str,
    *,
    metrics: str,
    receiver_rows: list[dict[str, str]],
    args: list[str],
) -> tuple[int, dict[str, int | float]]:
    class Response:
        def read(self) -> bytes:
            import pathlib

            assert pathlib.Path is Path
            return metrics.encode("utf-8")

    class ReceiverLog:
        def exists(self) -> bool:
            return bool(receiver_rows)

        def read_text(self) -> str:
            return "\n".join(json.dumps(row) for row in receiver_rows)

    fixture_modules = {
        "sys": SimpleNamespace(argv=["verification-script", *args]),
        "pathlib": SimpleNamespace(Path=lambda _path: ReceiverLog()),
        "urllib.request": SimpleNamespace(
            request=SimpleNamespace(urlopen=lambda *_args, **_kwargs: Response())
        ),
    }

    def fixture_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and name in fixture_modules:
            return fixture_modules[name]
        return builtins.__import__(name, globals, locals, fromlist, level)

    # Only this execution sees the fixtures; never mutate shared stdlib modules.
    namespace = {
        "__name__": "__main__",
        "__builtins__": {**vars(builtins), "__import__": fixture_import},
    }
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout), pytest.raises(SystemExit) as result:
        exec(script, namespace)
    return_code = int(result.value.code)

    return return_code, json.loads(stdout.getvalue())


def test_private_credentials_do_not_depend_on_system_credstore_traversal() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())

    assert defaults["observability_agent"]["credential_dir"] == (
        "/etc/observability-agent/credentials"
    )
    assert (
        defaults["observability_agent"]["install_root"] == "/opt/observability-vmagent"
    )
    tasks = (ROLE / "tasks/main.yml").read_text()
    assert "^/opt/observability-vmagent(?:-[a-z0-9-]+)?$" in tasks
    assert "^/opt/observability-agent(?:-[a-z0-9-]+)?$" not in tasks
    assert (
        tasks.index("Refuse implicit retained queue migration before host mutation")
        < tasks.index("Install pinned observability agent through runtime-release")
        < tasks.index(
            "Recheck queue capacity after publication before touching active units"
        )
        < tasks.index("Inspect prior sender unit before candidate publication")
        < tasks.index("Publish and accept the sender generation with retained queue compensation")
    )


def test_required_systemd_allowlist_matches_control_plane_policy() -> None:
    group_vars = yaml.safe_load((ROOT / "ansible/group_vars/all.yml").read_text())
    required = group_vars["observability_alert_policy"]["required_systemd_units"]
    assert required == sorted(set(required))
    assert (
        "observability_alert_policy.required_systemd_units"
        in (ROLE / "templates/prometheus.yml.j2").read_text()
    )
    assert (
        "{% set policy = observability_alert_policy -%}"
        in (
            ROOT
            / "ansible/roles/observability_control_plane/templates/observability-alert-rules.yml.j2"
        ).read_text()
    )
    for caller in (
        ROLE / "molecule/enabled/converge.yml",
        ROOT
        / "ansible/roles/observability_control_plane/molecule/enabled/tasks/fixture-contract.yml",
    ):
        source = caller.read_text()
        assert "group_vars/all.yml" in source
        assert ").observability_alert_policy" in source
        assert "required_systemd_units:" not in source


def test_sender_is_fail_closed_and_uses_runtime_release() -> None:
    tasks = (ROLE / "tasks" / "main.yml").read_text(encoding="utf-8")

    assert "observability_agent.version" in tasks
    assert "linux_amd64_sha256" in tasks
    assert "include_role:" in tasks
    assert "name: runtime-release" in tasks
    assert "runtime_release_archive_strip_components: 0" in tasks
    assert "runtime_release_binary_name: vmagent-prod" in tasks
    assert "runtime_release_binary_name: promtool" not in tasks
    assert "- -dryRun" in tasks
    assert "-promscrape.config=" in tasks
    assert "contract/observability-metric-manifest.example.json" in tasks
    assert "Validate candidate observability configuration" in tasks
    assert (
        "not ansible_check_mode"
        not in tasks.split("Configure observability agent when feature is enabled", 1)[1].split("Assert exactly one node mTLS identity exists", 1)[0]
    )
    assert "Assert observability agent owned path boundary" in tasks
    assert "'promtool_install_root', 'wal_dir', 'wal_max_time'" in tasks


def test_sender_constructs_exact_node_bound_write_path_and_sni() -> None:
    template = (ROLE / "templates" / "prometheus.yml.j2").read_text(encoding="utf-8")
    unit = (ROLE / "templates/observability-agent.service.j2").read_text()
    assert "/remote-write/v1/nodes/{{ observability_agent.node_id }}" in unit
    assert (
        "-remoteWrite.tlsServerName={{ observability_agent.receiver_address }}" in unit
    )
    assert "-remoteWrite.tlsCertFile=%d/client.crt" in unit
    assert "-remoteWrite.tlsKeyFile=%d/client.key" in unit
    assert "-remoteWrite.tlsCAFile=%d/receiver-ca.crt" in unit
    assert "/run/credentials/observability-agent.service" not in unit
    assert "-remoteWrite.queues=1" in unit
    assert "-remoteWrite.inmemoryQueues=0" in unit
    assert "127.0.0.1:9100" in template
    assert "{{ observability_agent.web_listen }}" in template


@pytest.mark.parametrize(
    "endpoint", ["127.0.0.1:19100", "[::1]:19100", "100.64.0.8:19100"]
)
def test_sender_template_renders_node_path_without_credential_values(endpoint) -> None:
    template = (ROLE / "templates" / "prometheus.yml.j2").read_text(encoding="utf-8")
    rendered = (
        Environment(undefined=StrictUndefined, autoescape=True)
        .from_string(template)
        .render(
            monitoring_node_exporter_endpoint=endpoint,
            observability_alert_policy={
                "required_systemd_units": ["nginx.service", "xray.service"]
            },
            observability_agent={
                "scrape_interval": "60s",
                "scrape_sample_limit": 2000,
                "scrape_label_limit": 16,
                "scrape_label_name_length_limit": 64,
                "scrape_label_value_length_limit": 128,
                "environment": "prod",
                "node_id": "edge-prod",
                "web_listen": "127.0.0.1:19090",
                "receiver_origin": "https://10.23.0.2:9443",
                "receiver_address": "10.23.0.2",
            },
        )
    )

    document = yaml.safe_load(rendered)
    assert document["global"]["external_labels"] == {
        "environment": "prod",
        "node": "edge-prod",
    }
    assert set(document) == {"global", "scrape_configs"}
    assert [
        job["static_configs"][0]["targets"] for job in document["scrape_configs"][:2]
    ] == [[endpoint], [endpoint]]
    assert "remote_write" not in document
    assert "BEGIN" not in rendered


def test_service_uses_systemd_credentials_and_bounded_persistent_queue() -> None:
    unit = (ROLE / "templates" / "observability-agent.service.j2").read_text(
        encoding="utf-8"
    )

    assert "LoadCredential=client.crt:" in unit
    assert "LoadCredential=client.key:" in unit
    assert "LoadCredential=receiver-ca.crt:" in unit
    assert "LoadCredential=prometheus.yml:" in unit
    assert "WorkingDirectory=%d" in unit
    assert unit.index("WorkingDirectory=%d") < unit.index("ExecStart=")
    assert "ExecStartPre=" not in unit
    assert (
        "/generations/{{ _observability_agent_service_generation }}/prometheus.yml"
        in unit
    )
    assert "/current/" not in unit
    assert "-promscrape.config=%d/prometheus.yml" in unit
    assert "-promscrape.config=${CREDENTIALS_DIRECTORY}/prometheus.yml" not in unit
    assert (
        "-promscrape.config={{ observability_agent.credential_dir }}/current/prometheus.yml"
        not in unit
    )
    assert "config_dir }}/prometheus.yml" not in unit
    assert "/usr/local/bin/vmagent-observability-agent" in unit
    assert "prometheus-observability-agent" not in unit
    assert "--storage.agent." not in unit
    assert (
        "-remoteWrite.maxDiskUsagePerURL={{ observability_agent.queue_max_disk_bytes }}"
        in unit
    )
    assert "EnvironmentFile=" not in unit
    assert "MemoryMax=" in unit
    assert "TasksMax=" in unit
    assert "CapabilityBoundingSet=" in unit
    assert "-remoteWrite.keepDanglingQueues=true" in unit
    assert "-promscrape.config.strictParse=false" not in unit
    assert "-promscrape.noStaleMarkers" not in unit
    assert "-remoteWrite.disableOnDiskQueue" not in unit


def test_scrapes_have_explicit_sample_and_label_bounds() -> None:
    template = (ROLE / "templates" / "prometheus.yml.j2").read_text(encoding="utf-8")

    assert (
        "sample_limit: {{ observability_agent.scrape_sample_limit - 200 }}" in template
    )
    assert "sample_limit: 150" in template
    assert "sample_limit: 50" in template
    assert (
        template.count("label_limit: {{ observability_agent.scrape_label_limit }}") == 3
    )
    assert "label_name_length_limit:" not in template
    assert "label_value_length_limit:" not in template
    unit = (ROLE / "templates/observability-agent.service.j2").read_text()
    for name, bound in [
        ("maxLabelNameLen", "scrape_label_name_length_limit"),
        ("maxLabelValueLen", "scrape_label_value_length_limit"),
        ("maxLabelsPerTimeseries", "scrape_label_limit"),
    ]:
        assert "-" + name + "={{ observability_agent." + bound + " }}" in unit
    assert "promscrape.config.strictParse=false" not in unit
    assert (
        "vm_rows_ignored_total;(too_long_label_name|too_long_label_value|too_many_labels)"
        in template
    )
    assert "node_metric_name_allowlist" not in template
    assert "node_metric_label_allowlist" not in template
    assert "node_device_allowlist" not in template
    assert "node_mountpoint_allowlist" not in template
    assert "self_metric_name_allowlist" not in template
    assert "^(node_(cpu|memory|filesystem|time|boot|network|disk|filefd)_.*" in template
    assert "observability_push_.*" in template
    assert "node_load(1|5|15)" in template
    assert (
        "^(__name__|job|cpu|mode|device|fstype|mountpoint|node|role|state|kind|protocol|vantage|le|failure_stage|stall_direction|stall_end_mode|stall_bytes_bucket|network|country|server_ref)$"
        in template
    )
    assert 'node: "{{ observability_agent.node_id }}"' in template
    for family_prefix in (
        "watchdog_",
        "backup_",
        "certificate_",
        "honeypot_",
        "policy_ratelimit_",
        "burn_",
        "protocol_probe_",
        "awg_",
        "hysteria_",
        "field_report_",
    ):
        assert family_prefix in template


def test_required_systemd_scrape_is_exactly_allowlisted() -> None:
    template = (ROLE / "templates" / "prometheus.yml.j2").read_text(encoding="utf-8")
    rendered = (
        Environment(undefined=StrictUndefined, autoescape=True)
        .from_string(template)
        .render(
            observability_alert_policy={
                "required_systemd_units": ["nginx.service", "xray.service"]
            },
            observability_agent={
                "scrape_interval": "60s",
                "scrape_sample_limit": 2000,
                "scrape_label_limit": 16,
                "scrape_label_name_length_limit": 64,
                "scrape_label_value_length_limit": 128,
                "environment": "prod",
                "node_id": "edge-prod",
                "web_listen": "127.0.0.1:19090",
                "receiver_origin": "https://10.23.0.2:9443",
                "receiver_address": "10.23.0.2",
            },
        )
    )
    document = yaml.safe_load(rendered)
    service_scrape = next(
        job
        for job in document["scrape_configs"]
        if job["job_name"] == "node-exporter-required-services"
    )

    assert service_scrape["static_configs"] == [{"targets": ["127.0.0.1:9100"]}]
    assert service_scrape["metric_relabel_configs"][0] == {
        "source_labels": ["__name__", "name", "state"],
        "regex": (
            "^node_systemd_unit_state;(nginx[.]service|xray[.]service);"
            "(active|failed)$"
        ),
        "action": "keep",
    }
    assert service_scrape["metric_relabel_configs"][1]["regex"] == (
        "^(__name__|job|name|state)$"
    )
    assert "ssh.service" not in service_scrape["metric_relabel_configs"][0]["regex"]


def test_credentials_are_validated_as_a_bundle_before_atomic_generation_switch() -> (
    None
):
    tasks = (ROLE / "tasks" / "main.yml").read_text(encoding="utf-8")
    unit = (ROLE / "templates" / "observability-agent.service.j2").read_text(
        encoding="utf-8"
    )

    candidate = tasks.index("Create private observability credential candidate")
    verify_ca = tasks.index("Verify candidate sender certificate authority")
    verify_key = tasks.index("Verify candidate sender private key")
    publish = tasks.index("Atomically publish validated observability generation")
    switch = tasks.index("Publish and accept the sender generation with retained queue compensation")
    validate_config = tasks.index("Validate candidate observability configuration")
    assert candidate < verify_ca < publish < switch
    assert candidate < verify_key < publish < switch
    assert candidate < validate_config < publish < switch
    assert "os.rename(candidate, generation)" in tasks[publish:switch]
    assert 'path: "{{ observability_agent.credential_dir }}/generations"' in tasks
    assert (
        'path: "{{ observability_agent.credential_dir }}/generations"'
        in tasks[:candidate]
    )
    assert "observability_agent.credential_dir ~ '/current'" in tasks[switch:]
    assert "runtime_release_stage_only: true" in tasks[:switch]
    assert "Create observability configuration generation directory" not in tasks
    assert (
        "Reinspect complete observability configuration generation"
        in tasks[publish:switch]
    )
    always_cleanup = tasks.index("Remove private observability credential candidate")
    assert publish < always_cleanup < switch
    assert tasks.index(
        "Bind observability service to the candidate credential generation"
    ) < tasks.index("Publish and accept the sender generation with retained queue compensation")
    assert "WorkingDirectory=%d" in unit
    for name in ("client.crt", "client.key", "receiver-ca.crt", "prometheus.yml"):
        assert (
            f"LoadCredential={name}:{{{{ observability_agent.credential_dir }}}}/"
            "generations/{{ _observability_agent_service_generation }}/"
            f"{name}"
        ) in unit
    assert "Assert active observability generation target is role-owned" in tasks
    assert "^generations/[a-f0-9]{64}$" in tasks
    assert "observability_agent.credential_dir ~ '/generations/'" in tasks
    assert "Normalize active observability credential generation" in tasks
    active_target = tasks.index(
        "Assert active observability generation target is role-owned"
    )
    service_activity = tasks.index("Inspect observability agent service activity")
    assert "stat.lnk_target" in tasks[active_target:service_activity]
    assert "stat.lnk_source" not in tasks[active_target:service_activity]
    helper = (ROLE / "files/observability_runtime_accept.py").read_text()
    assert "tx.apply(candidates, sender)" in helper
    assert helper.index("self.snapshot.restore()") < helper.index("prior = baseline['service']")
    assert "readiness.ready(listeners[0], kinds[0])" in helper
    assert "self.target_active = prior['ActiveState'] == 'active'" in helper
    assert "sender.snapshot.cleanup()" in helper
    assert "_observability_agent_restored_ready" in tasks[switch:]
    assert "- -purpose\n                  - sslclient" in tasks
    assert "- x509\n                  - x509" not in tasks
    assert "prometheus.yml" in tasks[publish:switch]
    assert 'mode: "0711"' in tasks
    assert "'0644' if item.item == 'prometheus.yml' else '0600'" in tasks
    assert "observability_runtime_accept.py, apply" in tasks[switch:]
    assert (
        "Link observability agent configuration to the active generation" not in tasks
    )


def test_agent_policy_bounds_and_first_activation_rollback_are_fail_closed() -> None:
    tasks = (ROLE / "tasks" / "main.yml").read_text(encoding="utf-8")
    contract = tasks[
        tasks.index(
            "Assert observability agent contract and exact runtime pins"
        ) : tasks.index("Select exact node mTLS sender authority")
    ]

    for bound in (
        "observability_agent.scrape_interval",
        "observability_agent.scrape_label_name_length_limit",
        "observability_agent.scrape_label_value_length_limit",
        "observability_agent.queue_max_disk_bytes",
        "observability_agent.memory_max",
        "observability_agent.tasks_max",
        "observability_agent.nofile_limit",
    ):
        assert bound in contract
    assert "urlsplit('port')" in contract
    assert "[^/?#]+" not in contract
    assert "pending_data_bytes" in (ROLE / "templates" / "prometheus.yml.j2").read_text(
        encoding="utf-8"
    )
    assert "blocks_sent_total" in (ROLE / "templates" / "prometheus.yml.j2").read_text(
        encoding="utf-8"
    )
    template = (ROLE / "templates" / "prometheus.yml.j2").read_text(encoding="utf-8")
    for family in (
        "errors_total",
        "retries_count_total",
        "samples_dropped_total",
        "bytes_dropped_total",
        "blocks_dropped_total",
    ):
        assert family in template
    assert "failed_samples_total" not in template
    assert "retried_samples_total" not in template
    assert "dropped_samples_total" not in template

    helper = (ROLE / "files/observability_runtime_accept.py").read_text()
    assert "self.target_active = UNIT.exists()" in helper
    assert "self.target_active = prior['ActiveState'] == 'active'" in helper
    assert "sender-inactive-unconfirmed" in helper
    assert "'enable' if prior['UnitFileState'] == 'enabled' else 'disable'" in helper
    publish = tasks.index("Publish and accept the sender generation with retained queue compensation")
    refuse = tasks.index("Refuse failed observability generation activation")
    assert publish < refuse < tasks.index("Commit ready sender runtime activation")
    assert "failed_when: _observability_agent_acceptance.rc not in [0, 2]" in tasks[publish:refuse]
    assert "when: _observability_agent_acceptance.rc == 2" in tasks[refuse:]


def test_self_scrape_follows_the_configured_loopback_listener_and_drops_endpoint_labels() -> (
    None
):
    template = (ROLE / "templates" / "prometheus.yml.j2").read_text(encoding="utf-8")

    assert 'targets: ["{{ observability_agent.web_listen }}"]' in template
    assert 'regex: "^(__name__|job|reason)$"' in template
    assert "action: labelkeep" in template
    assert "instance" not in template


def test_disable_removes_only_observability_agent_owned_state() -> None:
    tasks = (ROLE / "tasks" / "main.yml").read_text(encoding="utf-8")
    disable = tasks[
        tasks.index(
            "Disable observability agent when feature is disabled"
        ) : tasks.index("Configure observability agent when feature is enabled")
    ]

    assert "Remove observability agent owned runtime state" in tasks
    assert "/var/lib/node_exporter/textfile/observability-agent.prom" not in tasks
    assert "prometheus-node-exporter" not in tasks
    assert "/var/lib/vpn-watchdog/state" not in disable
    assert "/var/lib/vpn-backup" not in disable


def test_adapter_explicitly_joins_the_textfile_writer_group() -> None:
    unit = (ROLE / "templates" / "observability-agent-adapter.service.j2").read_text(
        encoding="utf-8"
    )

    assert (
        "SupplementaryGroups={{ monitoring.node_exporter_textfile_group "
        "| default('node_exporter_textfile') }}"
    ) in unit
    assert unit.index("SupplementaryGroups=") < unit.index("ExecStart=")


def test_enabled_scenario_proves_idempotence_queue_bytes_and_authenticated_drain() -> (
    None
):
    molecule = (ROLE / "molecule" / "enabled" / "molecule.yml").read_text(
        encoding="utf-8"
    )
    verify = (ROLE / "molecule" / "enabled" / "verify.yml").read_text(encoding="utf-8")

    scenario = yaml.safe_load(molecule)["scenario"]["test_sequence"]
    platform = yaml.safe_load(molecule)["platforms"][0]
    assert platform["tmpfs"] == ["/run:rw,rshared"]
    assert scenario == [
        "dependency",
        "syntax",
        "create",
        "prepare",
        "converge",
        "idempotence",
        "verify",
        "destroy",
    ]
    baseline = verify.index(
        "Capture authenticated receiver and remote-write counter baseline"
    )
    stop = verify.index("Stop receiver to exercise bounded persistent queue transport")
    outage = verify.index("Wait for a new remote-write retry and positive queue bytes")
    restore = verify.index("Restore receiver after bounded outage")
    drain = verify.index("Wait for queued transport drain without discarded bytes")
    assert baseline < stop < outage < restore < drain
    assert "vmagent_remotewrite_pending_data_bytes" in verify[outage:restore]
    assert "pending > 0" in verify[outage:restore]
    assert "retry > float(sys.argv[1])" in verify[outage:restore]
    assert "received > int(sys.argv[1])" in verify[drain:]
    arrival = verify[:baseline]
    for field in (
        "'arrived': arrived",
        "'received': len(rows)",
        "'failed': maximum('vmagent_remotewrite_errors_total')",
        "'retried': maximum('vmagent_remotewrite_retries_count_total')",
        "'pending_bytes': maximum('vmagent_remotewrite_pending_data_bytes')",
        "'blocks_sent': maximum('vmagent_remotewrite_blocks_sent_total')",
        "'bytes_dropped': maximum('vm_persistentqueue_bytes_dropped_total')",
        "'request_headers': events.count('headers')",
        "'length_rejected': events.count('length_rejected')",
        "'short_body': events.count('short_body')",
        "'handler_error': events.count('handler_error')",
        "'tls_handshake_rejected': events.count('tls_handshake_rejected')",
        "'tls_unknown_ca': events.count('tls_handshake_unknown_ca')",
        "'tls_missing_client_cert': events.count(",
        "'tls_bad_cert': events.count('tls_handshake_bad_cert')",
        "'tls_other': events.count('tls_handshake_other')",
    ):
        assert field in arrival
    assert "failed_when: false" in arrival
    assert "Classify bounded remote-write transport failure" in verify
    assert "Report bounded remote-write transport category" in verify
    assert "Refuse missing authenticated remote-write arrival" in verify
    assert "failed to send batch|non-recoverable error" in verify
    assert "observability_remote_write_arrival.stdout" in verify
    assert "observability_remote_write_failure_category.stdout" in verify
    assert "'sender_path_signal': bool(" in verify
    assert "Diagnose systemd credential transport only after missing arrival" in verify
    assert "observability-agent-credential-probe.service" in verify
    assert "observability_credential_transport_probe.stdout" in verify
    assert "when: observability_remote_write_arrival.rc != 0" in verify


def test_enabled_transport_drain_requires_no_pending_or_discarded_bytes() -> None:
    tasks = yaml.safe_load(
        (ROLE / "molecule" / "enabled" / "verify.yml").read_text(encoding="utf-8")
    )[0]["tasks"]
    by_name = {task["name"]: task for task in tasks}
    outage_script = by_name[
        "Wait for a new remote-write retry and positive queue bytes"
    ]["ansible.builtin.command"]["argv"][2]
    recovery_script = by_name[
        "Wait for queued transport drain without discarded bytes"
    ]["ansible.builtin.command"]["argv"][2]
    outage_metrics = "\n".join(
        (
            "vmagent_remotewrite_pending_data_bytes 42",
            "vmagent_remotewrite_errors_total 2",
            "vmagent_remotewrite_retries_count_total 2",
        )
    )
    outage_code, outage = _run_embedded_verification_script(
        outage_script,
        metrics=outage_metrics,
        receiver_rows=[],
        args=["1"],
    )

    assert outage_code == 0
    assert outage == {"pending": 42.0, "retry": 2.0}

    recovered_metrics = "\n".join(
        (
            "vmagent_remotewrite_pending_data_bytes 0",
            "vmagent_remotewrite_blocks_sent_total 42",
            "vm_persistentqueue_bytes_dropped_total 0",
        )
    )
    authenticated_rows = [
        {"path": "/remote-write/v1/nodes/node-fixture", "cn": "node-fixture"}
        for _ in range(55)
    ]
    recovered_code, recovered = _run_embedded_verification_script(
        recovery_script,
        metrics=recovered_metrics,
        receiver_rows=authenticated_rows,
        args=["54", "41", "0"],
    )

    assert recovered_code == 0
    assert recovered == {
        "pending": 0.0,
        "received": 55,
        "sent": 42.0,
        "dropped": 0.0,
    }

    below_watermark_code, _ = _run_embedded_verification_script(
        recovery_script,
        metrics=recovered_metrics.replace(" 42", " 41"),
        receiver_rows=authenticated_rows,
        args=["54", "41", "0"],
    )
    unchanged_receiver_code, _ = _run_embedded_verification_script(
        recovery_script,
        metrics=recovered_metrics,
        receiver_rows=authenticated_rows[:54],
        args=["54", "41", "0"],
    )

    assert below_watermark_code == 1
    assert unchanged_receiver_code == 1
    dropped_code, _ = _run_embedded_verification_script(
        recovery_script,
        metrics=recovered_metrics.replace(
            "bytes_dropped_total 0", "bytes_dropped_total 1"
        ),
        receiver_rows=authenticated_rows,
        args=["54", "41", "0"],
    )
    pending_code, _ = _run_embedded_verification_script(
        recovery_script,
        metrics=recovered_metrics.replace(
            "pending_data_bytes 0", "pending_data_bytes 1"
        ),
        receiver_rows=authenticated_rows,
        args=["54", "41", "0"],
    )
    assert dropped_code == 1
    assert pending_code == 1


def test_enabled_molecule_uses_exact_systemd_credentials_for_fail_only_probe() -> None:
    prepare = (ROLE / "molecule" / "enabled" / "prepare.yml").read_text(
        encoding="utf-8"
    )
    verify = (ROLE / "molecule" / "enabled" / "verify.yml").read_text(encoding="utf-8")

    assert "observability-agent-credential-probe.py" in prepare
    assert "/run/observability-agent-fixture/credential-probe.json" in prepare
    assert "os.O_WRONLY | os.O_CREAT | os.O_EXCL" in prepare
    assert "0o600" in prepare
    assert "os.fsync(descriptor)" in prepare
    assert "if count < 1:" in prepare
    for field in (
        '"ca_cert_key_loaded": False',
        '"cert_key_match": False',
        '"sslclient_verify": False',
        '"tls_handshake": False',
    ):
        assert field in prepare
    assert "str(error)" not in prepare
    assert "stderr=subprocess.DEVNULL" in prepare
    assert "LoadCredential=" in verify
    for name in ("client.crt", "client.key", "receiver-ca.crt", "prometheus.yml"):
        assert f"'{name}'" in verify
    assert "User=observability-agent" in verify
    assert "Group=observability-agent" in verify
    assert "WorkingDirectory=%d" in verify
    assert "observability-agent-credential-probe.py" in verify
    assert "all(type(value) is bool for value in candidate.values())" in verify
    assert "/run/observability-agent-fixture/credential-probe.json" in verify
    assert "os.O_RDONLY | os.O_NOFOLLOW" in verify
    assert "stat.S_IMODE(metadata.st_mode) != 0o600" in verify
    assert "Remove credential diagnostic unit" in verify
    assert "Remove credential diagnostic runtime artifacts" in verify
    assert "credential-probe.json{{ item }}" in verify


def test_enabled_fixture_certificates_are_explicitly_valid_for_strict_mtls() -> None:
    prepare = (ROLE / "molecule" / "enabled" / "prepare.yml").read_text(
        encoding="utf-8"
    )

    assert "basicConstraints=critical,CA:TRUE" in prepare
    assert "keyUsage=critical,keyCertSign,cRLSign" in prepare
    assert prepare.count("basicConstraints=critical,CA:FALSE") == 2
    assert "keyUsage=critical,digitalSignature,keyEncipherment" in prepare
    assert "keyUsage=critical,digitalSignature" in prepare
    assert "extendedKeyUsage=serverAuth" in prepare
    assert "extendedKeyUsage=clientAuth" in prepare
    assert "subjectAltName=IP:10.23.0.2" in prepare


def test_enabled_fixture_creates_diagnostic_account_before_runtime_ownership() -> None:
    prepare = yaml.safe_load(
        (ROLE / "molecule" / "enabled" / "prepare.yml").read_text(encoding="utf-8")
    )[0]["tasks"]
    by_name = {task["name"]: task for task in prepare}
    names = [task["name"] for task in prepare]

    assert by_name["Create observability agent fixture group"][
        "ansible.builtin.group"
    ] == {"name": "observability-agent", "system": True}
    assert by_name["Create observability agent fixture account"][
        "ansible.builtin.user"
    ] == {
        "name": "observability-agent",
        "group": "observability-agent",
        "system": True,
        "shell": "/usr/sbin/nologin",
        "home": "/var/lib/observability-agent",
        "create_home": False,
    }
    assert (
        names.index("Create observability agent fixture group")
        < names.index("Create observability agent fixture account")
        < names.index("Set credential diagnostic runtime directory authority")
    )


def test_enabled_fixture_keeps_textfile_ancestors_private() -> None:
    tasks = yaml.safe_load(
        (ROLE / "molecule" / "enabled" / "prepare.yml").read_text(encoding="utf-8")
    )[0]["tasks"]
    directories = next(
        task["loop"]
        for task in tasks
        if task["name"] == "Create observability fixture directories"
    )
    by_path = {item["path"]: item["mode"] for item in directories}
    paths = [item["path"] for item in directories]

    assert by_path["/var/lib/node_exporter"] == "0755"
    assert by_path["/var/lib/node_exporter/textfile"] == "3775"
    assert paths.index("/var/lib/node_exporter") < paths.index(
        "/var/lib/node_exporter/textfile"
    )


def test_enabled_receiver_records_only_categorical_failure_phases() -> None:
    prepare = (ROLE / "molecule" / "enabled" / "prepare.yml").read_text(
        encoding="utf-8"
    )

    assert 'record_event("headers")' in prepare
    assert 'record_event("length_rejected")' in prepare
    assert 'record_event("short_body")' in prepare
    assert 'record_event("accepted")' in prepare
    assert 'record_event("handler_error", classify_handler_error(error, self.headers, stage))' in prepare
    assert 'record_event("tls_handshake_rejected")' in prepare
    assert 'record_event("tls_handshake_" + category)' in prepare
    assert "class Server(http.server.ThreadingHTTPServer)" in prepare
    assert "except ssl.SSLError as error:" in prepare
    for reason in (
        "TLSV1_ALERT_UNKNOWN_CA",
        "SSLV3_ALERT_UNKNOWN_CA",
        "PEER_DID_NOT_RETURN_A_CERTIFICATE",
        "CERTIFICATE_VERIFY_FAILED",
        "SSLV3_ALERT_BAD_CERTIFICATE",
        "TLSV1_ALERT_BAD_CERTIFICATE",
        "SSLV3_ALERT_CERTIFICATE_EXPIRED",
    ):
        assert f'"{reason}"' in prepare
    assert "str(error)" not in prepare
    assert "verify_message" not in prepare
    assert 'json.dumps({"phase": phase, **(fields or {})})' in prepare
    assert "if len(body) != length" in prepare


def test_role_contract_uses_one_enablement_flag() -> None:
    group_vars = (ROOT / "ansible" / "group_vars" / "all.yml").read_text()

    lifecycle = (ROLE / "tasks/main.yml").read_text()
    assert (
        "when: not (observability_agent.enabled | default(false) | bool)" in lifecycle
    )
    assert "when: observability_agent.enabled | default(false) | bool" in lifecycle
    assert "enable_observability_agent" not in group_vars


def test_molecule_scenarios_execute_the_named_role_and_seed_disable_state_once() -> (
    None
):
    default_converge = (ROLE / "molecule/default/converge.yml").read_text()
    default_prepare = (ROLE / "molecule/default/prepare.yml").read_text()
    enabled_converge = (ROLE / "molecule/enabled/converge.yml").read_text()

    assert "- role: observability_agent" in default_converge
    assert "name: observability_agent" in enabled_converge
    assert "Create synthetic agent-owned state" not in default_converge
    assert "Create synthetic agent-owned state" in default_prepare


def test_enabled_molecule_preserves_bounded_failure_diagnostics() -> None:
    converge = yaml.safe_load(
        (ROLE / "molecule" / "enabled" / "converge.yml").read_text()
    )[0]
    exercise = converge["tasks"][0]
    outer = exercise["block"]
    rescue = exercise["rescue"]

    assert outer[0]["ansible.builtin.include_role"] == {"name": "observability_agent"}
    by_name = {task["name"]: task for task in rescue}
    journal = by_name["Read bounded observability agent fixture journal"][
        "ansible.builtin.command"
    ]["argv"]
    assert journal[0] == "/usr/bin/journalctl"
    assert journal[journal.index("--lines=80")] == "--lines=80"
    assert rescue[-1]["ansible.builtin.fail"]["msg"].startswith(
        "Observability agent fixture convergence failed"
    )


def _fixture_proof_module():
    import importlib.util

    path = ROLE / "molecule/enabled/observability_fixture_proof.py"
    spec = importlib.util.spec_from_file_location("observability_fixture_proof", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("status", [200, 204, 400, 503])
def test_fixture_forwarding_requires_real_sink_acceptance(monkeypatch, status):
    import http.server
    import threading
    import urllib.error

    module = _fixture_proof_module()
    received = []

    class Sink(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(
                (
                    self.path,
                    self.headers,
                    self.rfile.read(int(self.headers["Content-Length"])),
                )
            )
            self.send_response(status)
            self.end_headers()

        def log_message(self, *_args):
            pass

    sink = http.server.HTTPServer(("127.0.0.1", 0), Sink)
    worker = threading.Thread(target=sink.serve_forever, daemon=True)
    worker.start()
    monkeypatch.setattr(module, "SINK", f"http://127.0.0.1:{sink.server_port}")
    headers = {
        "Content-Type": "application/x-protobuf",
        "Content-Encoding": "snappy",
        "X-Prometheus-Remote-Write-Version": "0.1.0",
        "Authorization": "must-not-forward",
    }
    try:
        if status >= 400:
            with pytest.raises(urllib.error.HTTPError):
                module.forward_payload(b"synthetic-protobuf-payload", headers)
        else:
            module.forward_payload(b"synthetic-protobuf-payload", headers)
    finally:
        sink.shutdown()
        sink.server_close()
        worker.join(timeout=2)
    assert not worker.is_alive()
    path, forwarded, body = received[0]
    assert path == "/api/v1/write" and body == b"synthetic-protobuf-payload"
    assert all(
        forwarded[name] == value
        for name, value in headers.items()
        if name != "Authorization"
    )
    assert "Authorization" not in forwarded


def test_mtls_fixture_never_acknowledges_or_records_a_rejected_payload(
    monkeypatch, tmp_path
):
    import ast
    import sys

    module = _fixture_proof_module()

    def refuse(*_args):
        raise ValueError("sink_did_not_accept")

    monkeypatch.setattr(module, "forward_payload", refuse)
    monkeypatch.setitem(sys.modules, "observability_fixture_proof", module)
    tasks = yaml.safe_load((ROLE / "molecule/enabled/prepare.yml").read_text())[0][
        "tasks"
    ]
    script = next(
        t["ansible.builtin.copy"]["content"]
        for t in tasks
        if t["name"] == "Install bounded mTLS remote-write fixture"
    )
    tree = ast.parse(script)
    # Exercise the installed Handler, without starting its fixed-address server.
    boundary = next(
        i
        for i, n in enumerate(tree.body)
        if isinstance(n, ast.Assign)
        and any(isinstance(x, ast.Name) and x.id == "server" for x in n.targets)
    )
    namespace = {}
    exec(
        compile(
            ast.Module(body=tree.body[:boundary], type_ignores=[]),
            "receiver-fixture",
            "exec",
        ),
        namespace,
    )
    namespace["LOG"] = str(tmp_path / "receiver.log")
    namespace["EVENTS"] = str(tmp_path / "events.log")
    handler = object.__new__(namespace["Handler"])
    handler.headers = {"Content-Length": "3"}
    handler.rfile = io.BytesIO(b"abc")
    handler.path = "/remote-write/v1/nodes/node-fixture"
    handler.connection = SimpleNamespace(
        getpeercert=lambda: {"subject": ((("commonName", "node-fixture"),),)}
    )
    responses = []
    handler.send_response = responses.append
    handler.end_headers = lambda: None
    with pytest.raises(ValueError, match="sink_did_not_accept"):
        handler.do_POST()
    assert responses == []
    assert not (tmp_path / "receiver.log").exists()
    assert [
        json.loads(x)["phase"]
        for x in (tmp_path / "events.log").read_text().splitlines()
    ] == ["headers", "handler_error"]
    failure = json.loads((tmp_path / "events.log").read_text().splitlines()[-1])
    assert failure["category"] == "forward_contract"
    assert failure["stage"] == "forward"


@pytest.mark.parametrize(
    "case",
    ["exact", "multiple-samples", "missing", "ambiguous", "wrong-node",
     "wrong-metric", "wrong-value", "before-outage", "fresh", "nonfinite",
     "empty-series", "failed-query", "instant-result", "invalid-window"],
)
def test_historical_rollback_proof_refuses_fresh_or_unrelated_samples(monkeypatch, case):
    import copy
    import urllib.parse

    module = _fixture_proof_module()
    proof = {"nonce": 123456, "outage_at": 100, "outage_end": 200}
    sample = {
        "metric": {"__name__": module.METRIC, "node": "node-fixture", "job": "node-exporter"},
        "values": [[150, "123456"]],
    }
    matrix = [copy.deepcopy(sample)]
    if case == "multiple-samples":
        matrix[0]["values"].append([199, "123456"])
    if case == "missing":
        matrix = []
    if case == "ambiguous":
        matrix.append(copy.deepcopy(sample))
    if case == "wrong-node":
        matrix[0]["metric"]["node"] = "other-node"
    if case == "wrong-metric":
        matrix[0]["metric"]["__name__"] = "other_metric"
    if case == "wrong-value":
        matrix[0]["values"][0][1] = "123455"
    if case == "before-outage":
        matrix[0]["values"][0][0] = 100
    if case == "fresh":
        matrix[0]["values"][0][0] = 201
    if case == "nonfinite":
        matrix[0]["values"][0][0] = float("nan")
    if case == "empty-series":
        matrix[0]["values"] = []
    if case == "invalid-window":
        proof["outage_end"] = 701
    queries = []

    def query(url, timeout):
        assert timeout == 5
        queries.append(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query))
        payload = {
            "status": "error" if case == "failed-query" else "success",
            "data": {"resultType": "vector" if case == "instant-result" else "matrix", "result": matrix},
        }
        return contextlib.nullcontext(SimpleNamespace(read=lambda _limit: json.dumps(payload).encode()))

    monkeypatch.setattr(module.OPENER, "open", query)
    if case in ("exact", "multiple-samples"):
        module.require_historical(proof)
        assert queries == [{
            "query": [module.METRIC + '{node="node-fixture"}[100000ms]'],
            "time": ["200.0"],
        }]
    else:
        with pytest.raises(ValueError):
            module.require_historical(proof)


def test_historical_probe_uses_private_unique_files_and_preserves_foreign_replacements(
    monkeypatch, tmp_path
):
    module = _fixture_proof_module()
    monkeypatch.setattr(module, "FIXTURE", tmp_path)
    monkeypatch.setattr(
        module.OPENER,
        "open",
        lambda *_args, **_kwargs: contextlib.nullcontext(
            SimpleNamespace(
                read=lambda: b"vm_persistentqueue_blocks_written_total 42\n"
            )
        ),
    )
    proof = module.prepare_probe()
    path = Path(proof["probe"])
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.read_text() == f"{module.METRIC} {proof['nonce']}\n"
    assert proof["blocks_before"] == 42
    retained = tmp_path / "retained-original"
    path.rename(retained)
    path.write_text("unrelated replacement")
    with pytest.raises(ValueError, match="foreign_probe_identity"):
        module.remove_probe(proof)
    assert path.read_text() == "unrelated replacement"
    path.unlink()
    retained.rename(path)
    module.remove_probe(proof)
    assert not path.exists()
    module.remove_probe(proof)




def test_actual_ansible_preflight_invocation_executes_source_from_stdin(tmp_path):
    import subprocess
    import sys
    rows = yaml.safe_load((ROLE / 'tasks/main.yml').read_text())
    selected = next(task.copy() for task in rows if task['name'] ==
                    'Admit sender helper authority before installation or retirement')
    selected['failed_when'] = False
    selected['register'] = 'preflight'
    play = tmp_path / 'preflight.yml'
    play.write_text(yaml.safe_dump([{'hosts': 'localhost', 'gather_facts': False,
        'become': False, 'vars': {'role_path': str(ROLE), 'ansible_python_interpreter': sys.executable},
        'tasks': [selected, {'ansible.builtin.assert': {'that': [
            'preflight.rc in [0, 1]',
            'preflight.stdout == ""',
            'preflight.stderr == ("" if preflight.rc == 0 else "sender-helper-authority-refused")']}}]}]))
    result = subprocess.run(['ansible-playbook', '-i', 'localhost,', '-c', 'local', str(play)],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("count", [0, 1, 2])
def test_rollback_failure_diagnostics_bound_and_redact_query_evidence(
    monkeypatch, count
):
    module = _fixture_proof_module()
    proof = {"nonce": 123456, "outage_at": 100, "outage_end": 200}
    vectors = [
        {
            "metric": {
                "node": "node-fixture",
                "job": "node-exporter",
                "endpoint": "private-marker",
            },
            "value": [200, "123456"],
        }
        for _ in range(count)
    ]

    def query(url, timeout):
        assert timeout == 5
        if url.endswith("/metrics"):
            payload = b'vmagent_remotewrite_pending_data_bytes{url="private-marker"} 12\nvmagent_remotewrite_samples_dropped_total 0\nprivate_metric 99\n'
        else:
            payload = json.dumps(
                {
                    "status": "success",
                    "data": {"resultType": "vector", "result": vectors},
                }
            ).encode()
        return contextlib.nullcontext(SimpleNamespace(read=lambda _limit: payload))

    monkeypatch.setattr(module.OPENER, "open", query)
    result = module.diagnose(proof)
    assert result["historical_value"]["count"] == count
    assert result["sender_counters"]["vmagent_remotewrite_pending_data_bytes"] == 12
    assert "private-marker" not in json.dumps(result)
    assert "private_metric" not in json.dumps(result)


def test_rollback_failure_diagnostics_keep_backend_errors_categorical(monkeypatch):
    module = _fixture_proof_module()

    def unavailable(*_args, **_kwargs):
        raise OSError("private-marker")

    monkeypatch.setattr(module.OPENER, "open", unavailable)
    result = module.diagnose({"nonce": 123456, "outage_at": 100, "outage_end": 200})
    assert result["historical_value"]["state"] == "unavailable"
    assert "private-marker" not in json.dumps(result)


def test_historical_failure_diagnostics_precede_fixture_retirement():
    source = (ROLE / "molecule/enabled/verify.yml").read_text()
    capture = source.index("Capture bounded historical delivery failure evidence")
    publish = source.index("Report bounded historical delivery failure evidence")
    cleanup = source.index("Remove only this invocation's historical probe on failure")
    assert capture < publish < cleanup
    assert "_rollback_delivered is failed" in source[capture:publish]


@pytest.mark.parametrize("oversized", ["query", "metrics", "vector"])
def test_rollback_failure_diagnostics_enforce_byte_and_row_bounds(
    monkeypatch, oversized
):
    module = _fixture_proof_module()

    def query(url, timeout):
        if url.endswith("/metrics"):
            payload = b"x" * 262145 if oversized == "metrics" else b""
        elif oversized == "query":
            payload = b"x" * 65537
        else:
            payload = json.dumps(
                {
                    "status": "success",
                    "data": {
                        "resultType": "vector",
                        "result": [
                            {
                                "metric": {
                                    "node": "node-fixture",
                                    "job": "private-marker",
                                },
                                "value": [200, "123456"],
                            }
                            for _ in range(20)
                        ],
                    },
                }
            ).encode()
        return contextlib.nullcontext(SimpleNamespace(read=lambda _limit: payload))

    monkeypatch.setattr(module.OPENER, "open", query)
    result = module.diagnose({"nonce": 123456, "outage_at": 100, "outage_end": 200})
    if oversized == "query":
        assert result["historical_value"] == {"state": "oversized"}
    elif oversized == "metrics":
        assert result["sender_state"] == "unavailable"
        assert result["sender_counters"] == {}
    else:
        assert result["historical_value"]["count"] == 20
        assert len(result["historical_value"]["samples"]) == 16
        assert result["historical_value"]["truncated"] is True
    assert "private-marker" not in json.dumps(result)


def test_rollback_failure_diagnostics_bound_receiver_log_tail(monkeypatch, tmp_path):
    module = _fixture_proof_module()
    monkeypatch.setattr(module, "FIXTURE", tmp_path)
    (tmp_path / "receiver-events.log").write_text(
        "private-marker" * 6000
        + '\n{"phase":"accepted","credential":"private-marker"}\n'
    )
    monkeypatch.setattr(
        module.OPENER,
        "open",
        lambda *_args, **_kwargs: contextlib.nullcontext(
            SimpleNamespace(
                read=lambda _limit: (
                    b'{"status":"success","data":{"resultType":"vector","result":[]}}'
                )
            )
        ),
    )
    result = module.diagnose({"nonce": 123456, "outage_at": 100, "outage_end": 200})
    assert result["receiver_tail_truncated"] is True
    assert result["receiver_phases"] == {"accepted": 1}
    assert "private-marker" not in json.dumps(result)


@pytest.mark.parametrize(
    "body,expected",
    [
        (b"out of order sample: private-marker", "out_of_order"),
        (b"unsupported content type private-marker", "unsupported_format"),
        (b"snappy decode error private-marker", "snappy_decode"),
        (b"private-marker", "other"),
        (b"x" * 4097, "oversized_response"),
    ],
    ids=["out-of-order", "unsupported-format", "snappy", "other", "oversized"],
)
def test_fixture_handler_error_categories_bound_and_redact_backend_response(
    body, expected
):
    import urllib.error

    module = _fixture_proof_module()
    error = urllib.error.HTTPError(
        "http://private-marker", 400, "private-marker", {}, io.BytesIO(body)
    )
    result = module.classify_handler_error(
        error,
        {
            "Content-Type": "application/x-protobuf",
            "Content-Encoding": "snappy",
            "X-Prometheus-Remote-Write-Version": "0.1.0",
            "Authorization": "private-marker",
        },
        "forward",
    )
    assert result["category"] == "sink_http_400"
    assert result["detail"] == expected
    assert result["encoding"] == "snappy"
    assert result["write_version"] == "v1"
    assert "private-marker" not in json.dumps(result)


def test_fixture_handler_error_categories_redact_missing_headers_and_exceptions():
    module = _fixture_proof_module()
    result = module.classify_handler_error(TypeError("private-marker"), {}, "forward")
    assert result["category"] == "forward_headers"
    assert result["encoding"] == "absent"
    assert result["write_version"] == "absent"
    assert "private-marker" not in json.dumps(result)


def test_fixture_handler_error_categories_reduce_unrecognized_large_headers():
    module = _fixture_proof_module()
    private = "private-marker" * 1000
    result = module.classify_handler_error(
        TypeError(private),
        {
            "Content-Type": private,
            "Content-Encoding": private,
            "X-Prometheus-Remote-Write-Version": private,
        },
        "forward",
    )
    assert result["encoding"] == "other"
    assert result["write_version"] == "other"
    assert result["content_type"] == "other"
    serialized = json.dumps(result)
    assert len(serialized) < 256
    assert "private-marker" not in serialized


def test_receiver_error_diagnostics_accept_only_fixed_classification_fields(
    monkeypatch, tmp_path
):
    module = _fixture_proof_module()
    monkeypatch.setattr(module, "FIXTURE", tmp_path)
    events = [
        {
            "phase": "handler_error",
            "category": "sink_http_400",
            "detail": "out_of_order",
            "encoding": "snappy",
            "write_version": "v1",
            "stage": "forward",
        },
        {
            "phase": "handler_error",
            "category": "private-marker",
            "detail": "private-marker",
            "encoding": "private-marker",
            "write_version": "private-marker",
            "stage": "private-marker",
        },
    ]
    (tmp_path / "receiver-events.log").write_text(
        "\n".join(json.dumps(event) for event in events)
    )

    def unavailable(*_args, **_kwargs):
        raise OSError("private-marker")

    monkeypatch.setattr(module.OPENER, "open", unavailable)
    result = module.diagnose({"nonce": 123456, "outage_at": 100, "outage_end": 200})
    assert result["handler_errors"] == {
        "category": {"sink_http_400": 1},
        "detail": {"out_of_order": 1},
        "encoding": {"snappy": 1},
        "write_version": {"v1": 1},
        "stage": {"forward": 1},
    }
    assert "private-marker" not in json.dumps(result)


def test_adapter_restart_notifications_follow_sender_acceptance():
    tasks = (ROLE / "tasks/main.yml").read_text()
    accepted = tasks.index("Commit ready sender runtime activation")
    for handler in ("Restart observability agent adapter timer",
                    "Restart observability agent health adapter timer"):
        positions = [match.start() for match in re.finditer(handler, tasks)]
        assert positions and all(position > accepted for position in positions)


@pytest.mark.parametrize(
    ("variables", "expected"),
    [
        ({}, ("c" * 40, "d" * 64)),
        (
            {
                "observability_agent_expected_source_revision": "a" * 40,
                "observability_agent_expected_deployable_digest": "b" * 64,
            },
            ("a" * 40, "b" * 64),
        ),
    ],
)
def test_expected_source_identity_follows_operator_checkout(monkeypatch, variables, expected):
    # Regression: a static vars value kept the agent on an old candidate after every rollout.
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    monkeypatch.setenv("DEPLOY_SOURCE_REVISION", "c" * 40)
    monkeypatch.setenv("DEPLOYABLE_SOURCE_DIGEST", "d" * 64)
    block = next(
        t
        for t in yaml.safe_load((ROLE / "tasks/main.yml").read_text())
        if t.get("name") == "Configure observability agent when feature is enabled"
    )["block"]
    task = next(
        t for t in block if t.get("name") == "Capture expected node source identity from the operator checkout"
    )["ansible.builtin.set_fact"]
    templar = Templar(loader=DataLoader(), variables=variables)

    assert tuple(
        templar.template(trust_as_template(task[key])).strip()
        for key in (
            "observability_agent_expected_source_revision",
            "observability_agent_expected_deployable_digest",
        )
    ) == expected
