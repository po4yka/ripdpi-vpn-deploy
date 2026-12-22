"""First-onboarding controller contracts; fixture execution is not live proof."""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def intent(tmp_path):
    fixture = load(
        "promotion_fixture", ROOT / "tests/unit/test_sshd_promotion_proof.py"
    )
    promotion = json.loads(fixture._config(tmp_path).read_text())
    config = yaml.safe_load(Path(promotion["liveness_config"]).read_bytes())
    target = {
        key: promotion["target_identity"][key]
        for key in (
            "inventory_alias",
            "public_service_address_sha256",
            "deployable_digest",
        )
    }
    config["sentinels"][0]["target"] = target
    config["sentinels"][0]["awg_target"] = {
        "provider": "upcloud",
        "environment": "ci-staging-fixture",
        "instance": "vpn_awg",
    }
    return {
        "schema_version": 1,
        "kind": "disposable-staging-intent",
        "target_identity": target,
        "host": "upcloud:ci-staging-fixture",
        "cohort": "device-full-staging",
        "client": "staging-client",
        "liveness": config,
        "inputs": {
            key: str(tmp_path / key)
            for key in (
                "sops_file",
                "age_key_file",
                "awg_key_file",
                "executor_manifest",
                "cleanup_manifest",
            )
        },
        "outputs": {
            key: str(tmp_path / ("output-" + key))
            for key in (
                "liveness_config",
                "registry",
                "binding",
                "promotion_config",
                "authority",
                "executor_manifest",
            )
        },
    }


def module():
    return load("disposable_promotion", ROOT / "scripts/disposable_promotion.py")


def test_intent_validation_needs_no_files_or_fake_binding_epoch(intent):
    original = copy.deepcopy(intent)
    assert module().validate_intent(intent) == original
    assert intent == original
    assert "applied_at" not in intent["liveness"]["sentinels"][0]["target"]
    assert all(not Path(path).exists() for path in intent["inputs"].values())


@pytest.mark.parametrize(
    "case",
    [
        "prod",
        "foreign-provider",
        "wrong-cohort",
        "missing-profile",
        "extra-sentinel",
        "foreign-target",
        "foreign-awg",
        "epoch",
        "missing-runtime",
        "relative-input",
        "aliased-output",
        "parent-traversal",
        "extra-field",
        "bool-schema",
        "missing-client",
        "unknown-policy",
        "quorum",
        "missing-age",
        "output-over-input",
    ],
)
def test_intent_refuses_ambiguous_or_broader_authority_without_io(intent, case):
    if case == "prod":
        intent["host"] = "upcloud:prod"
    elif case == "foreign-provider":
        intent["host"] = "vultr:ci-staging-fixture"
    elif case == "wrong-cohort":
        intent["cohort"] = "device-full"
    elif case == "missing-profile":
        intent["liveness"]["policies"][0]["required_profiles"].pop()
    elif case == "extra-sentinel":
        intent["liveness"]["sentinels"].append(
            copy.deepcopy(intent["liveness"]["sentinels"][0])
        )
    elif case == "foreign-target":
        intent["target_identity"] = dict(
            intent["target_identity"], deployable_digest="c" * 64
        )
    elif case == "foreign-awg":
        intent["liveness"]["sentinels"][0]["awg_target"][
            "environment"
        ] = "ci-staging-other"
    elif case == "epoch":
        intent["liveness"]["sentinels"][0]["target"]["applied_at"] = 1
    elif case == "missing-runtime":
        del intent["liveness"]["expected_runtime"]["awg_toolchain"]
    elif case == "relative-input":
        intent["inputs"]["awg_key_file"] = "relative-key"
    elif case == "aliased-output":
        intent["outputs"]["binding"] = intent["outputs"]["registry"]
    elif case == "parent-traversal":
        intent["outputs"]["binding"] += "/../replacement"
    elif case == "extra-field":
        intent["command"] = "/bin/true"
    elif case == "bool-schema":
        intent["schema_version"] = True
    elif case == "missing-client":
        intent["client"] = ""
    elif case == "unknown-policy":
        intent["liveness"]["sentinels"][0]["policy"] = "other"
    elif case == "quorum":
        intent["liveness"]["policies"][0]["min_failed_vantages"] = 2
    elif case == "missing-age":
        del intent["inputs"]["age_key_file"]
    elif case == "output-over-input":
        intent["outputs"]["binding"] = intent["inputs"]["awg_key_file"]
    helper = module()
    with pytest.raises(helper.OnboardingError, match="^onboarding-intent-refused$"):
        helper.validate_intent(intent)


