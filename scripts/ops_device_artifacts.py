"""Build the same encrypted device artifacts for preflight and delivery."""
import json
import re
import subprocess

import device_lifecycle_credentials as credentials
from client_payload import materialize, native_delivery, options
from ops_recipient import valid_recipient


class Refused(Exception):
    pass


ARMOR = re.compile(
    r"-----BEGIN AGE ENCRYPTED FILE-----\n(?:[A-Za-z0-9+/]{64}\n)*[A-Za-z0-9+/]{1,64}={0,2}\n-----END AGE ENCRYPTED FILE-----\n")
NAME = re.compile(r"[A-Za-z0-9_-]{1,64}\.(?:(?:xray\.)?json|[a-z0-9-]+\.[A-Za-z0-9_-]+\.(?:awg\.conf|naive\.txt))\.age")
MAX_CIPHERTEXT = 2 * 1024 * 1024


def endpoints(nodes):
    if any(not node["address"] for node in nodes.values()):
        raise Refused("device-service-address-invalid")
    return {key: node["address"] for key, node in nodes.items()}


def device_hosts(rows, authorities, operation):
    hosts = rows[0][1]["hosts"]
    if (not hosts or len(set(hosts)) != len(hosts) or set(hosts) != authorities
            or {key for key, _ in rows} != authorities or any(row["hosts"] != hosts for _, row in rows)):
        raise Refused(f"{operation}-targets-must-cover-device-hosts")
    return list(hosts)


def devices(documents, requested, targets):
    found = {}
    for key in targets:
        for name, entry in documents[key].get("client_registry", {}).items():
            if requested in (None, name) and entry.get("status") in credentials.ACTIVE:
                found.setdefault(name, []).append((key, entry))
    if requested is not None and requested not in found:
        raise Refused("device-not-active-in-targets")
    result = {}
    for name, rows in sorted(found.items()):
        recipients = {entry.get("delivery_recipient") for _, entry in rows}
        if len(recipients) != 1 or None in recipients:
            raise Refused("device-without-recipient")
        authorities = {key for key, doc in documents.items() if credentials.discover(doc, name)}
        hosts = device_hosts(rows, authorities, "delivery")
        result[name] = (next(iter(recipients)), hosts)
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
    for name, (recipient, hosts) in devices(documents, requested, nodes).items():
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
