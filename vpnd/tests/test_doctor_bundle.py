import base64
import uuid
from vpnd.commands.doctor import redact_secrets, render_step_section

VALUE = "<redacted: secret value>"


def test_redact_masks_secret_values_and_keeps_diagnostics():
    client_id = str(uuid.UUID(int=0x123E4567E89B42D3A456426614174000))
    awg = base64.b64encode(bytes(range(32))).decode()
    x25519 = base64.urlsafe_b64encode(bytes(range(200, 232))).decode().rstrip("=")
    identity = "AGE-SECRET-KEY-1" + "Q" * 58
    link = f"vless://{client_id}@203.0.113.5:443?security=reality&pbk={x25519}&sid=0123abcd#phone"
    for value, expected in [
        (f"client {client_id} ok", f"client {VALUE} ok"),
        (f"PrivateKey = {awg}\n", f"PrivateKey = {VALUE}\n"),
        (f"reality {x25519}.", f"reality {VALUE}."),
        (f"age {identity}", f"age {VALUE}"),
        (f'"{link}"', f'"{VALUE}"'),
        (f"ripdpi://import?sub=https%3A%2F%2Fh%2Fsub%2F{x25519} next", f"{VALUE} next"),
        ("amneziawg://" + base64.urlsafe_b64encode(b"[Interface]\n" * 9).decode(), VALUE),
        (f"GET https://sub.example.com:8444/sub/{x25519[:20]} 200", f"GET https://sub.example.com:8444/sub/{VALUE} 200"),
    ]:
        assert redact_secrets(value, "/nonexistent/vpn-test.secrets.yaml") == expected
    diagnostics = (
        "commit 3f2a9c1e5b7d4a6f8e0c2b4d6f8a0c2e4b6d8f0a (3f2a9c1)\n"
        "2026-11-30T09:49:23Z IP=203.0.113.5 provider=upcloud env=prod\n"
        "sha256:" + "ab" * 32 + " fleet_rotation_liveness_probe_window_second\n"
        'vpn_burn_reachable{provider="upcloud",env="prod",node="node-1"} 1\n'
        "Linux node-1 6.8.0-45-generic #45-Ubuntu SMP x86_64 GNU/Linux\n"
        # A changed host key after a node is recreated on the same address.
        "host key SHA256:" + awg.rstrip("=") + " changed\n"
        # Another user's runtime directory shares only a prefix.
        "socket /run/user/10001/bus\n"
    )
    assert redact_secrets(diagnostics, "/run/user/1000/vpn-test.secrets.yaml") == diagnostics


# Rust test: vpnd/tests/doctor_bundle.rs::redact_masks_historical_default_tmp_path
def test_redact_masks_historical_default_tmp_path():
    text = "a\nSECRETS_FILE=/tmp/vpn-prod.secrets.yaml\nz\n"
    assert redact_secrets(text, "") == "a\n<redacted: secrets file path>\nz\n"
    value = redact_secrets(
        "loading /tmp/vpn-prod.secrets.yaml for client phone",
        "/cache/vpn-provision/vpn-prod.secrets.yaml",
    )
    assert value == "<redacted: secrets file path>" and "/tmp/vpn-" not in value


# Rust test: vpnd/tests/doctor_bundle.rs::redact_masks_resolved_path_outside_tmp
def test_redact_masks_resolved_path_outside_tmp():
    path = "/Users/op/Library/Caches/vpn-provision/vpn-prod.secrets.yaml"
    assert (
        redact_secrets("safe\nuse " + path + " now\nnext\n", path)
        == "safe\n<redacted: secrets file path>\nnext\n"
    )
    value = redact_secrets("reading secrets from " + path + " (env=prod)", path)
    assert value == "<redacted: secrets file path>" and "Library/Caches" not in value


# Rust test: vpnd/tests/doctor_bundle.rs::redact_leaves_innocent_lines_unchanged
def test_redact_leaves_innocent_lines_unchanged():
    text = "healthy\n/tmp/innocent.yaml\n\n"
    assert redact_secrets(text, "/nonexistent") == text


# Rust test: vpnd/src/commands/doctor.rs::healthy_section_renders_invocation_and_stdout
def test_healthy_section_renders_invocation_and_stdout():
    value = render_step_section("make fleet-status", "all green\n", "", False)
    assert value.startswith("### make fleet-status\n\n") and "Failed" not in value
    assert "```\nall green\n```" in value and "stderr:" not in value


# Rust test: vpnd/src/commands/doctor.rs::failed_section_marks_failure_and_keeps_both_streams
def test_failed_section_marks_failure_and_keeps_both_streams():
    value = render_step_section("make burn-check", "partial stdout\n", "IP is burned\n", True)
    assert (
        "**Failed**" in value
        and "```\npartial stdout\n```" in value
        and "stderr:\n\n```\nIP is burned\n```" in value
    )
    assert value.index("partial stdout") < value.index("IP is burned")


# Rust test: vpnd/src/commands/doctor.rs::capture_failure_section_records_the_error_without_streams
def test_capture_failure_section_records_the_error_without_streams():
    value = render_step_section("make fleet-status", "", "(capture failed: boom)", True)
    assert "**Failed**" in value and "(capture failed: boom)" in value