@pytest.fixture
def capabilities(intent, tmp_path, monkeypatch):
    from datetime import datetime, timezone
    import hashlib

    home = tmp_path.resolve() / "controller-home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("HOME", str(home))
    fixture = load("cleanup_fixture", ROOT / "tests/unit/test_staging_cleanup_guard.py")
    guard = fixture.guard
    private = tmp_path.resolve() / "capabilities"
    private.mkdir(mode=0o700)
    state = fixture._state_view()
    state["outputs"] = {"server_ipv4": {"value": "192.0.2.10"}, "service_ipv4": {"value": "192.0.2.10"}}
    import tofu_state
    served = guard.canonical_json(state)
    monkeypatch.setattr(tofu_state, "pull", lambda provider, environment: (
        served if (provider, environment) == ("upcloud", "ci-staging-fixture") else None))
    cleanup = private / "cleanup.json"
    guard.create_manifest(
        output_path=cleanup,
        provider="upcloud",
        environment="ci-staging-fixture",
        workspace="ci-staging-fixture",
        hostname=fixture.HOSTNAME,
        request_json=fixture._fresh_creation_get,
        now=datetime.now(timezone.utc),
    )
    intent["target_identity"]["inventory_alias"] = fixture.HOSTNAME
    intent["target_identity"]["public_service_address_sha256"] = hashlib.sha256(
        b"192.0.2.10"
    ).hexdigest()
    from test_awg_device_binding import document
    secrets = document()
    instance = secrets['amneziawg_secrets']['instances'][0]
    instance['peers'][0]['name'] = 'staging-client'
    secrets['client_registry'] = {
        'staging-client': {'status': 'issued', 'awg_private_key': 'A' * 43 + '=',
                          'awg_binding': {'provider': 'upcloud', 'environment': 'ci-staging-fixture', 'instance': 'awg0'}}}
    for name in intent["inputs"]:
        path = private / name
        raw = (
            ("A" * 43 + "=\n").encode()
            if name == "awg_key_file"
            else b"fixture-private-input"
        )
        if name == "executor_manifest":
            executor_id = "00000000-0000-4000-8000-000000000009"
            raw = guard.canonical_json(
                {
                    "schema_version": 1,
                    "kind": "colima-systemd",
                    "profile": "vpn-liveness-fixture",
                    "executor_id": executor_id,
                    "created_at": int(datetime.now(timezone.utc).timestamp()),
                    "expires_at": int(datetime.now(timezone.utc).timestamp()) + 3600,
                    "initial_docker_context": "fixture",
                    "profile_config_sha256": "a" * 64,
                    "profile_status_sha256": "b" * 64,
                    "mount_table_sha256": "c" * 64,
                    "executor_marker_sha256": hashlib.sha256(
                        (executor_id + "\n").encode()
                    ).hexdigest(),
                }
            )
        fixture._private_file(path, raw)
        intent["inputs"][name] = str(path)
    intent["inputs"]["cleanup_manifest"] = str(cleanup)
    for name in intent["outputs"]:
        intent["outputs"][name] = str(private / (name + ".json"))
    controller_dir = tmp_path.resolve() / "controller"
    controller_dir.mkdir(mode=0o700)
    return {
        "intent": intent,
        "host": {
            "name": intent["target_identity"]["inventory_alias"],
            "address": "192.0.2.10",
            "service": "192.0.2.10",
        },
        "memberships": ["vpn-device-full-staging"],
        "directory": controller_dir,
        "deployed_secrets": yaml.safe_dump(secrets).encode(),
        "environment": {},
    }


def test_capabilities_bind_state_and_snapshot_exact_secrets_before_deployment(
    capabilities, monkeypatch
):
    import hashlib

    helper = module()
    original = copy.deepcopy(capabilities["intent"])
    calls = []

    def decrypt(sops, age, output, environment):
        calls.append((sops, age))
        assert sops.read_bytes() == Path(original["inputs"]["sops_file"]).read_bytes()
        output.write_bytes(capabilities["deployed_secrets"])
        output.chmod(0o600)

    monkeypatch.setattr(helper, "_decrypt", decrypt)
    prepared = helper.prepare_intent(**capabilities)
    source = Path(original["inputs"]["sops_file"])
    source_info = source.stat()
    assert prepared["sops_source_identity"] == {
        "path": str(source),
        "device": source_info.st_dev,
        "inode": source_info.st_ino,
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }
    assert len(calls) == 1
    for name, source in original["inputs"].items():
        snapshot = Path(prepared["inputs"][name])
        if name == "cleanup_manifest":
            assert snapshot == Path(source)
        else:
            assert snapshot != Path(source)
        assert snapshot.read_bytes() == Path(source).read_bytes()
        assert snapshot.stat().st_mode & 0o777 == 0o600
    assert prepared["outputs"] == original["outputs"]
    assert not (capabilities["directory"] / "onboarding-secrets.yaml").exists()


def test_real_preparation_retains_original_sops_lock_for_retirement_contention(
    capabilities, monkeypatch
):
    import subprocess

    helper = module()
    original_sops = Path(capabilities["intent"]["inputs"]["sops_file"])
    original_payload = original_sops.read_bytes()

    def decrypt(_sops, _age, output, _environment):
        output.write_bytes(capabilities["deployed_secrets"])
        output.chmod(0o600)

    monkeypatch.setattr(helper, "_decrypt", decrypt)
    prepared = helper.prepare_intent(**capabilities)
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import importlib.util, pathlib, sys; "
                "path=pathlib.Path(sys.argv[1]); "
                "spec=importlib.util.spec_from_file_location('retirement_holder', path); "
                "module=importlib.util.module_from_spec(spec); "
                "spec.loader.exec_module(module); "
                "locks=module.lock_paths(pathlib.Path(sys.argv[2]), sys.argv[3]); "
                "ctx=module._locks(locks); ctx.__enter__(); "
                "print('ready', flush=True); sys.stdin.buffer.read(1); "
                "ctx.__exit__(None, None, None)"
            ),
            str(ROOT / "scripts/retire-unbound-staging-client.py"),
            str(original_sops),
            prepared["client"],
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline() == "ready\n"
        with pytest.raises(
            helper.OnboardingError, match="^onboarding-finalization-refused$"
        ):
            helper.finalize(prepared, {}, clock=lambda: 1_800_000_000)
    finally:
        assert holder.stdin is not None
        holder.stdin.close()
        assert holder.wait(timeout=5) == 0

    assert original_sops.read_bytes() == original_payload
    assert all(not Path(path).exists() for path in prepared["outputs"].values())


