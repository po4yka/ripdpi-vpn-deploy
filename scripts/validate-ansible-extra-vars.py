#!/usr/bin/env python3
"""Validate the narrow, non-secret overrides accepted by live Make targets."""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import re
from pathlib import Path

import yaml

from transport_semantics import origin_valid
from firewall_collector_ingress import validate as validate_collector_ingress
from public_site_inputs import read_site
from tailnet_management import Refusal as TailnetRefusal, validate_sources as validate_tailnet_sources

ALLOWED_KEYS = {
    "ansible_host",
    "ansible_port",
    "firewall_awg_uplink6_interface",
    "firewall_forward_interface_contract",
    "firewall_tailnet_collector_ingress",
    "firewall_tailnet_ssh_admit_range",
    "public_site_canonical_url",
    "nginx_xhttp_public_site_dir",
    "reality_self_steal_public_site_dir",
    "hysteria_public_site_dir",
    "public_listener_families",
    "reality_target_network",
    "tls_identity_exception",
    "network_exposure_gate",
    "vpn_device_revocation",
    "vpn_device_retained_publisher",
    "hysteria_acme_restore_root",
    "hysteria_acme_restore_snapshot_id",
    "tailnet_management",
}
# Controller-side AWG inputs of the liveness-sentinel role; they arrive only as one complete, verified set.
LIVENESS_SENTINEL_AWG_FILES = {
    "liveness_sentinel_awg_go_source_bundle",
    "liveness_sentinel_awg_tools_source_bundle",
    "liveness_sentinel_awg_go_vendor_archive",
}
ALLOWED_KEYS |= LIVENESS_SENTINEL_AWG_FILES | {f"{name}_sha256" for name in LIVENESS_SENTINEL_AWG_FILES}
LISTENER_ROLE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
DNS_NAME = re.compile(
    r"(?=^.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
)
CONTRACT_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
INTERFACE_NAME = re.compile(r"[A-Za-z0-9_.-]{1,15}")
SOURCE_ID = re.compile(r"[a-z][a-z0-9-]{0,63}")
HOST_ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,252}")
SHA256 = re.compile(r"[0-9a-f]{64}")
NETWORK_EXPOSURE_KEYS = {
    "mode", "artifact", "trusted_key", "trusted_key_sha256", "source_id",
    "promotion_approved", "promotion_digest", "authorized_hosts",
}


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject ambiguous YAML instead of accepting the last repeated field."""


def _construct_unique_mapping(loader: UniqueKeyLoader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ValueError("extra-vars document contains a duplicate key")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
                                _construct_unique_mapping)


def validate_network_exposure(config: object) -> None:
    if not isinstance(config, dict) or set(config) != NETWORK_EXPOSURE_KEYS:
        raise ValueError("network_exposure_gate must contain exactly the required keys")
    mode = config["mode"]
    if mode not in {"disabled", "log_only", "canary", "enforce"}:
        raise ValueError("network_exposure_gate mode is unsupported")
    if type(config["promotion_approved"]) is not bool:
        raise ValueError("network_exposure_gate promotion_approved must be boolean")
    hosts = config["authorized_hosts"]
    if (not isinstance(hosts, list) or len(hosts) != len(set(hosts))
            or any(not isinstance(host, str) or HOST_ALIAS.fullmatch(host) is None for host in hosts)):
        raise ValueError("network_exposure_gate authorized_hosts must contain unique exact aliases")
    if mode == "disabled":
        if (any(config[key] != "" for key in (
                "artifact", "trusted_key", "trusted_key_sha256", "source_id", "promotion_digest"))
                or config["promotion_approved"] or hosts):
            raise ValueError("network_exposure_gate disabled mode must contain no external inputs")
        return
    for key in ("artifact", "trusted_key"):
        value = config[key]
        if (not isinstance(value, str) or not value or len(value) > 4096
                or any(character in value for character in "\x00\r\n")
                or not Path(value).expanduser().is_absolute()):
            raise ValueError(f"network_exposure_gate {key} must be an absolute local path")
    if (not isinstance(config["trusted_key_sha256"], str)
            or SHA256.fullmatch(config["trusted_key_sha256"]) is None):
        raise ValueError("network_exposure_gate trusted_key_sha256 must be lowercase SHA-256")
    if not isinstance(config["source_id"], str) or SOURCE_ID.fullmatch(config["source_id"]) is None:
        raise ValueError("network_exposure_gate source_id is invalid")
    promoted = mode in {"canary", "enforce"}
    if promoted:
        if (config["promotion_approved"] is not True
                or not isinstance(config["promotion_digest"], str)
                or SHA256.fullmatch(config["promotion_digest"]) is None or not hosts):
            raise ValueError("network_exposure_gate promotion is incomplete")
    elif config["promotion_approved"] or config["promotion_digest"] != "" or hosts:
        raise ValueError("network_exposure_gate log_only mode cannot carry promotion authority")


def validate(path: Path) -> None:
    document = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)
    if not isinstance(document, dict) or not document:
        raise ValueError("extra-vars document must be a non-empty mapping")

    unknown = sorted(set(document) - ALLOWED_KEYS)
    if unknown:
        raise ValueError("extra-vars document contains a non-allowlisted key")

    sentinel_keys = LIVENESS_SENTINEL_AWG_FILES | {f"{name}_sha256" for name in LIVENESS_SENTINEL_AWG_FILES}
    if sentinel_keys & set(document):
        if not sentinel_keys <= set(document):
            raise ValueError("liveness-sentinel AWG inputs must be supplied as one complete set")
        for name in sorted(LIVENESS_SENTINEL_AWG_FILES):
            source, digest = document[name], document[f"{name}_sha256"]
            if not isinstance(digest, str) or SHA256.fullmatch(digest) is None:
                raise ValueError("liveness-sentinel AWG digests must be lowercase SHA-256 values")
            if not isinstance(source, str) or not Path(source).is_absolute() or not Path(source).is_file():
                raise ValueError("liveness-sentinel AWG inputs must be existing absolute files")
            if hashlib.sha256(Path(source).read_bytes()).hexdigest() != digest:
                raise ValueError("liveness-sentinel AWG input does not match its digest")

    recovery_keys = {"hysteria_acme_restore_root", "hysteria_acme_restore_snapshot_id"}
    if recovery_keys & set(document):
        root = document.get("hysteria_acme_restore_root")
        snapshot = document.get("hysteria_acme_restore_snapshot_id")
        if (not isinstance(root, str) or re.fullmatch(r"/run/vpn-acme-restore-[A-Za-z0-9]{8,32}", root) is None
                or not isinstance(snapshot, str) or SHA256.fullmatch(snapshot) is None):
            raise ValueError("native ACME recovery requires its exact private runtime root and full snapshot ID")

    if "ansible_host" in document:
        host = document["ansible_host"]
        if not isinstance(host, str) or not host.strip():
            raise ValueError("ansible_host must be a non-empty string")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if DNS_NAME.fullmatch(host) is None:
                raise ValueError(
                    "ansible_host must be an IP address or DNS name"
                ) from None

    if "ansible_port" in document:
        port = document["ansible_port"]
        if (
            isinstance(port, bool)
            or not isinstance(port, int)
            or not 1 <= port <= 65535
        ):
            raise ValueError("ansible_port must be an integer from 1 through 65535")

    if type(document.get("firewall_tailnet_ssh_admit_range", False)) is not bool:
        raise ValueError("firewall_tailnet_ssh_admit_range must be a boolean")

    if "public_site_canonical_url" in document:
        url = document["public_site_canonical_url"]
        if not origin_valid(url):
            raise ValueError("public_site_canonical_url must be a canonical HTTPS origin")

    for name in ("nginx_xhttp_public_site_dir", "reality_self_steal_public_site_dir", "hysteria_public_site_dir"):
        if name in document:
            read_site(document[name])

    if "public_listener_families" in document:
        # The runtime side of a Terraform listener `family`; check-listener-contract compares the two.
        families = document["public_listener_families"]
        if (not isinstance(families, dict) or len(families) > 32
                or any(not isinstance(role, str) or LISTENER_ROLE.fullmatch(role) is None
                       or family not in ("ipv4", "ipv6", "dual") for role, family in families.items())):
            raise ValueError("public_listener_families must map listener roles to ipv4, ipv6 or dual")

    if document.get("reality_target_network", "") not in ("", "same_asn", "different_asn", "unknown"):
        raise ValueError("reality_target_network must be same_asn, different_asn or unknown")

    if "tls_identity_exception" in document:
        reason = document["tls_identity_exception"]
        if not isinstance(reason, str) or len(reason) > 512 or any(ord(char) < 32 or ord(char) == 127 for char in reason):
            raise ValueError("tls_identity_exception must be one line of at most 512 characters")

    if "firewall_tailnet_collector_ingress" in document:
        validate_collector_ingress(document['firewall_tailnet_collector_ingress'])

    if "firewall_awg_uplink6_interface" in document:
        value = document["firewall_awg_uplink6_interface"]
        if not isinstance(value, str) or INTERFACE_NAME.fullmatch(value) is None:
            raise ValueError("firewall_awg_uplink6_interface is not a safe Linux interface name")

    if "firewall_forward_interface_contract" in document:
        contracts = document["firewall_forward_interface_contract"]
        if not isinstance(contracts, list) or len(contracts) != 1:
            raise ValueError(
                "firewall_forward_interface_contract must contain exactly one entry"
            )
        contract = contracts[0]
        expected = {"name", "input_interface", "output_interface"}
        if not isinstance(contract, dict) or set(contract) != expected:
            raise ValueError("forwarding entry must contain exactly the required keys")
        if (
            not isinstance(contract["name"], str)
            or CONTRACT_NAME.fullmatch(contract["name"]) is None
        ):
            raise ValueError("forwarding name contains unsupported characters")
        for key in ("input_interface", "output_interface"):
            value = contract[key]
            if not isinstance(value, str) or INTERFACE_NAME.fullmatch(value) is None:
                raise ValueError(f"{key} is not a safe Linux interface name")

    if "vpn_device_retained_publisher" in document:
        if document["vpn_device_retained_publisher"] is not True or "vpn_device_revocation" not in document:
            raise ValueError("retained publisher requires exact revocation authority")

    if "vpn_device_revocation" in document:
        value = document["vpn_device_revocation"]
        if (not isinstance(value, dict) or set(value) != {"operation_id", "intent_sha256"}
                or not isinstance(value["operation_id"], str)
                or re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", value["operation_id"]) is None
                or not isinstance(value["intent_sha256"], str)
                or SHA256.fullmatch(value["intent_sha256"]) is None):
            raise ValueError("vpn_device_revocation must bind an exact operation and intent")

    if "network_exposure_gate" in document:
        validate_network_exposure(document["network_exposure_gate"])

    if "tailnet_management" in document:
        # The tracked list is empty; an operator deploy supplies the exact reviewed sources here.
        value = document["tailnet_management"]
        try:
            if not isinstance(value, dict) or set(value) != {"approved_sources"}:
                raise TailnetRefusal("tailnet-approved-sources-invalid")
            validate_tailnet_sources(value["approved_sources"])
        except TailnetRefusal:
            raise ValueError("tailnet_management must hold only exact canonical Tailnet approved_sources") from None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        validate(args.path)
    except (OSError, UnicodeError, yaml.YAMLError, ValueError) as exc:
        print(f"validate-ansible-extra-vars: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
