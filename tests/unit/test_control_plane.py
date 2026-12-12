import json
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from device_lifecycle import Lifecycle
from device_lifecycle_io import load_manifest
from operation_store import OperationConflict, dispatch
from test_device_lifecycle import operation as operation, service as service, tls_server as tls_server
from test_device_lifecycle_io import manifest as manifest
from test_device_migration_io import plan as plan


ROOT = Path(__file__).resolve().parents[2]


def cli(*args):
    return subprocess.run([sys.executable, "scripts/vpnd-cli.py", *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=25)


def profile(manifest):
    value, path = manifest
    for key in ("action", "device", "id"):
        del value[key]
    for key in ("expires", "output"):
        del value["delivery"][key]
    path.write_text(json.dumps(value))
    return path


@pytest.mark.parametrize("action", ["issue", "refresh", "rotate", "replace", "revoke"])
def test_fleet_request_uses_lifecycle_admission_and_never_overwrites(manifest, action, monkeypatch):
    fleet = profile(manifest)
    target = fleet.parent / "request.json"
    output = fleet.parent / "artifact.json"
    args = ["device", action, "tablet", "--fleet", fleet, "--manifest", target]
    if action not in {"revoke", "refresh"}:
        args += ["--out", output, "--expires", "2035-06-01"]
    monkeypatch.setenv("DEVICE_APPROVAL", "unrelated")
    monkeypatch.setenv("DEVICE_OUTPUT", "unrelated")
    monkeypatch.setenv("MAKEFILES", str(fleet))
    result = cli(*args)
    assert result.returncode == 0, result.stderr
    request = load_manifest(target)
    assert request["id"] == json.loads(result.stdout)["operation_id"]
    assert request["action"] == action and request["device"] == "tablet"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert not output.exists()
    if action == "revoke":
        assert request["delivery"] is None
    elif action == "refresh":
        assert request["delivery"]["output"] is None
    else:
        assert request["delivery"]["output"] == str(output)
        assert request["delivery"]["expires"] == "2035-06-01T00:00:00Z"
    assert str(fleet) not in result.stderr and str(output) not in result.stderr
    original = target.read_bytes()
    assert cli(*args).returncode != 0
    assert target.read_bytes() == original


@pytest.mark.parametrize("fault", ["duplicate", "unknown", "permissions", "unsafe-name", "output-collision"])
def test_invalid_request_does_not_leave_a_manifest(manifest, fault):
    fleet = profile(manifest)
    target = fleet.parent / "request.json"
    name = "tablet"
    if fault == "duplicate":
        fleet.write_text('{"schema_version":1,' + fleet.read_text()[1:])
    elif fault == "unknown":
        fleet.write_text('{"device":"other",' + fleet.read_text()[1:])
    elif fault == "permissions":
        fleet.chmod(0o644)
    elif fault == "unsafe-name":
        name = "$(untrusted)"
    output = target if fault == "output-collision" else fleet.parent / "artifact.json"
    result = cli("device", "issue", name, "--fleet", fleet, "--manifest", target, "--out", output)
    assert result.returncode != 0 and not target.exists()
    assert str(fleet) not in result.stderr


def test_cli_explains_reviewed_actions_without_loading_private_inputs(tmp_path):
    path = tmp_path / "absent"
    for group, action, goal in [
        ("operation", "verify", "device-lifecycle"),
        ("operation", "resume", "device-lifecycle"),
        ("recovery", "status", "recovery"),
    ]:
        result = cli(group, action, "--explain", "--manifest", path)
        assert result.returncode == 0 and f"make {goal}" in result.stderr
        assert str(path) not in result.stderr
    assert not path.exists()
    assert cli("operation", "prepare", "--manifest", path).returncode != 0
    assert cli("operation", "prepare", "--manifest", path, "--approve", "wrong").returncode != 0


def test_node_and_fleet_commands_enforce_review_boundaries(tmp_path):
    plan = tmp_path / "provision.tfplan"
    plan_result = cli("fleet", "plan", "--explain", "--plan", plan)
    assert plan_result.returncode == 0 and "make init" in plan_result.stderr
    assert "make plan" in plan_result.stderr and "make apply" not in plan_result.stderr
    failed = cli("fleet", "apply", "--env", "test", "--explain", "--plan", plan,
                 "--approve", "upcloud/prod:" + "a" * 64)
    assert failed.returncode != 0 and "make apply" not in failed.stderr
    applied = cli("fleet", "apply", "--env", "test", "--provider", "upcloud", "--explain",
                  "--plan", plan, "--approve", "upcloud/test:" + "a" * 64)
    assert applied.returncode == 0 and "make apply" in applied.stderr and str(plan) not in applied.stderr
    assert not plan.exists()
    sequence = cli("node", "provision", "--explain")
    assert sequence.returncode == 0
    assert [line.split()[2] for line in sequence.stderr.splitlines() if line.startswith("→ make")] == [
        "init", "plan", "apply", "inventory"]
    refused = subprocess.run([sys.executable, "scripts/vpnd-cli.py", "node", "retire", "--yes"],
                             cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    assert refused.returncode != 0 and "interactive confirmation" in refused.stderr
    assert "make destroy" not in refused.stderr
    replacement = cli("node", "replace", "--green-env", "green", "--green-sops", plan,
                      "--migration", tmp_path / "move.json", "--dry-run", "--explain")
    assert replacement.returncode == 0 and "DRY_RUN=1" in replacement.stderr
    assert str(plan) not in replacement.stderr
    piped = subprocess.run(
        [sys.executable, "scripts/vpnd-cli.py", "node", "replace", "--green-env", "green",
         "--green-sops", plan, "--migration", tmp_path / "move.json", "--yes"],
        cwd=ROOT, input="yes\n", capture_output=True, text=True, timeout=10)
    assert piped.returncode != 0 and "replacement requires interactive confirmation" in piped.stderr
    assert "make blue-green" not in piped.stderr


def test_verification_is_independent_of_completion_and_cannot_consume_a_new_id(operation):
    path = Path(operation.journal_path)
    directory = path.parent / ".device-operations"
    review = dispatch(operation, "plan", None)
    assert not directory.exists()
    with pytest.raises(ValueError):
        dispatch(operation, "verify", None)
    dispatch(operation, "prepare", review["approval"])
    assert dispatch(operation, "run", None)["phase"] == "complete"
    original = path.read_bytes()
    operation.io.probe_state = "unknown"
    with pytest.raises(ValueError):
        dispatch(operation, "verify", None)
    status = dispatch(operation, "status", None)
    assert status["phase"] == "complete"
    assert status["last_verification"]["verified"] is False
    assert status["last_verification"]["observed_at"]
    operation.io.probe_state = None
    assert dispatch(operation, "verify", None)["verified"] is True
    assert dispatch(operation, "status", None)["last_verification"]["verified"] is True
    assert path.read_bytes() == original
    entry = directory / (operation.manifest["id"] + ".json")
    assert stat.S_IMODE(entry.stat().st_mode) == 0o600
    assert operation.name.encode() not in entry.read_bytes()
    with pytest.raises(OperationConflict, match="already-used"):
        dispatch(operation, "prepare", review["approval"])
    operation.io.probe_state = "unknown"
    with pytest.raises(ValueError, match="native-probe"):
        dispatch(operation, "verify", None)
    operation.io.probe_state = None
    revoke = Lifecycle(dict(operation.manifest, id="22222222-2222-4222-8222-222222222222",
                            action="revoke", delivery=None), operation.io)
    approval = dispatch(revoke, "plan", None)["approval"]
    dispatch(revoke, "prepare", approval)
    assert dispatch(revoke, "run", None)["phase"] == "complete"
    grants = revoke.snapshots()["upcloud:prod"]["rows"]
    assert len(grants) == 1 and all(row["revoked"] for row in grants.values())
    assert dispatch(operation, "status", None)["last_verification"]["verified"] is False
    operation.manifest_digest = "0" * 64
    with pytest.raises(OperationConflict, match="identity-conflict"):
        dispatch(operation, "status", None)


@pytest.mark.parametrize("probe_fails", [False, True])
def test_resume_after_encrypted_completion_and_lost_index_write(operation, monkeypatch, probe_fails):
    import operation_store

    approval = dispatch(operation, "plan", None)["approval"]
    dispatch(operation, "prepare", approval)
    def interrupted(*args, **kwargs):
        raise OSError("index write interrupted")
    with monkeypatch.context() as patch:
        patch.setattr(operation_store, "write_private", interrupted)
        with pytest.raises(OSError, match="index write interrupted"):
            dispatch(operation, "run", None)
    sealed = Path(operation.journal_path).read_bytes()
    resumed = Lifecycle(operation.manifest, operation.io)
    assert dispatch(resumed, "status", None)["phase"] == "complete"
    if probe_fails:
        operation.io.probe_state = "unknown"
        with pytest.raises(ValueError, match="native-probe"):
            dispatch(resumed, "resume", None)
    else:
        assert dispatch(resumed, "resume", None)["verified"]
    status = dispatch(resumed, "status", None)
    assert status["last_verification"]["verified"] is not probe_fails
    assert status["last_verification"]["observed_at"]
    assert status["phase"] == "complete" and Path(operation.journal_path).read_bytes() == sealed
    with operation_store.index(resumed, write=False) as parent:
        assert operation_store.read(parent, resumed)["completed"] is True


@pytest.mark.parametrize("fault", ["directory", "symlink", "file", "hardlink"])
def test_unsafe_store_stops_before_preparation(operation, fault):
    approval = dispatch(operation, "plan", None)["approval"]
    path = Path(operation.journal_path)
    original = path.read_bytes()
    directory = path.parent / ".device-operations"
    directory.mkdir(mode=0o700)
    entry = directory / (operation.manifest["id"] + ".json")
    if fault == "directory":
        directory.chmod(0o755)
    elif fault == "symlink":
        entry.symlink_to(path)
    elif fault == "file":
        entry.touch()
        entry.chmod(0o644)
    else:
        entry.hardlink_to(path)
    with pytest.raises((ValueError, OSError)):
        dispatch(operation, "prepare", approval)
    assert path.read_bytes() == original


def test_index_move_during_write_cannot_redirect_records(operation):
    from operation_store import index, record

    root = Path(operation.journal_path).parent
    directory = root / ".device-operations"
    other = root / "unrelated"
    other.mkdir(mode=0o700)
    with index(operation, write=True) as parent:
        directory.rename(root / "original")
        directory.symlink_to(other, target_is_directory=True)
        with pytest.raises(OperationConflict, match="store-changed"):
            record(parent, operation)
    assert not list(other.iterdir())