def test_prepared_finalizer_refuses_post_snapshot_retirement_without_artifacts(
    capabilities, monkeypatch
):
    helper = module()
    original_sops = Path(capabilities["intent"]["inputs"]["sops_file"])

    def decrypt(_sops, _age, output, _environment):
        output.write_bytes(capabilities["deployed_secrets"])
        output.chmod(0o600)

    monkeypatch.setattr(helper, "_decrypt", decrypt)
    prepared = helper.prepare_intent(**capabilities)
    original_sops.write_bytes(b"retired synthetic ciphertext\n")
    original_sops.chmod(0o600)

    with pytest.raises(
        helper.OnboardingError, match="^onboarding-finalization-refused$"
    ):
        helper.finalize(prepared, {}, clock=lambda: 1_800_000_000)

    assert all(not Path(path).exists() for path in prepared["outputs"].values())


def test_first_finalization_refuses_same_bytes_replaced_source_inode(
    capabilities, monkeypatch
):
    helper = module()
    original_sops = Path(capabilities["intent"]["inputs"]["sops_file"])

    def decrypt(_sops, _age, output, _environment):
        output.write_bytes(capabilities["deployed_secrets"])
        output.chmod(0o600)

    monkeypatch.setattr(helper, "_decrypt", decrypt)
    prepared = helper.prepare_intent(**capabilities)
    original_inode = original_sops.stat().st_ino
    replacement = original_sops.with_name("same-bytes-replacement.yaml")
    replacement.write_bytes(original_sops.read_bytes())
    replacement.chmod(0o600)

    prepared["inputs"]["sops_source_file"] = str(replacement)
    with pytest.raises(
        helper.OnboardingError, match="^onboarding-finalization-refused$"
    ):
        helper.finalize(prepared, {}, clock=lambda: 1_800_000_000)
    assert all(not Path(path).exists() for path in prepared["outputs"].values())

    prepared["inputs"]["sops_source_file"] = str(original_sops)
    replacement.replace(original_sops)
    assert original_sops.stat().st_ino != original_inode

    with pytest.raises(
        helper.OnboardingError, match="^onboarding-finalization-refused$"
    ):
        helper.finalize(prepared, {}, clock=lambda: 1_800_000_000)

    assert all(not Path(path).exists() for path in prepared["outputs"].values())


def test_prepared_intent_refuses_malformed_source_identity(finalization):
    helper, intent, _state = finalization
    invalid = []

    missing = copy.deepcopy(intent)
    del missing["sops_source_identity"]["sha256"]
    invalid.append(missing)

    extra = copy.deepcopy(intent)
    extra["sops_source_identity"]["generation"] = 1
    invalid.append(extra)

    for key, value in (
        (
            "path",
            str(Path(intent["sops_source_identity"]["path"]).with_suffix(".other")),
        ),
        ("device", True),
        ("inode", 0),
        ("sha256", "A" * 64),
    ):
        candidate = copy.deepcopy(intent)
        candidate["sops_source_identity"][key] = value
        invalid.append(candidate)

    for candidate in invalid:
        with pytest.raises(helper.OnboardingError, match="^onboarding-intent-refused$"):
            helper.validate_intent(candidate)


def test_capability_snapshot_decrypts_with_real_sops_yaml(capabilities, tmp_path):
    import os

    roundtrip = load("sops_roundtrip", ROOT / "tests/unit/test_sops_roundtrip.py")
    roundtrip._require_binaries()
    plain = tmp_path / "fixture.yaml"
    plain.write_bytes(capabilities["deployed_secrets"])
    plain.chmod(0o600)
    encrypted = tmp_path / "fixture.sops.yaml"
    roundtrip._sops_encrypt(
        plain,
        encrypted,
        roundtrip.AGE_KEY,
        roundtrip._age_recipient(roundtrip.AGE_KEY),
    )
    inputs = capabilities["intent"]["inputs"]
    Path(inputs["sops_file"]).write_bytes(encrypted.read_bytes())
    Path(inputs["age_key_file"]).write_bytes(roundtrip.AGE_KEY.read_bytes())
    capabilities["environment"] = {
        key: os.environ[key] for key in ("PATH", "HOME") if key in os.environ
    }

    prepared = module().prepare_intent(**capabilities)

    assert Path(prepared["inputs"]["sops_file"]).read_bytes() == encrypted.read_bytes()
    assert prepared["outputs"] == capabilities["intent"]["outputs"]
    assert not (capabilities["directory"] / "onboarding-secrets.yaml").exists()
    assert all(not Path(path).exists() for path in prepared["outputs"].values())


