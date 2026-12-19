"""Keep sensitive operator identifiers and forbidden labels out of git."""

import base64
import gzip
import json
import ipaddress
import re
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SELF = Path(__file__).relative_to(ROOT).as_posix()
ENCRYPTED_FIXTURES = {"tests/fixtures/secrets-sample.sops.yaml"}
FORBIDDEN_HEX = (
    "726f7374656c65636f6d", "6265656c696e65", "6d656761666f6e", "6d7473",
    "72746b", "726f73746f76", "697a686576736b", "726567696d652d6c616e6473636170652f77696b69",
    "63656e736f72736869702d627970617373207661756c74", "736f757263655f77696b695f7061676573",
    "77696b692070616765", "6f6273696469616e", "2f77696b692f636f6e63657074732f",
    "63656e736f72736869702d6279706173732f",
)
FORBIDDEN = tuple(bytes.fromhex(value).decode("ascii") for value in FORBIDDEN_HEX)
RESEARCH_DOCS = (
    "docs/research/android-client.md",
    "docs/research/ios-client.md",
    "docs/research/ios-split-routing.md",
)


def _should_scan(relative: str) -> bool:
    """Exclude this policy corpus and random encrypted data from content checks."""
    return bool(relative) and relative != SELF and relative not in ENCRYPTED_FIXTURES


def _read_tracked_content(path: Path) -> str:
    """Read the tracked blob shape without following repository symlinks."""
    if path.is_symlink():
        return path.readlink().as_posix().lower()
    if path.suffix == ".gz":
        return gzip.decompress(path.read_bytes()).decode("utf-8").lower()
    if path.name == "package-lock.json":
        def semantic_fields(value):
            integrity = value.get("integrity")
            if isinstance(integrity, str):
                match = re.fullmatch(r"(sha256|sha384|sha512)-([A-Za-z0-9+/]+={0,2})", integrity)
                if match:
                    try:
                        digest = base64.b64decode(match[2], validate=True)
                    except ValueError:
                        digest = b""
                    if len(digest) == {"sha256": 32, "sha384": 48, "sha512": 64}[match[1]]:
                        value.pop("integrity")
            return value
        return json.dumps(json.loads(path.read_text(), object_hook=semantic_fields)).lower()
    text = path.read_text(errors="ignore")
    if path.name == ".terraform.lock.hcl":
        text = re.sub(r'"(?:h1|zh):[A-Za-z0-9+/]+=*"', '""', text)
    return text.lower()


def test_policy_excludes_its_corpus_and_encrypted_secret_fixtures():
    assert not _should_scan(SELF)
    assert not _should_scan("tests/fixtures/secrets-sample.sops.yaml")
    assert _should_scan("secrets/prod.secrets.sops.yaml")
    assert _should_scan("docs/reference/architecture.md")


def test_policy_reads_a_tracked_directory_symlink_without_following_it():
    group_vars_link = ROOT / "ansible" / "playbooks" / "group_vars"

    assert group_vars_link.is_symlink()
    assert _read_tracked_content(group_vars_link) == "../group_vars"



def test_policy_scans_decompressed_gzip_content(tmp_path):
    path = tmp_path / "durations.json.gz"
    content = '{"tests/test_' + FORBIDDEN[0].upper() + '.py::test_case": 0.25}'
    path.write_bytes(gzip.compress(content.encode(), mtime=0))
    assert _should_scan(path.name)
    assert _read_tracked_content(path) == content.lower()
    assert FORBIDDEN[0] in _read_tracked_content(path)


def test_policy_rejects_corrupt_gzip_content(tmp_path):
    path = tmp_path / "durations.json.gz"
    path.write_bytes(b"invalid gzip")
    with pytest.raises(gzip.BadGzipFile):
        _read_tracked_content(path)


def test_policy_ignores_only_terraform_lock_hashes(tmp_path):
    path = tmp_path / ".terraform.lock.hcl"
    path.write_text(
        'provider "x" {\n  version = "1.0.0"\n  hashes = [\n    "h1:' + FORBIDDEN[3] + 'AAAA=",\n'
        '    "zh:' + FORBIDDEN[3] + '0123",\n  ]\n}\n# ' + FORBIDDEN[0] + "\n"
    )
    content = _read_tracked_content(path)
    assert FORBIDDEN[3] not in content
    assert FORBIDDEN[0] in content and 'version = "1.0.0"' in content


