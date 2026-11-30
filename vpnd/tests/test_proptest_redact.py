import base64
import os
import re
import string
from hypothesis import example, given, settings, strategies as st
import pytest
from vpnd.commands.doctor import redact_secrets

ascii_text = st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=40)
VALUE = "<redacted: secret value>"


def plain(line):
    """No secrets path and none of the secret-value shapes that doctor documents.

    A broader description than the redactor's: any URL scheme, any /sub/
    segment, an age identity prefix, or a 36-character run of the base64,
    base64url and UUID alphabets (a UUID is 36 characters, the keys 43).
    """
    return not (
        ("/tmp/vpn-" in line and ".secrets.yaml" in line)
        or any(marker in line for marker in ("://", "/sub/", "AGE-SECRET-KEY-1"))
        or re.search(r"[0-9A-Za-z+/_=-]{36}", line)
    )


def mixed_case(value):
    return any(c.isupper() for c in value) and any(c.islower() for c in value)


key_bytes = st.binary(min_size=32, max_size=32)
secret_shapes = st.one_of(
    st.uuids().map(str),
    key_bytes.map(lambda raw: base64.b64encode(raw).decode()).filter(mixed_case),
    key_bytes.map(lambda raw: base64.urlsafe_b64encode(raw).decode().rstrip("=")).filter(
        mixed_case
    ),
    st.text(alphabet=string.ascii_uppercase + string.digits, min_size=58, max_size=58).map(
        lambda tail: "AGE-SECRET-KEY-1" + tail
    ),
    st.builds(
        "{}://{}".format,
        st.sampled_from(["vless", "hysteria2", "naive+https", "amneziawg", "ripdpi", "sing-box"]),
        st.text(
            alphabet=st.characters(
                min_codepoint=33, max_codepoint=126, blacklist_characters="\"'<>"
            ),
            min_size=1,
            max_size=60,
        ),
    ),
# A link payload must not also spell the secrets path that the tests pass.
).filter(lambda value: "/tmp/vpn-" not in value and "/nonexistent" not in value)
path = st.lists(
    st.sampled_from(["runtime", "space dir", "O'Brien", "данные", "line\nbreak", "tab\tpath"]),
    min_size=1,
    max_size=4,
).map(lambda parts: "/" + "/".join(parts) + "/vpn-test.secrets.yaml")


@example("prefix", "test", "\x0bsensitive suffix")
@example("prefix", "test", "\x0csensitive suffix")
@example("prefix", "test", "\x1csensitive suffix")
@example("prefix", "test", "\x1dsensitive suffix")
@example("prefix", "test", "\x1esensitive suffix")
@example("prefix", "test", "\x1fsensitive suffix")
@example("prefix", "test", "\rsensitive suffix")
@example("prefix", "test", "\x85sensitive suffix")
@example("prefix", "test", "\u2028sensitive suffix")
@example("prefix", "test", "\u2029sensitive suffix")
@settings(max_examples=256)
@given(ascii_text, st.from_regex(r"[a-z][a-z0-9-]{0,15}", fullmatch=True), ascii_text)
# Rust test: vpnd/tests/proptest_redact.rs::redact_masks_any_historical_default_path
def test_redact_masks_any_historical_default_path(prefix, env, suffix):
    assert (
        redact_secrets(prefix + "/tmp/vpn-" + env + ".secrets.yaml" + suffix, "")
        == "<redacted: secrets file path>"
    )


@settings(max_examples=256)
@given(ascii_text, path, ascii_text)
# Rust test: vpnd/tests/proptest_redact.rs::redact_masks_resolved_non_tmp_paths
def test_redact_masks_resolved_non_tmp_paths(prefix, resolved, suffix):
    assert redact_secrets(prefix + resolved + suffix, resolved) == "<redacted: secrets file path>"


@pytest.fixture(scope="module")
def linked_runtime(tmp_path_factory):
    """A runtime directory reached through a symlink, as macOS /var reaches /private/var."""
    base = tmp_path_factory.mktemp("darwin")
    (base / "private/var/folders/ab/T/vpn-provision-501").mkdir(parents=True)
    (base / "var").symlink_to(base / "private/var")
    return str(base / "var/folders/ab/T/vpn-provision-501")