@pytest.mark.parametrize(
    "case",
    [
        "address",
        "alias",
        "cohort",
        "sops-mismatch",
        "key-mismatch",
        "revoked",
        "unsafe-key",
        "symlink-key",
        "ephemeral-output",
        "cleanup-copy",
        "cleanup-replaced",
    ],
)
def test_capability_refusal_never_becomes_host_action(capabilities, monkeypatch, case):
    helper = module()
    if case == "address":
        capabilities["host"]["address"] = "192.0.2.99"
    elif case == "alias":
        capabilities["host"]["name"] = "foreign-node"
    elif case == "cohort":
        capabilities["memberships"] = ["vpn-device-full"]
    elif case == "key-mismatch":
        Path(capabilities["intent"]["inputs"]["awg_key_file"]).write_text(
            "B" * 43 + "=\n"
        )
    elif case == "unsafe-key":
        Path(capabilities["intent"]["inputs"]["awg_key_file"]).chmod(0o644)
    elif case == "symlink-key":
        key = Path(capabilities["intent"]["inputs"]["awg_key_file"])
        other = key.with_suffix(".other")
        key.rename(other)
        key.symlink_to(other)
    elif case == "ephemeral-output":
        capabilities["intent"]["outputs"]["binding"] = str(
            capabilities["directory"] / "lost-binding"
        )
    elif case in {"cleanup-copy", "cleanup-replaced"}:
        source = Path(capabilities["intent"]["inputs"]["cleanup_manifest"])
        copy_path = source.with_name("copied-cleanup.json")
        copy_path.write_bytes(source.read_bytes())
        copy_path.chmod(0o600)
        if case == "cleanup-copy":
            capabilities["intent"]["inputs"]["cleanup_manifest"] = str(copy_path)
        else:
            copy_path.replace(source)

    def decrypt(sops, age, output, environment):
        doc = yaml.safe_load(capabilities["deployed_secrets"])
        if case == "sops-mismatch":
            doc["foreign"] = True
        if case == "revoked":
            doc["client_registry"]["staging-client"]["status"] = "revoked"
            capabilities["deployed_secrets"] = yaml.safe_dump(doc).encode()
        output.write_text(yaml.safe_dump(doc))
        output.chmod(0o600)

    monkeypatch.setattr(helper, "_decrypt", decrypt)
    with pytest.raises(helper.OnboardingError, match="^onboarding-capability-refused$"):
        helper.prepare_intent(**capabilities)
    assert not (capabilities["directory"] / "onboarding-secrets.yaml").exists()
    assert all(
        not Path(path).exists() for path in capabilities["intent"]["outputs"].values()
    )


@pytest.fixture
def finalization(capabilities, monkeypatch):
    import hashlib
    import install_liveness_sentinel as installer
    import disposable_liveness_executor as executor

    helper = module()
    state = {"installs": 0, "reads": 0, "live": 0, "receipt": None}
    intent = copy.deepcopy(capabilities["intent"])
    source_sops = Path(intent["inputs"]["sops_file"])
    snapshot_sops = source_sops.with_name("prepared-sops-file.yaml")
    snapshot_sops.write_bytes(source_sops.read_bytes())
    snapshot_sops.chmod(0o600)
    intent["inputs"]["sops_source_file"] = str(source_sops)
    intent["inputs"]["sops_file"] = str(snapshot_sops)
    source_info = source_sops.stat()
    intent["sops_source_identity"] = {
        "path": str(source_sops),
        "device": source_info.st_dev,
        "inode": source_info.st_ino,
        "sha256": hashlib.sha256(source_sops.read_bytes()).hexdigest(),
    }
    config_path = Path(intent["outputs"]["liveness_config"])
    binding_path = Path(intent["outputs"]["binding"])
    registry_path = Path(intent["outputs"]["registry"])
    source = ("c" * 40, b"runner", b"engine")
    monkeypatch.setattr(installer, "_source_identity", lambda _root: source)

    def install(config, sid, client, registry, **kwargs):
        state["installs"] += 1
        assert config == config_path and registry == registry_path
        assert kwargs["stdin"].read() == "A" * 43 + "=\n"
        assert kwargs["environment"]["HOSTS"] == intent["host"]
        assert kwargs["environment"]["COHORTS"] == "device-full-staging"
        assert kwargs["read_awg_stdin"] is True
        target = json.loads(config.read_bytes())["sentinels"][0]["target"]
        provenance = {
            "controller_revision": source[0],
            "runner_sha256": hashlib.sha256(source[1]).hexdigest(),
            "client_generation_id": "00000000-0000-4000-8000-000000000001",
            "public_profile_digest": "e" * 64,
            "vantage": "external",
        }
        target.update(
            required_profiles=sorted(helper.PROFILES),
            source_revision=source[0],
            runner_sha256=provenance["runner_sha256"],
            public_profile_digest="e" * 64,
        )
        sentinel = intent["liveness"]["sentinels"][0]
        binding = {
            "profile": "vpn-liveness-fixture",
            "target_identity": target,
            "provenance": provenance,
            "generation_id": provenance["client_generation_id"],
            "sentinel": sid,
            "client": client,
            "cleanup_manifest_sha256": hashlib.sha256(
                Path(intent["inputs"]["cleanup_manifest"]).read_bytes()
            ).hexdigest(),
        }
        executor._write_new(binding_path, binding)
        entry = {
            "client": client,
            "ssh_target": sentinel["ssh_target"],
            "policy": sentinel["policy"],
            "vantage": sentinel["vantage"],
            "generation_id": provenance["client_generation_id"],
            "provenance": provenance,
            "required_profiles": sorted(helper.PROFILES),
            "target_identity": target,
            "executor_binding_sha256": executor.binding_digest(binding_path),
        }
        executor._write_new(
            registry_path, {"schema_version": 2, "sentinels": {sid: entry}}
        )
        state["receipt"] = {
            "generation_id": provenance["client_generation_id"],
            "status": "committed",
            "runner_sha256": provenance["runner_sha256"],
            "provenance": provenance,
            "target_identity": target,
        }
        return state["receipt"]

    def bound(*args, **kwargs):
        state["live"] += 1
        return executor._read_private(binding_path)[0]

    def receipt(*args, **kwargs):
        state["reads"] += 1
        return state["receipt"]

    monkeypatch.setattr(installer, "install", install)
    monkeypatch.setattr(installer, "_receipt", receipt)
    monkeypatch.setattr(executor, "load_bound_executor", bound)
    return helper, intent, state


