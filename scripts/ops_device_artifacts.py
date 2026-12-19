"""Build the same encrypted device artifacts for preflight and delivery."""
import ipaddress
import json
from pathlib import Path
import re
import subprocess

import device_lifecycle_credentials as credentials
from client_payload import materialize, native_delivery, options
from fleet_inspection import select_hosts
from ops_recipient import valid_recipient


class Refused(Exception):
    pass


ARMOR = re.compile(
    r"-----BEGIN AGE ENCRYPTED FILE-----\n(?:[A-Za-z0-9+/]{64}\n)*[A-Za-z0-9+/]{1,64}={0,2}\n-----END AGE ENCRYPTED FILE-----\n")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}\.(?:(?:xray\.)?json|[a-z0-9-]+\.[A-Za-z0-9_-]+\.(?:awg\.conf|naive\.txt))\.age")
MAX_CIPHERTEXT = 2 * 1024 * 1024


def endpoints(root: Path, targets: list[str]) -> dict[str, str]:
    result = {}
    for host in select_hosts(str(root / "config/inventories/current.ini"), targets, include_variables=True, read_key=False):
        key = f"{host['variables'].get('provider')}:{host['variables'].get('env')}"
        try:
            result[key] = str(ipaddress.ip_address(host["service"]))
        except ValueError:
            raise Refused("device-service-address-invalid") from None
    return result


def devices(documents: dict, requested: str | None) -> dict[str, tuple[str, list[str]]]:
    found = {}
    for key, document in documents.items():
        for name, entry in document.get("client_registry", {}).items():
            if requested not in (None, name) or not isinstance(entry, dict) or entry.get("status") not in credentials.ACTIVE:
                continue
            found.setdefault(name, []).append((key, entry))
    if requested is not None and requested not in found:
        raise Refused("device-not-active-in-targets")
    result = {}
    for name, rows in sorted(found.items()):
        recipients = {entry.get("delivery_recipient") for _, entry in rows}
        if len(recipients) != 1 or None in recipients:
            raise Refused("device-without-recipient")
        hosts = rows[0][1]["hosts"]
        if (not set(hosts) <= set(documents) or {key for key, _ in rows} != set(hosts)
                or any(set(entry['hosts']) != set(hosts) or len(entry['hosts']) != len(set(hosts)) for _, entry in rows)):
            raise Refused("delivery-targets-must-cover-device-hosts")
        result[name] = (next(iter(recipients)), list(hosts))
    if not result:
        raise Refused("no-device-to-deliver")
    return result


def encrypt(recipient: str, plaintext: bytes) -> bytes:
    if not valid_recipient(recipient):
        raise Refused("invalid-device-recipient")
    done = subprocess.run(["age", "--armor", "--recipient", recipient], input=plaintext, capture_output=True, timeout=60, check=False)
    if done.returncode or len(done.stdout) > MAX_CIPHERTEXT or not ARMOR.fullmatch(done.stdout.decode("ascii", "replace")):
        raise Refused("encryption-failed")
    return done.stdout


def artifacts(nodes, paths, documents, addresses, requested):
    for name, (recipient, hosts) in devices(documents, requested).items():
        formats = {"singbox": [], "xray": []}
        for host in hosts:
            profile = credentials.profile(nodes[host]["cohort"])
            vpn = profile["vpn"]
            if vpn.get("enable_xray_reality", True) or vpn.get("enable_hysteria"):
                formats["singbox"].append(host)
            elif vpn.get("enable_snell"):
                raise Refused("no-automatic-snell-route")
            if vpn.get("enable_nginx_xhttp"):
                formats["xray"].append(host)
            if not (vpn.get("enable_amneziawg") or vpn.get("enable_naive") or host in formats["singbox"] or host in formats["xray"]):
                raise Refused("no-delivery-files")
            native, _ = native_delivery(documents[host], profile, name, host, addresses[host])
            for kind, suffix in (("amneziawg_configs", "awg.conf"), ("naive_uris", "naive.txt")):
                if host in native[kind]:
                    filename = f"{name}.{host.replace(':', '.')}.{suffix}.age"
                    yield sealed(name, filename, recipient, native[kind][host].encode())
        for fmt, chosen in formats.items():
            if not chosen:
                continue
            selection = options(fmt, hosts=chosen, cohorts=[nodes[host]["cohort"] for host in chosen],
                                awg_host="", expires="", utls="")
            sources = {str(paths[host].absolute()): documents[host] for host in chosen}
            payload, _ = materialize(name, selection, documents=sources, source_paths=list(sources), private_only=True,
                                     endpoints={host: addresses[host] for host in chosen})
            suffix = "xray.json" if fmt == "xray" else "json"
            yield sealed(name, f"{name}.{suffix}.age", recipient, json.dumps(payload).encode())


def sealed(name, filename, recipient, plaintext):
    if not NAME.fullmatch(filename):
        raise Refused("invalid-device-artifact-name")
    return name, filename, encrypt(recipient, plaintext)