@pytest.mark.parametrize("valid_digest", [False, True])
def test_policy_ignores_only_opaque_lock_integrity_and_keeps_semantic_labels(tmp_path, valid_digest):
    path = tmp_path / "package-lock.json"
    integrity = "sha512-" + FORBIDDEN[3] + "A" * 83 + "=="
    if not valid_digest:
        integrity += "invalid"
    path.write_text(json.dumps({"name": FORBIDDEN[0], "packages": {"node_modules/library": {
        "integrity": integrity, "resolved": "https://example.invalid/" + FORBIDDEN[4]}}}))
    content = _read_tracked_content(path)
    assert (FORBIDDEN[3] in content) is (not valid_digest)
    assert FORBIDDEN[0] in content and FORBIDDEN[4] in content


def test_tracked_files_do_not_contain_forbidden_identifiers():
    tracked = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode().split("\0")
    offenders = []
    for relative in filter(_should_scan, tracked):
        content = _read_tracked_content(ROOT / relative)
        for identifier in FORBIDDEN:
            if identifier in content:
                offenders.append(f"{relative}: {identifier}")
    assert not offenders, "forbidden repository identifiers:\n" + "\n".join(offenders)


ALLOWED_PUBLIC_ADDRESSES = {
    **dict.fromkeys(
        ("1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9", "208.67.222.222",
         "2606:4700:4700::1111", "2606:4700:4700::1001", "2001:4860:4860::8888"),
        "public resolver",
    ),
    **dict.fromkeys(
        ("1.2.3.4", "9.9.9.0", "9.9.9.8", "13.107.21.200", "93.184.216.34", "140.82.121.4", "142.250.1.1",
         "142.250.190.78", "149.154.160.0", "149.154.160.1", "151.101.1.69", "185.125.190.39",
         "2001:4860::1", "2001:4860:ffff::1"),
        "public service or placeholder address used as a test or example value",
    ),
    **dict.fromkeys(
        ("8.0.0.0", "100.63.255.255", "100.128.0.1", "149.0.0.0", "172.15.0.1", "172.32.0.1", "203.0.112.0"),
        "address next to a reserved range, in a boundary test",
    ),
    **dict.fromkeys(("4.8.12.9", "4.8.15.5", "4.8.19.0", "4.8.20.0"), "four-part version number"),
}
IPV4_CANDIDATE = re.compile(r"(?<!\d)(?<!\d\.)(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d)")
IPV6_CANDIDATE = re.compile(r"(?<![\w:])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![\w:])")
GLOBAL_UNICAST_V6 = ipaddress.ip_network("2000::/3")