def test_finalizer_publishes_real_epoch_and_reuses_exact_receipt_without_reinstall(
    finalization,
):
    helper, intent, state = finalization
    result = helper.finalize(intent, {}, clock=lambda: 1_800_000_000)
    assert result == Path(intent["outputs"]["promotion_config"])
    config = json.loads(result.read_bytes())
    assert config["target_identity"]["applied_at"] == 1_800_000_000
    assert config["executor"] == {
        "manifest": intent["outputs"]["executor_manifest"],
        "binding": intent["outputs"]["binding"],
    }
    before = {path: Path(path).read_bytes() for path in intent["outputs"].values()}
    assert helper.finalize(intent, {}, clock=lambda: 1_800_000_100) == result
    assert state["installs"] == 1
    assert state["reads"] == 1
    assert before == {
        path: Path(path).read_bytes() for path in intent["outputs"].values()
    }


def test_finalizer_interlocks_an_active_retirement_without_writes(finalization):
    import subprocess

    helper, intent, state = finalization
    sops_file = Path(intent["inputs"]["sops_source_file"])
    before = sops_file.read_bytes()
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import importlib.util, pathlib, sys; "
                "path=pathlib.Path(sys.argv[1]); "
                "spec=importlib.util.spec_from_file_location('retirement_holder', path); "
                "module=importlib.util.module_from_spec(spec); "
                "spec.loader.exec_module(module); "
                "locks=module.lock_paths(pathlib.Path(sys.argv[2]), sys.argv[3]); "
                "ctx=module._locks(locks); ctx.__enter__(); "
                "print('ready', flush=True); sys.stdin.buffer.read(1); "
                "ctx.__exit__(None, None, None)"
            ),
            str(ROOT / "scripts/retire-unbound-staging-client.py"),
            str(sops_file),
            intent["client"],
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline() == "ready\n"
        with pytest.raises(
            helper.OnboardingError, match="^onboarding-finalization-refused$"
        ):
            helper.finalize(intent, {}, clock=lambda: 1_800_000_000)
    finally:
        assert holder.stdin is not None
        holder.stdin.close()
        assert holder.wait(timeout=5) == 0

    assert sops_file.read_bytes() == before
    assert state["installs"] == 0
    assert all(not Path(path).exists() for path in intent["outputs"].values())


@pytest.mark.parametrize(
    "case",
    [
        "foreign-output",
        "changed-sops",
        "changed-sops-source",
        "foreign-receipt",
        "no-remote-receipt",
        "changed-target",
    ],
)
def test_finalizer_reuse_never_overwrites_foreign_or_unproven_generation(
    finalization, case
):
    helper, intent, state = finalization
    helper.finalize(intent, {}, clock=lambda: 1_800_000_000)
    if case == "foreign-output":
        Path(intent["outputs"]["promotion_config"]).write_text('{"foreign":true}')
    elif case == "changed-sops":
        Path(intent["inputs"]["sops_file"]).write_text("different ciphertext")
    elif case == "changed-sops-source":
        source = Path(intent["inputs"]["sops_source_file"])
        replacement = source.with_name("same-bytes-foreign-source.yaml")
        replacement.write_bytes(source.read_bytes())
        replacement.chmod(0o600)
        intent["inputs"]["sops_source_file"] = str(replacement)
    elif case == "foreign-receipt":
        state["receipt"] = dict(
            state["receipt"], generation_id="00000000-0000-4000-8000-000000000002"
        )
    elif case == "no-remote-receipt":
        state["receipt"] = None
    elif case == "changed-target":
        intent["target_identity"]["deployable_digest"] = "f" * 64
    before = {path: Path(path).read_bytes() for path in intent["outputs"].values()}
    with pytest.raises(
        helper.OnboardingError, match="^onboarding-finalization-refused$"
    ):
        helper.finalize(intent, {}, clock=lambda: 1_800_000_100)
    assert state["installs"] == 1
    assert before == {
        path: Path(path).read_bytes() for path in intent["outputs"].values()
    }