@settings(max_examples=128)
@given(
    ascii_text,
    st.from_regex(r"[a-z][a-z0-9-]{0,15}", fullmatch=True),
    st.sampled_from(["configured", "resolved", "doubled", "runtime"]),
    ascii_text,
)
def test_redact_masks_every_macos_runtime_spelling(linked_runtime, prefix, env, spelling, suffix):
    name = f"/vpn-{env}.secrets.yaml"
    head, tail = os.path.split(linked_runtime)
    printed = {
        "configured": linked_runtime + name,
        "resolved": os.path.realpath(linked_runtime) + name,
        # A shell that joins "$TMPDIR/" (with its trailing slash) and the directory name.
        "doubled": head + "//" + tail + name,
        # A decrypt temporary file beside the plaintext.
        "runtime": linked_runtime + f"/.vpn-{env}.secrets.tmp",
    }[spelling]
    assert redact_secrets(prefix + printed + suffix, linked_runtime + name) == (
        "<redacted: secrets file path>"
    )


# Original proptest seeds aed5d54c835bc73723993ccb8c74718eab32fde0570748a14a1f3501922a97f3
# and f64d329836cd234aaa193c97be4d731753d12941dbb15d811a15017f9d6a00f4 both shrink to ['', ''].
@example(["", ""], False)
@example(["", ""], True)
@settings(max_examples=256)
@given(
    st.lists(
        st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=80).filter(
            plain
        ),
        max_size=9,
    ),
    st.booleans(),
)
# Rust test: vpnd/tests/proptest_redact.rs::redact_preserves_non_secret_lines
def test_redact_preserves_non_secret_lines(lines, trailing_newline):
    value = "\n".join(lines) + ("\n" if trailing_newline else "")
    assert redact_secrets(value, "/nonexistent/resolved.secrets.yaml") == value


plain_text = ascii_text.filter(plain)


@settings(max_examples=256)
@given(plain_text, secret_shapes, plain_text)
def test_redact_masks_every_secret_value_shape(prefix, value, suffix):
    line = f"{prefix} {value} {suffix}"
    assert redact_secrets(line, "/nonexistent/vpn-test.secrets.yaml") == f"{prefix} {VALUE} {suffix}"


@settings(max_examples=256)
@given(plain_text, st.text(alphabet=string.ascii_letters + string.digits + "_-", min_size=1))
def test_redact_masks_the_subscription_token_and_keeps_its_url(prefix, token):
    line = f"{prefix} https://sub.example.com/sub/{token} 200"
    assert redact_secrets(line, "/nonexistent/vpn-test.secrets.yaml") == (
        f"{prefix} https://sub.example.com/sub/{VALUE} 200"
    )


def test_redaction_uses_lf_boundaries_and_preserves_historical_crlf():
    marker = "<redacted: secrets file path>"
    path = "/tmp/vpn-old.secrets.yaml"
    for separator in [
        "\v",
        "\f",
        "\x1c",
        "\x1d",
        "\x1e",
        "\x1f",
        "\r",
        "\u0085",
        "\u2028",
        "\u2029",
    ]:
        line = "prefix" + separator + path + separator + "sensitive suffix"
        assert redact_secrets(line, "/different/current") == marker
        assert redact_secrets(line + "\n", "/different/current") == marker + "\n"
    assert (
        redact_secrets("before\n" + path + "\r\nafter\n", "/different/current")
        == "before\n" + marker + "\r\nafter\n"
    )
    # Resolved-path removal precedes fallback scanning and removes a CR that
    # belongs to the same LF-delimited line, matching the original algorithm.
    assert (
        redact_secrets("before\n" + path + "\r\nafter\n", path) == "before\n" + marker + "\nafter\n"
    )
    for value in [
        "",
        "\n",
        "\n\n",
        "plain",
        "plain\n",
        "plain\r",
        "plain\r\n",
        "plain\vtext",
        "plain\u2028text",
    ]:
        assert redact_secrets(value, "/different/current") == value
