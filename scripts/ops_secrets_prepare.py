#!/usr/bin/env python3
"""Prepare a merged issue-device, revoke-device, set-recipient or rotate-credentials request offline in the ops repository's encrypted secrets.

Usage:
  ops_secrets_prepare.py --root OPS --request REQUEST_ID

Edits only OPS/config/<env>.secrets.sops.yaml of the request's targets, with no host connection. Decrypted data
stays in memory. Prints one JSON object with the changed paths and the aliases whose documents changed. A refusal
prints one category on stderr and exits 1; a refusal before the first write leaves every file unchanged.
issue-device records the request's recipient key in the device's registry entry as delivery_recipient. rotate-credentials replaces the
credentials of every active device on the targets and is refused while a device has no recipient, because its new configuration could
not be delivered. The deliver-device request then encrypts the new configurations (ops_client_delivery.py).
set-recipient records a recipient key for an active device that has none, on exactly the hosts of the device, and changes no
credential, so a device issued before recipients were stored can be rotated and delivered without a re-issue.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import ipaddress
import json
import re
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import device_lifecycle_credentials as credentials
import device_migration_inventory as inventory
import encrypted_client_document as encrypted
import yaml
from awg_device_binding import host_identity
from fleet_inspection import InspectionError, select_hosts
from ops_device_artifacts import Refused, artifacts, device_hosts, endpoints
from ops_device_transaction import locked_snapshot, publish, require_reconciled, revision

CATEGORY = re.compile(r"[a-z][a-z0-9-]{2,80}")


def prepared_id(request_id: str) -> str:
    return "prepared-" + hashlib.sha256(request_id.encode()).hexdigest()[:16]


def validated_request(root: Path, request_id: str) -> dict:
    spec = importlib.util.spec_from_file_location("validate_ops_request", Path(__file__).with_name("validate-ops-request.py"))
    if spec is None or spec.loader is None:
        raise Refused("request-validator-unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    relative = f"requests/{request_id}.yaml"
    if not (root / relative).is_file() or module.check_files(root, [relative]):
        raise Refused("invalid-request")
    return yaml.safe_load((root / relative).read_text())


def fleet(root: Path, targets: list[str]) -> tuple[dict, dict, dict]:
    path = root / "config/inventories/current.ini"
    names = inventory.names(inventory.sections(inventory.read(path)).get("vpn", []))
    if not set(targets) <= set(names):
        raise Refused("device-inventory-identity-mismatch")
    hosts = select_hosts(str(path), names, include_variables=True,
                         include_cohorts=True, read_key=False)
    nodes, paths, aliases = {}, {}, {}
    for host in hosts:
        key = f"{host['variables'].get('provider')}:{host['variables'].get('env')}"
        host_identity(key)
        cohorts = [name for name in host["cohorts"] if name != "observability-control"]
        if len(cohorts) != 1:
            raise Refused("device-inventory-identity-mismatch")
        path = root / f"config/{key.split(':')[1]}.secrets.sops.yaml"
        if key in paths or path in paths.values():
            raise Refused("device-node-authorities-must-be-distinct")
        if path.is_symlink() or not path.is_file():
            raise Refused("secrets-file-missing")
        paths[key], aliases[key] = path, host["name"]
        if host["name"] in targets:
            try:
                address = str(ipaddress.ip_address(host["service"]))
            except ValueError:
                address = None
            nodes[host["name"]] = {"cohort": cohorts[0], "awg_instance": None, "xray_cohorts": [], "address": address}
    keys = {alias: key for key, alias in aliases.items()}
    return {keys[alias]: nodes[alias] for alias in targets}, paths, aliases


def decrypt(path: Path) -> dict:
    document = json.loads(encrypted.run_sops(["--decrypt", "--input-type", "yaml", "--output-type", "json", "/dev/stdin"],
                                             data=path.read_bytes()))
    if not isinstance(document, dict):
        raise Refused("invalid-private-document")
    return document


@contextmanager
def snapshot(root, request_id, operations):
    require_reconciled(root)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,62}", request_id):
        raise Refused("invalid-request")
    inputs = {path: revision(path) for path in (root / "config/inventories/current.ini", root / f"requests/{request_id}.yaml")}
    request = validated_request(root, request_id)
    if request["operation"] not in operations:
        raise Refused("unsupported-operation")
    nodes, paths, aliases = fleet(root, request["targets"])
    with locked_snapshot(root, paths, inputs) as versions:
        documents = {key: decrypt(path) for key, path in paths.items()}
        if any(record.get("phase") != "complete" for doc in documents.values()
               for record in doc.get("device_operations", {}).values()):
            raise Refused("device-operation-in-progress")
        yield request, nodes, paths, aliases, documents, versions


def revoked(documents: dict, device: str) -> dict:
    if not any(credentials.discover(doc, device) for doc in documents.values()):
        raise Refused("device-not-found-in-fleet")
    covered = {host for doc in documents.values() if isinstance(entry := doc.get("client_registry", {}).get(device), dict)
               for host in entry.get("hosts", [])}
    if not covered <= set(documents):
        raise Refused("revoke-targets-must-cover-device-hosts")
    hashes = {entry["token_sha256"] for doc in documents.values()
              if isinstance(entry := doc.get("client_registry", {}).get(device), dict) and "token_sha256" in entry}
    after = credentials.revoke(documents, device)
    carriers = [key for key, doc in after.items() if "subscription" in doc]
    if hashes and not carriers:
        raise Refused("revoked-token-has-no-subscription-authority")
    for key in carriers:
        listed = after[key]["subscription"].setdefault("revoked_tokens", [])
        listed.extend(sorted(hashes - set(listed)))
    return after


def with_recipient(documents: dict, device: str, recipient: str, fleet_documents: dict) -> dict:
    carriers = {key for key, doc in fleet_documents.items() if isinstance(doc.get("client_registry", {}).get(device), dict)}
    if not carriers:
        raise Refused("device-not-found-in-fleet")
    entries = [fleet_documents[key]["client_registry"][device] for key in carriers]
    if any(entry.get("status") not in credentials.ACTIVE for entry in entries):
        raise Refused("device-not-active")
    authorities = {key for key, doc in fleet_documents.items() if credentials.discover(doc, device)}
    hosts = entries[0].get("hosts", [])
    if (carriers != set(documents) or carriers != authorities or set(hosts) != carriers or len(hosts) != len(carriers)
            or any(entry.get("hosts") != hosts for entry in entries)):
        raise Refused("set-recipient-targets-must-match-device-hosts")
    if any("delivery_recipient" in entry for entry in entries):
        raise Refused("device-recipient-already-set")
    after = copy.deepcopy(documents)
    for key in carriers:
        after[key]["client_registry"][device]["delivery_recipient"] = recipient
    return after


def rotated(documents: dict, nodes: dict, issued_at: str, fleet_documents: dict) -> dict:
    registered = {name for doc in documents.values() for name, entry in doc.get("client_registry", {}).items()
                  if isinstance(entry, dict) and entry.get("status") in credentials.ACTIVE}
    if not registered:
        raise Refused("no-device-to-rotate")
    for device in sorted(registered):
        rows = [(key, doc["client_registry"][device]) for key, doc in documents.items()
                if doc.get("client_registry", {}).get(device, {}).get("status") in credentials.ACTIVE]
        recipients = {entry.get("delivery_recipient") for _, entry in rows}
        if len(recipients) != 1 or None in recipients:
            raise Refused("rotation-device-without-recipient")
        (recipient,) = recipients
        authorities = {key for key, doc in fleet_documents.items() if credentials.discover(doc, device)}
        hosts = device_hosts(rows, authorities, "rotate")
        shape = {host: {"cohort": nodes[host]["cohort"],
                        "xray_cohorts": [row["name"] for row in documents[host].get("xray", {}).get("cohorts", [])
                                         if device in row["clients"]],
                        "awg_instance": next((instance["name"] for instance in documents[host].get("amneziawg_secrets", {}).get("instances", [])
                                              if any(peer.get("name") == device for peer in instance.get("peers", []))), None)}
                 for host in hosts}
        after = revoked(documents, device)
        for doc in after.values():
            doc.get("client_registry", {}).pop(device, None)
        documents = credentials.issue(after, {**nodes, **shape}, device, hosts, issued_at)
        for host in hosts:
            documents[host]["client_registry"][device]["delivery_recipient"] = recipient
    return documents


def prepare(root: Path, request_id: str) -> dict:
    with snapshot(root, request_id, {"issue-device", "revoke-device", "set-recipient", "rotate-credentials"}) as state:
        request, nodes, paths, aliases, fleet_documents, versions = state
        documents = {key: fleet_documents[key] for key in nodes}
        operation = request["operation"]
        device = request.get("parameters", {}).get("device")
        prepared = root / f"requests/{prepared_id(request_id)}.yaml"
        if prepared.exists():
            raise Refused("prepared-request-exists")
        if operation == "issue-device":
            for node in nodes.values():
                node["xray_cohorts"] = list(request["parameters"].get("xray_cohorts", []))
                node["awg_instance"] = request["parameters"].get("awg_instance")
            if any(credentials.discover(doc, device) for doc in fleet_documents.values()):
                raise Refused("device-already-exists-in-fleet")
            issued_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            after = credentials.issue(documents, nodes, device, list(nodes), issued_at)
            for doc in after.values():
                doc["client_registry"][device]["delivery_recipient"] = request["parameters"]["recipient"]
        elif operation == "set-recipient":
            after = with_recipient(documents, device, request["parameters"]["recipient"], fleet_documents)
        elif operation == "rotate-credentials":
            after = rotated(documents, nodes, datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), fleet_documents)
        else:
            if any(credentials.discover(doc, device) for key, doc in fleet_documents.items() if key not in nodes):
                raise Refused("revoke-targets-must-cover-device-hosts")
            after = revoked(documents, device)
            for doc in after.values():
                doc.get("client_registry", {}).get(device, {}).pop("delivery_recipient", None)
        if operation != "revoke-device":
            candidates = artifacts(nodes, paths, {**fleet_documents, **after}, endpoints(nodes), device)
            if not sum(1 for _ in candidates):
                raise Refused("no-delivery-files")
        changes = {key: document for key, document in after.items() if document != documents[key]}
        if not changes:
            raise Refused("no-device-changes")
        content = yaml.safe_dump({
            "schema_version": 1, "request_id": prepared.stem, "operation": "none", "targets": [],
            "reason": "Offline secrets preparation. The pull request names the source request and its targets."})
        publish(root, paths, documents, changes, prepared, content, versions)
        changed = sorted(str(paths[key].relative_to(root)) for key in changes)
        changed.extend(["config/device-generation", str(prepared.relative_to(root))])
        return {"changed": changed, "aliases": sorted(aliases[key] for key in changes)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare a device request in the ops repository's encrypted secrets.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--request", required=True)
    args = parser.parse_args(argv)
    try:
        result = prepare(args.root.resolve(), args.request)
    except (Refused, ValueError, InspectionError, OSError, KeyError, TypeError, yaml.YAMLError) as error:
        text = str(error)
        print(text if isinstance(error, (Refused, ValueError)) and CATEGORY.fullmatch(text) else "refused", file=sys.stderr)
        return 1
    except Exception:
        print("ops_secrets_prepare: refused", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