@pytest.mark.parametrize("drift", [None, "engine", "input"])
def test_deploy_controller_prepares_intent_before_any_checked_command(
    capabilities, monkeypatch, pinned_engines, drift
):
    helper = module()
    monkeypatch.setitem(sys.modules, "disposable_promotion", helper)
    controller = load("onboarding_deploy", ROOT / "scripts/deploy-controller.py")
    host = dict(capabilities["host"], transport="100.64.0.10", port=22)
    directory = capabilities["directory"]
    contexts = [
        {
            "user": "deploy",
            "host": "mac",
            "addr": source,
            "laddr": destination,
            "lport": 22,
        }
        for source, destination in (
            ("198.51.100.1", host["address"]),
            ("100.64.0.1", host["transport"]),
        )
    ]
    for variable, name, doc in (
        ("DEPLOY_SSH_CONTEXTS_FILE", "contexts.json", {host["name"]: contexts}),
        (
            "DEPLOY_PROMOTION_CONFIG_FILE",
            "promotions.json",
            {host["name"]: capabilities["intent"]},
        ),
        (
            "DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE",
            "failure-receipts.json",
            {host["name"]: str(directory / "baseline-failure.json")},
        ),
    ):
        path = directory / name
        path.write_text(json.dumps(doc))
        path.chmod(0o600)
        monkeypatch.setenv(variable, str(path))
    monkeypatch.setattr(controller, "bundle_manifest", lambda: ("b" * 64, {}))
    calls = []

    def decrypt(sops, age, output, environment):
        calls.append("decrypt")
        output.write_bytes(capabilities["deployed_secrets"])
        output.chmod(0o600)

    def checked(command, **kwargs):
        calls.append("validate")
        document = json.loads(Path(command[-1]).read_bytes())
        assert Path(document["inputs"]["awg_key_file"]).parent == directory
        helper.validate_intent(document)

    monkeypatch.setattr(helper, "_decrypt", decrypt)
    monkeypatch.setattr(controller, "checked", checked)
    runtime = dict(capabilities["intent"]["liveness"]["expected_runtime"])
    assert {"sing_box", "xray"} & runtime.keys()
    if drift == "engine":
        runtime = {key: "0.0.0" for key in ("sing_box", "xray") if key in runtime}
    environment = pinned_engines(runtime)
    review = {}
    alias = host["name"]
    result = controller.transaction_inputs(
        "deploy", [host], {"DEPLOYABLE_SOURCE_DIGEST": capabilities["intent"]["target_identity"]["deployable_digest"]},
        directory, ROOT, environment, memberships={alias: capabilities["memberships"]},
        deployed_secrets=capabilities["deployed_secrets"], review=review)
    assert calls == []
    path = Path(result[alias]["ssh_transaction_promotion_config_path"])
    assert not path.exists()
    if drift == "input":
        Path(capabilities["intent"]["inputs"]["age_key_file"]).write_bytes(b"changed fixture input")
    arguments = (review["promotions"][alias], host, capabilities["memberships"], path, ROOT,
                 environment, capabilities["deployed_secrets"], review["promotion_files"][alias])
    if drift:
        expected = ("onboarding capability refused: local-runtime-pin-mismatch" if drift == "engine"
                    else "promotion inputs changed during preparation")
        with pytest.raises(controller.DeployError, match=expected):
            controller.prepare_local_promotion(*arguments)
        assert calls == ["decrypt"]
        assert not path.exists()
        return
    controller.prepare_local_promotion(*arguments)
    assert calls == ["decrypt", "validate"]
    assert path.is_file()
    assert result[host["name"]]["ssh_transaction_failure_receipt_path"] == str(
        directory / "baseline-failure.json"
    )
    parent = directory.stat()
    assert result[host["name"]]["ssh_transaction_failure_receipt_parent_identity"] == {
        "device": parent.st_dev,
        "inode": parent.st_ino,
    }


def test_promotion_cli_accepts_intent_only_in_validation_mode(intent, tmp_path):
    import subprocess

    path = tmp_path / "intent.json"
    path.write_text(json.dumps(intent))
    path.chmod(0o600)
    command = [
        sys.executable,
        str(ROOT / "scripts/sshd-promotion-proof.py"),
        "--config",
        str(path),
    ]
    valid = subprocess.run(
        command + ["--validate-config"], capture_output=True, timeout=15
    )
    assert valid.returncode == 0, valid.stderr
    prove = subprocess.run(command, capture_output=True, timeout=15)
    assert prove.returncode != 0
    assert prove.stdout == b""
    assert not any(Path(path).exists() for path in intent["inputs"].values())


@pytest.mark.parametrize("boundary", ["epoch", "config", "executor-manifest"])
def test_interrupted_local_publication_reuses_original_epoch(
    finalization, monkeypatch, boundary
):
    import disposable_liveness_executor as executor

    helper, intent, state = finalization
    original = executor._write_new
    stop = {
        "epoch": "authority",
        "config": "liveness_config",
        "executor-manifest": "executor_manifest",
    }[boundary]

    def interrupted(path, value):
        original(path, value)
        if path == Path(intent["outputs"][stop]):
            raise OSError("fixture local publication interruption")

    monkeypatch.setattr(executor, "_write_new", interrupted)
    with pytest.raises(helper.OnboardingError):
        helper.finalize(intent, {}, clock=lambda: 1_800_000_000)
    assert state["installs"] == 0
    monkeypatch.setattr(executor, "_write_new", original)
    output = helper.finalize(intent, {}, clock=lambda: 1_800_000_100)
    assert (
        json.loads(output.read_bytes())["target_identity"]["applied_at"]
        == 1_800_000_000
    )
    assert state["installs"] == 1


def test_completed_reuse_does_not_reopen_key(finalization, monkeypatch):
    helper, intent, state = finalization
    helper.finalize(intent, {}, clock=lambda: 1_800_000_000)
    Path(intent["inputs"]["awg_key_file"]).unlink()
    helper.finalize(intent, {}, clock=lambda: 1_800_000_100)
    assert state["installs"] == 1 and state["reads"] == 1