def _public_addresses(text):
    """Return (line number, address) for each globally routable unicast literal in lowercase text."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for candidate in IPV4_CANDIDATE.findall(line) + IPV6_CANDIDATE.findall(line):
            try:
                address = ipaddress.ip_address(candidate)
            except ValueError:
                continue
            if address.is_global and not address.is_multicast and (address.version == 4 or address in GLOBAL_UNICAST_V6):
                found.append((number, str(address)))
    return found


def test_address_scan_flags_public_unicast_literals_only():
    text = (
        "node at 45.33.32.156:443, and 45.33.32.157.\n"
        "endpoint [2a01:4f8:c0c::1]:443 and name.45.33.32.158.sslip.example\n"
        "docs 192.0.2.7 198.51.100.9 203.0.113.5 2001:db8::7 <redacted-address>\n"
        "private 10.0.0.1 100.64.0.2 fd00::1 ::1 224.0.0.1 ff02::1:2 64:ff9b::a01:203\n"
        "oid 1.3.6.1.4.1 slice values[1::2] time 12:34:56\n"
    )
    assert _public_addresses(text) == [
        (1, "45.33.32.156"), (1, "45.33.32.157"), (2, "45.33.32.158"), (2, "2a01:4f8:c0c::1"),
    ]


def test_tracked_files_contain_no_unlisted_public_address():
    tracked = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode().split("\0")
    offenders = [
        f"{relative}:{number}"
        for relative in filter(_should_scan, tracked)
        for number, address in _public_addresses(_read_tracked_content(ROOT / relative))
        if address not in ALLOWED_PUBLIC_ADDRESSES
    ]
    assert not offenders, "public addresses in tracked files (file:line):\n" + "\n".join(offenders)


def test_physical_acceptance_evidence_contains_no_public_ip_literals():
    research = (ROOT / "docs/research/ios-split-routing.md").read_text()
    evidence = research.split("## Physical acceptance matrix", 1)[1].split(
        "## Recommended repository work", 1
    )[0]
    public_addresses = []
    for candidate in re.findall(r"`([^`]+)`", evidence):
        try:
            address = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if address.is_global:
            public_addresses.append(candidate)

    assert "<redacted-address>" in evidence
    assert not public_addresses, "public addresses in tracked evidence"


def test_client_research_is_repository_owned_and_technically_named():
    for relative in RESEARCH_DOCS:
        content = (ROOT / relative).read_text()
        assert "http://" not in content and "https://" not in content, relative

    split_routing = (ROOT / RESEARCH_DOCS[-1]).read_text()
    forbidden_labels = (
        "RU-direct",
        "category-ru",
        "geoip:ru",
        "GEOIP,RU",
        "Russian",
    )
    assert not any(label in split_routing for label in forbidden_labels)


def test_android_research_tracks_physical_awg_acceptance_and_open_gaps():
    content = (ROOT / "docs/research/android-client.md").read_text()

    assert "Pixel 7 live-client matrix" in content
    assert "physical AWG acceptance remains required" not in content
    for remaining_gate in (
        "cellular handover",
        "long-duration soak",
        "IPv6 differential",
    ):
        assert remaining_gate in content


CODE_ROOTS = ("ansible/", "scripts/", "terraform/", "tests/", "vpnd/", ".github/")
LABEL_CORPORA = {SELF, "tests/unit/test_docs_index.py"}
LABELS = re.compile(r"\b(RU|TSPU|RKN|Russia|Russian)\b")
GEOIP_CODE = re.compile(r"""b?["']RU["']""")
CITATIONS = re.compile(r"(?i)\bkb (concept|verification)\b|\bconcept page\b")


def _label_offences(text):
    return [number for number, line in enumerate(text.splitlines(), 1)
            if LABELS.search(GEOIP_CODE.sub("", line)) or CITATIONS.search(line)]


def test_label_scan_flags_prose_labels_and_keeps_geoip_data():
    assert _label_offences("# throttle TSPU probing\nfor the RU baseline\n") == [1, 2]
    assert _label_offences("see the censorship KB concept page\n") == [1]
    assert _label_offences('if country == "RU":\n    geoip = _field(1, b"RU")\n') == []


def test_code_paths_carry_no_geographic_labels_or_knowledge_store_citations():
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--", *CODE_ROOTS, "Makefile"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode().split("\0")
    offenders = []
    for relative in tracked:
        path = ROOT / relative
        if not relative or relative in LABEL_CORPORA or path.suffix == ".gz" or path.is_symlink():
            continue
        lines = _label_offences(path.read_text(errors="ignore"))
        offenders.extend(f"{relative}:{number}" for number in lines)
    assert not offenders, "labels or knowledge-store citations:\n" + "\n".join(offenders)


PIPED_INSTALLER = re.compile(r"\b(curl|wget)\b[^|\n#]*\|\s*(sudo\s+)?(ba|z|da)?sh\b")
ADMIN_PANELS = re.compile(r"(?i)(?<![\w-])(3x-ui|x-ui|marzban|hiddify-manager|remnawave|s-ui)(?![\w-])")


def _runtime_offences(text):
    return [number for number, line in enumerate(text.splitlines(), 1)
            if PIPED_INSTALLER.search(line) or ADMIN_PANELS.search(line)]


def test_runtime_scan_flags_piped_installers_and_admin_panels():
    assert _runtime_offences("curl -fsSL https://x.test/i.sh | sudo bash\n") == [1]
    assert _runtime_offences("wget -qO- https://x.test/i | sh\n") == [1]
    assert _runtime_offences("- name: install 3x-ui\n  marzban: true\n") == [1, 2]
    assert _runtime_offences("curl -fsSL -o /tmp/i.sh https://x.test/i.sh\nsha256sum -c i.sha256\n") == []
    assert _runtime_offences("prefix: xray-ui-metrics\n") == []


def test_code_paths_install_no_piped_remote_installer_or_admin_panel():
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--", *CODE_ROOTS, "Makefile"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode().split("\0")
    offenders = []
    for relative in tracked:
        path = ROOT / relative
        if not relative or relative == SELF or path.suffix in {".gz", ".md"} or path.is_symlink():
            continue
        lines = _runtime_offences(path.read_text(errors="ignore"))
        offenders.extend(f"{relative}:{number}" for number in lines)
    assert not offenders, "piped remote installer or public admin panel:\n" + "\n".join(offenders)