def test_finalizer_rejects_existing_output_without_its_authority(finalization):
    helper, intent, state = finalization
    output = Path(intent["outputs"]["registry"])
    output.write_text('{"foreign":true}')
    output.chmod(0o600)
    before = output.read_bytes(), output.stat().st_ino
    with pytest.raises(helper.OnboardingError):
        helper.finalize(intent, {}, clock=lambda: 1_800_000_000)
    assert (output.read_bytes(), output.stat().st_ino) == before
    assert state["installs"] == 0
    assert not Path(intent["outputs"]["authority"]).exists()


@pytest.mark.parametrize("suffix", [".pending.json", ".lock"])
def test_intent_rejects_derived_registry_paths_aliasing_key(intent, suffix):
    intent["inputs"]["awg_key_file"] = intent["outputs"]["registry"] + suffix
    helper = module()
    with pytest.raises(helper.OnboardingError):
        helper.validate_intent(intent)


def test_intent_rejects_output_aliasing_the_shared_sops_project_lock(intent):
    intent["outputs"]["binding"] = intent["inputs"]["sops_file"] + ".new-client.lock"
    helper = module()
    with pytest.raises(helper.OnboardingError):
        helper.validate_intent(intent)


@pytest.mark.parametrize("case", ["expired", "invalid", "default-profile"])
def test_invalid_executor_manifest_refuses_before_decrypt(
    capabilities, monkeypatch, case
):
    import time

    helper = module()
    path = Path(capabilities["intent"]["inputs"]["executor_manifest"])
    doc = json.loads(path.read_bytes())
    if case == "expired":
        doc["created_at"] = int(time.time()) - 20
        doc["expires_at"] = int(time.time()) - 1
    elif case == "default-profile":
        doc["profile"] = "default"
    else:
        doc = {}
    path.write_text(json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n")
    calls = []
    monkeypatch.setattr(helper, "_decrypt", lambda *args: calls.append("decrypt"))
    with pytest.raises(helper.OnboardingError):
        helper.prepare_intent(**capabilities)
    assert calls == []


def test_baseline_real_dispatch_finalizes_before_first_rpc(
    finalization, tmp_path, monkeypatch
):
    helper, intent, state = finalization
    monkeypatch.setitem(sys.modules, "disposable_promotion", helper)
    fixtures = load(
        "baseline_fixture", ROOT / "tests/unit/test_sshd_baseline_controller.py"
    )
    request = fixtures.transaction_request.__wrapped__(tmp_path)
    alias = intent["target_identity"]["inventory_alias"]
    inventory = Path(request["inventory_path"])
    inventory.write_text(inventory.read_text().replace("node-a ", alias + " "))
    request["inventory_alias"] = alias
    request["target_identity"] = intent["target_identity"]
    Path(request["promotion_config_path"]).write_text(json.dumps(intent))
    controller = fixtures.module()
    calls = []

    def proof(root, path, environment):
        assert state["installs"] == 1
        assert path == Path(intent["outputs"]["promotion_config"])
        calls.append("fresh-proof")
        return fixtures.proof_receipt(request)

    def rpc(host, known, action, payload, environment):
        assert calls == ["fresh-proof"]
        assert state["installs"] == 1
        assert action == "prepare"
        calls.append("prepare")
        return {"status": "unchanged"}

    assert controller.execute(request, {}, proof=proof, rpc=rpc, clock=lambda: 100) == {
        "status": "unchanged"
    }
    assert calls == ["fresh-proof", "prepare"]


def test_plaintext_cleanup_failure_refuses_without_private_exception_context(
    capabilities, monkeypatch
):
    import traceback

    helper = module()
    plaintext = capabilities["directory"] / "onboarding-secrets.yaml"
    original_unlink = Path.unlink
    continuation = []

    def decrypt(sops, age, output, environment):
        output.write_bytes(capabilities["deployed_secrets"])
        output.chmod(0o600)

    def fail_unlink(path, *args, **kwargs):
        if path == plaintext:
            raise OSError(
                "private fault "
                + str(path)
                + " "
                + capabilities["deployed_secrets"].decode()
            )
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(helper, "_decrypt", decrypt)
    monkeypatch.setattr(Path, "unlink", fail_unlink)
    with pytest.raises(helper.OnboardingError) as caught:
        result = helper.prepare_intent(**capabilities)
        continuation.append(result)
    assert continuation == []
    assert str(caught.value) == "onboarding-cleanup-incomplete"
    assert caught.value.__suppress_context__ is True
    rendered = "".join(traceback.format_exception(caught.value))
    assert str(plaintext) not in rendered
    assert capabilities["deployed_secrets"].decode() not in rendered
    assert plaintext.read_bytes() == capabilities["deployed_secrets"]
    assert plaintext.stat().st_mode & 0o777 == 0o600
    assert all(
        not Path(path).exists() for path in capabilities["intent"]["outputs"].values()
    )


def ci_intent(value, cohort='ci-p0p1p2'):
    """Convert the existing private lifecycle fixture to a typed CI profile."""
    from ci_deployment import CI_PROFILES
    value = copy.deepcopy(value)
    value['cohort'] = cohort
    value['inputs'] = {k: v for k, v in value['inputs'].items()
                       if k not in {'awg_key_file', 'executor_manifest'}}
    value['outputs'] = {k: v for k, v in value['outputs'].items()
                        if k not in {'binding', 'executor_manifest'}}
    value['liveness']['policies'][0]['required_profiles'] = CI_PROFILES[cohort]
    sentinel = value['liveness']['sentinels'][0]
    sentinel['ssh_target'] = 'ci-liveness'
    for key in ('ssh_transport_host', 'ssh_host_key_alias', 'awg_target'):
        sentinel.pop(key, None)
    return value


@pytest.mark.parametrize('cohort', ['ci-p0', 'ci-p0p1', 'ci-p0p1p2', 'ci-p0p4', 'ci-p0p5'])
def test_ci_intent_exact_profile_without_awg_or_fake_epoch(intent, cohort):
    value = ci_intent(intent, cohort)
    assert module().validate_intent(value) == value
    assert 'applied_at' not in value['target_identity']


@pytest.mark.parametrize('case', ['profile', 'sentinel', 'transport', 'vantage', 'extra-awg', 'epoch'])
def test_ci_intent_refuses_unbound_or_partial_proof(intent, case):
    value = ci_intent(intent)
    sentinel = value['liveness']['sentinels'][0]
    if case == 'profile':
        value['liveness']['policies'][0]['required_profiles'] = ['p0-reality']
    elif case == 'sentinel':
        sentinel['ssh_target'] = 'other-host'
    elif case == 'transport':
        sentinel.update(ssh_transport_host='192.0.2.123', ssh_host_key_alias='ci-liveness')
    elif case == 'vantage':
        sentinel['vantage'] = 'filtered'
    elif case == 'extra-awg':
        value['inputs']['awg_key_file'] = '/private/extra-key'
    else:
        sentinel['target']['applied_at'] = 1234
    helper = module()
    with pytest.raises(helper.OnboardingError):
        helper.validate_intent(value)


def test_ci_capability_snapshot_keeps_real_ciphertext_and_cleanup_binding(capabilities, monkeypatch):
    helper = module()
    capabilities['intent'] = ci_intent(capabilities['intent'])
    capabilities['memberships'] = ['vpn-ci-p0p1p2']
    def decrypt(sops, age, output, environment):
        output.write_bytes(capabilities['deployed_secrets'])
        output.chmod(0o600)
    monkeypatch.setattr(helper, '_decrypt', decrypt)
    prepared = helper.prepare_intent(**capabilities)
    assert set(prepared['inputs']) == helper.CI_INPUTS | {'sops_source_file'}
    assert prepared['inputs']['cleanup_manifest'] == capabilities['intent']['inputs']['cleanup_manifest']
    assert prepared['sops_source_identity']['sha256'] == __import__('hashlib').sha256(
        Path(prepared['inputs']['sops_file']).read_bytes()).hexdigest()


def test_ci_finalizer_uses_native_ssh_installer_and_exact_receipt_on_retry(finalization, monkeypatch):
    import hashlib
    import install_liveness_sentinel as installer
    import disposable_liveness_executor as executor
    helper, original, state = finalization
    value = ci_intent(original)
    calls = []
    receipt = {}
    def install(config, sid, client, registry, **kwargs):
        assert set(kwargs) == {'environment', 'server_ipv4'}
        assert kwargs['server_ipv4'] == '192.0.2.10'
        assert kwargs['environment']['COHORTS'] == value['cohort']
        calls.append('native-ssh-installer')
        target = json.loads(config.read_bytes())['sentinels'][0]['target']
        provenance = {'controller_revision': 'c' * 40, 'runner_sha256': hashlib.sha256(b'runner').hexdigest(),
                      'client_generation_id': '00000000-0000-4000-8000-000000000001',
                      'public_profile_digest': 'e' * 64, 'vantage': 'external'}
        target.update(required_profiles=['p0-reality', 'p1-xhttp', 'p2-hysteria2'], source_revision='c' * 40,
                      runner_sha256=provenance['runner_sha256'], public_profile_digest='e' * 64)
        sentinel = value['liveness']['sentinels'][0]
        entry = {'client': client, 'ssh_target': sentinel['ssh_target'], 'policy': sentinel['policy'],
                 'vantage': 'external', 'generation_id': provenance['client_generation_id'], 'provenance': provenance,
                 'required_profiles': target['required_profiles'], 'target_identity': target}
        executor._write_new(registry, {'schema_version': 2, 'sentinels': {sid: entry}})
        receipt.update(generation_id=entry['generation_id'], status='committed', runner_sha256=target['runner_sha256'],
                       provenance=provenance, target_identity=target)
        return receipt
    monkeypatch.setattr(installer, 'install', install)
    monkeypatch.setattr(installer, '_receipt', lambda *a, **kw: dict(receipt))
    output = helper.finalize(value, {}, clock=lambda: 1_800_000_001)
    proof = json.loads(output.read_bytes())
    assert 'executor' not in proof
    assert proof['target_identity']['applied_at'] == 1_800_000_001
    assert helper.finalize(value, {}, clock=lambda: 1_800_000_002) == output
    assert calls == ['native-ssh-installer']
    receipt['generation_id'] = '00000000-0000-4000-8000-000000000002'
    with pytest.raises(helper.OnboardingError):
        helper.finalize(value, {}, clock=lambda: 1_800_000_003)
