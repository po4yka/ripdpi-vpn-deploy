"""Pure, named-client sentinel profiles. No filesystem, decryption, or transport IO.

The caller owns canonical emitter inputs, resolved host variables and endpoint,
private-file publication, runtime parser gates, and the stdin-only key callback.
Only ``files`` contains private runtime material; public evidence is constructed
from an allowlist before hashing and never includes key-derived fingerprints.
"""
from __future__ import annotations

import copy
import hashlib
import ipaddress
import json
from pathlib import PurePosixPath
import re
import uuid

from awg_device_binding import BindingError, resolve_binding
from transport_semantics import (
    awg_dns_valid, cohort_errors, hysteria_client_policy, hysteria_errors, key_valid, parameter_errors,
    xhttp_bundle_tag, xhttp_path_valid, xhttp_tuning,
)

PROFILES = {"p0-reality", "p1-xhttp", "p2-hysteria2", "p2-amneziawg"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}\Z")
PARAM_DEFAULTS = {"jc": 4, "jmin": 40, "jmax": 70, "s1": 50, "s2": 100}


class ProfileError(ValueError):
    """Categorical error only: never include input values or key callback errors."""


def _text(value):
    if not isinstance(value, str) or not value or any(ord(c) < 32 for c in value):
        raise ProfileError("invalid-string")
    return value


def _host(value):
    value = _text(value)
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", value):
            raise ProfileError("invalid-endpoint") from None
        return value


def _port(value):
    if type(value) is not int or not 1 <= value <= 65535:
        raise ProfileError("invalid-port")
    return value


def _key(value):
    if not key_valid(value):
        raise ProfileError("invalid-awg-key")
    return value


def _derive(callback, private):
    try:
        return _key(callback(_key(private)))
    except Exception:
        raise ProfileError("awg-key-derivation") from None


def _client(entries, name, unique_fields):
    if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
        raise ProfileError("invalid-clients")
    for field in ("name", *unique_fields):
        values = [_text(entry.get(field)) for entry in entries]
        try:
            if field == "allowed_ips":
                values = [str(ipaddress.ip_network(value, strict=False)) for value in values]
            elif field == "uuid":
                values = [str(uuid.UUID(value)) for value in values]
            elif field == "short_id":
                if any(not re.fullmatch(r"(?:[0-9a-fA-F]{2}){1,8}", value) for value in values):
                    raise ValueError
                values = [value.lower() for value in values]
        except ValueError:
            raise ProfileError("invalid-client-identity") from None
        if len(values) != len(set(values)):
            raise ProfileError("duplicate-client-identity")
    matches = [entry for entry in entries if entry["name"] == name]
    if len(matches) != 1:
        raise ProfileError("client-missing")
    return matches[0]


def _outbounds(document, profile):
    entries = document.get("outbounds") if isinstance(document, dict) else None
    if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
        raise ProfileError("invalid-emitter-output")
    tags = [_text(e.get("tag")) for e in entries]
    if len(tags) != len(set(tags)):
        raise ProfileError("duplicate-outbound-tag")
    selected = [e for e in entries if e["tag"].startswith(profile + "-")]
    if not 1 <= len(selected) <= 16:
        raise ProfileError("missing-or-excessive-profile-variants")
    return selected


def _tls(outbound, reality=False, allow_ech=False):
    tls = outbound.get("tls")
    if (not isinstance(tls, dict) or tls.get("enabled") is not True or tls.get("insecure", False) is not False
            or set(tls) - {"enabled", "server_name", "insecure", "utls", "reality", "ech"}):
        raise ProfileError("invalid-profile-tls")
    result = {"server_name": _host(tls.get("server_name")), "enabled": True}
    if "utls" in tls:
        utls = tls["utls"]
        if (not isinstance(utls, dict) or utls.get("enabled") is not True
                or set(utls) != {"enabled", "fingerprint"} or not NAME.fullmatch(_text(utls.get("fingerprint")))):
            raise ProfileError("invalid-profile-tls")
        result["fingerprint"] = utls["fingerprint"]
    if not allow_ech and "ech" in tls:
        raise ProfileError("invalid-profile-tls")
    if not reality and "reality" in tls:
        raise ProfileError("invalid-profile-tls")
    return result


def _hysteria_options(outbound, secrets, defaults):
    if not defaults or outbound['tag'] not in defaults:
        raise ProfileError('unbound-hysteria-outbound')
    public = hysteria_client_policy(secrets, defaults[outbound['tag']])
    ech = secrets.get('ech')
    expected_ech = {'enabled': True, 'config': ['-----BEGIN ECH CONFIGS-----', ech['config_list'], '-----END ECH CONFIGS-----']} if ech else None
    if outbound['tls'].get('ech') != expected_ech:
        raise ProfileError('wrong-hysteria-ech-generation')
    if outbound.get('bbr_profile') != public.get('bbr_profile') or ('bbr_profile' in outbound) != ('bbr_profile' in public):
        raise ProfileError('wrong-hysteria-resource-profile')
    expected_bandwidth = {} if 'bbr_profile' in public else public
    actual_bandwidth = {key: outbound[key] for key in ('up_mbps', 'down_mbps') if key in outbound}
    if (actual_bandwidth != expected_bandwidth
            or any(type(value) is not int for value in actual_bandwidth.values())):
        raise ProfileError('wrong-hysteria-bandwidth')
    if ech:
        public['ech_generation'] = ech['generation']
    if secrets.get("salamander_enabled", False):
        expected = {"type": "salamander", "password": _text(secrets.get("salamander_password"))}
        if outbound.get("obfs") != expected:
            raise ProfileError("wrong-hysteria-obfs")
        public["obfs"] = "salamander"
    elif "obfs" in outbound:
        raise ProfileError("unexpected-hysteria-obfs")
    if "server_ports" in outbound or "hop_interval" in outbound:
        ranges, interval = outbound.get("server_ports"), outbound.get("hop_interval")
        if (not isinstance(ranges, list) or not 1 <= len(ranges) <= 16
                or not isinstance(interval, str) or not re.fullmatch(r"[1-9][0-9]*(?:ms|s|m|h)", interval)):
            raise ProfileError("invalid-hysteria-hopping")
        for port_range in ranges:
            if not isinstance(port_range, str) or not re.fullmatch(r"[0-9]+:[0-9]+", port_range):
                raise ProfileError("invalid-hysteria-hopping")
            low, high = map(int, port_range.split(":"))
            if not 1 <= low <= high <= 65535:
                raise ProfileError("invalid-hysteria-hopping")
        public.update(server_ports=list(ranges), hop_interval=interval)
    return public


def _awg(secrets, client, binding, endpoint, private_key, derive, defaults, cohort):
    if not isinstance(binding, dict) or set(binding) != {"provider", "environment", "instance"}:
        raise ProfileError("awg-binding")
    try:
        selected = resolve_binding(secrets, {"amneziawg": defaults, "amneziawg_cohort": cohort},
                                   client, binding["provider"] + ":" + binding["environment"], binding["instance"])
    except (BindingError, TypeError) as failure:
        raise ProfileError(str(failure) if isinstance(failure, BindingError) else "awg-binding") from None
    chosen = selected.instance
    port = chosen["listen_port"]
    peer = selected.peer
    assigned = [peer["allowed_ips"][family] for family in ("ipv4", "ipv6")]
    parameters = {name: chosen[name] for name in ("wire_profile", *PARAM_DEFAULTS, "h1", "h2", "h3", "h4")}
    parameters.update({f"i{i}": chosen[f"i{i}"] for i in range(1, 6) if f"i{i}" in chosen})
    if parameter_errors(parameters, "amneziawg_secrets"):
        raise ProfileError("awg-input-semantics")
    if peer.get("address_kind", "device") != "device":
        raise ProfileError("awg-routed-peer-not-device")
    if _derive(derive, private_key) != _key(peer.get("public_key")):
        raise ProfileError("awg-key-mismatch")
    server_public = _derive(derive, chosen.get("server_private_key"))
    endpoint = _host(endpoint)
    port = _port(port)
    endpoint_text = f"[{endpoint}]" if ":" in endpoint else endpoint
    fields = ["[Interface]", f"PrivateKey = {_key(private_key)}", "Address = " + ", ".join(assigned),
              "DNS = " + ", ".join(chosen["dns_servers"]), f"MTU = {chosen['mtu']}"]
    fields += [f"{name.capitalize()} = {value}" for name, value in parameters.items() if name != "wire_profile"]
    fields += ["", "[Peer]", f"PublicKey = {server_public}", f"PresharedKey = {_key(peer.get('preshared_key'))}",
               f"Endpoint = {endpoint_text}:{port}", "AllowedIPs = 0.0.0.0/0, ::/0", "PersistentKeepalive = 25", ""]
    public = {"profile": "p2-amneziawg", "server": endpoint, "port": port, **binding}
    return "\n".join(fields), assigned, {**public, "mtu": chosen["mtu"]}


def build_profiles(standard_doc, ripdpi_doc, secrets_doc, client, required_profiles, awg_binding,
                   endpoint, private_key, derive_public_key, generation_root, *, awg_defaults, awg_cohort,
                   hysteria_defaults_by_tag=None):
    """Return private ``files``, runner ``runtime`` settings, and public evidence.

    JSON files are returned as dicts; ``awg.conf`` is an INI string. The caller
    must serialize only into its private generation after real parser checks.
    """
    if not isinstance(client, str) or not NAME.fullmatch(client):
        raise ProfileError("invalid-client-name")
    registry = secrets_doc.get("client_registry", {}) if isinstance(secrets_doc, dict) else {}
    enrollment = registry.get(client) if isinstance(registry, dict) else None
    if not isinstance(enrollment, dict) or enrollment.get("status") not in ("issued", "delivered", "active"):
        raise ProfileError("client-not-active")
    if (not isinstance(required_profiles, (list, tuple)) or not required_profiles
            or any(not isinstance(p, str) or p not in PROFILES for p in required_profiles)
            or len(required_profiles) != len(set(required_profiles))):
        raise ProfileError("invalid-required-profiles")
    root = PurePosixPath(_text(generation_root))
    if not root.is_absolute() or ".." in root.parts:
        raise ProfileError("invalid-generation-root")
    needed = set(required_profiles)
    for section, enabled in (("xray", bool(needed & {"p0-reality", "p1-xhttp"})), ("hysteria", "p2-hysteria2" in needed)):
        if enabled and not isinstance(secrets_doc.get(section), dict):
            raise ProfileError("invalid-clients")
    if needed & {"p0-reality", "p1-xhttp"} and cohort_errors(secrets_doc["xray"]):
        raise ProfileError("transport-input-semantics")
    if "p2-hysteria2" in needed and hysteria_errors(secrets_doc["hysteria"]):
        raise ProfileError("transport-input-semantics")
    xray_client = _client(secrets_doc.get("xray", {}).get("clients"), client, ("uuid", "short_id")) if needed & {"p0-reality", "p1-xhttp"} else None
    hysteria_client = _client(secrets_doc.get("hysteria", {}).get("clients"), client, ("password",)) if "p2-hysteria2" in needed else None
    if xray_client:
        try:
            uuid.UUID(xray_client["uuid"])
        except ValueError:
            raise ProfileError("invalid-xray-identity") from None
    files, runtime, public = {}, {}, []
    standard = {"log": {"level": "warn"}, "inbounds": [], "outbounds": [], "route": {"rules": []}}
    xray = {"log": {"loglevel": "warning"}, "inbounds": [], "outbounds": [], "routing": {"rules": []}}
    maps = {"sing_box": {}, "xray": {}}
    endpoint_refs = {"sing_box": {}, "xray": {}}
    for profile in ("p0-reality", "p2-hysteria2", "p1-xhttp"):
        if profile not in needed:
            continue
        selected = _outbounds(ripdpi_doc if profile == "p1-xhttp" else standard_doc, profile)
        engine = "sing_box" if profile == "p2-hysteria2" else "xray"
        maps[engine][profile] = []
        endpoint_refs[engine][profile] = []
        for index, original in enumerate(selected, 1):
            outbound = copy.deepcopy(original)
            allowed = {"type", "tag", "server", "server_port", "tls"}
            allowed |= {"password", "obfs", "server_ports", "hop_interval", "bbr_profile", "up_mbps", "down_mbps"} if profile == "p2-hysteria2" else {"uuid", "flow", "multiplex", "transport"}
            if set(outbound) - allowed:
                raise ProfileError("unsupported-outbound-field")
            server, port = _host(outbound.get("server")), _port(outbound.get("server_port"))
            tls = _tls(outbound, reality=profile == "p0-reality", allow_ech=profile == "p2-hysteria2")
            if profile == "p0-reality":
                server_names = secrets_doc["xray"].get("server_names")
                if not isinstance(server_names, list) or not server_names:
                    raise ProfileError("missing-reality-sni")
                expected_sni = server_names[0]
            else:
                frontend = secrets_doc.get("nginx_xhttp")
                if not isinstance(frontend, dict):
                    raise ProfileError("missing-frontend-sni")
                alternate = profile == "p1-xhttp" and outbound["tag"].endswith(":alternate")
                expected_sni = frontend.get("fallback_server_name", frontend.get("server_name")) if alternate else frontend.get("server_name")
                if profile == "p2-hysteria2":
                    hysteria = secrets_doc["hysteria"]
                    expected_sni = hysteria.get("server_name", hysteria.get("ech", {}).get("inner_name", expected_sni))
            if tls["server_name"] != _host(expected_sni):
                raise ProfileError("wrong-server-sni")
            metadata = {"profile": profile, "variant": index, "server": server, "port": port, "tls": tls}
            if profile == "p2-hysteria2":
                if outbound.get("type") != "hysteria2" or outbound.get("password") != client + ":" + hysteria_client["password"]:
                    raise ProfileError("wrong-client-material")
                metadata.update(_hysteria_options(outbound, secrets_doc["hysteria"], hysteria_defaults_by_tag))
            else:
                if outbound.get("type") != "vless" or outbound.get("uuid") != xray_client["uuid"]:
                    raise ProfileError("wrong-client-material")
                if profile == "p0-reality":
                    reality = outbound["tls"].get("reality", {})
                    if (reality != {"enabled": True, "public_key": secrets_doc["xray"].get("reality_public_key"),
                                   "short_id": xray_client["short_id"]} or "transport" in outbound):
                        raise ProfileError("wrong-reality-material")
                    if "multiplex" in outbound:
                        raise ProfileError("incompatible-reality-multiplex")
                    elif outbound.get("flow") != "xtls-rprx-vision":
                        raise ProfileError("unsupported-reality-flow")
                    else:
                        metadata["flow"] = "vision"
            if engine == "sing_box":
                proxy_port = 18081 + len(standard["inbounds"])
                inbound_tag = f"probe-{profile}-{index}"
                standard["inbounds"].append({"type": "socks", "tag": inbound_tag, "listen": "127.0.0.1", "listen_port": proxy_port})
                standard["outbounds"].append(outbound)
                standard["route"]["rules"].append({"inbound": [inbound_tag], "action": "route", "outbound": outbound["tag"]})
            elif profile == "p0-reality":
                proxy_port = 18181 + len(xray["inbounds"])
                inbound_tag = f"probe-reality-{index}"
                xray["inbounds"].append({"listen": "127.0.0.1", "port": proxy_port, "protocol": "socks",
                                         "tag": inbound_tag, "settings": {"udp": True}})
                reality = outbound["tls"]["reality"]
                native = {"protocol": "vless", "tag": outbound["tag"], "settings": {"vnext": [{"address": server, "port": port,
                          "users": [{"id": xray_client["uuid"], "encryption": "none", "flow": "xtls-rprx-vision"}]}]},
                          "streamSettings": {"network": "raw", "security": "reality", "realitySettings": {
                              "serverName": tls["server_name"], "publicKey": reality["public_key"],
                              "shortId": reality["short_id"], "fingerprint": tls.get("fingerprint", "chrome")}}}
                xray["outbounds"].append(native)
                xray["routing"]["rules"].append({"type": "field", "inboundTag": [inbound_tag], "outboundTag": outbound["tag"]})
            else:
                transport = outbound.get("transport")
                if (not isinstance(transport, dict) or set(transport) - {"type", "host", "path", "mode", "xmux"} or not {"type", "host", "path"} <= set(transport)
                        or transport["type"] != "xhttp" or _host(transport["host"]) != tls["server_name"]
                        or not xhttp_path_valid(transport["path"])
                        or "flow" in outbound or "multiplex" in outbound):
                    raise ProfileError("invalid-xhttp-transport")
                mode = secrets_doc["xray"].get("xhttp_mode", "auto")
                try:
                    tuning = xhttp_tuning(secrets_doc["xray"])
                except ValueError:
                    raise ProfileError("invalid-xhttp-tuning") from None
                if (transport.get("mode", "auto") != mode or mode not in ("auto", "stream-up", "packet-up")
                        or transport.get("xmux", {}) != tuning):
                    raise ProfileError("wrong-xhttp-mode-or-tuning")
                metadata["endpoint"] = "alternate" if alternate else "primary"
                metadata["mode"] = mode
                if transport["path"] != secrets_doc["xray"].get("xhttp_path"):
                    raise ProfileError("wrong-xhttp-path")
                proxy_port = 18181 + len(xray["inbounds"])
                inbound_tag = f"probe-xhttp-{index}"
                xray["inbounds"].append({"listen": "127.0.0.1", "port": proxy_port, "protocol": "socks",
                                         "tag": inbound_tag, "settings": {"udp": False}})
                native = {"protocol": "vless", "tag": outbound["tag"], "settings": {"vnext": [{"address": server, "port": port,
                          "users": [{"id": xray_client["uuid"], "encryption": "none"}]}]},
                          "streamSettings": {"network": "xhttp", "security": "tls", "tlsSettings": {"serverName": tls["server_name"], "allowInsecure": False,
                                                                                         "useSystemCA": True},
                                             "xhttpSettings": {"host": transport["host"], "path": transport["path"], "mode": mode}}}
                if tuning:
                    native["streamSettings"]["xhttpSettings"]["xmux"] = tuning
                    metadata["tuning"] = tuning
                if "fingerprint" in tls:
                    native["streamSettings"]["tlsSettings"]["fingerprint"] = tls["fingerprint"]
                xray["outbounds"].append(native)
                xray["routing"]["rules"].append({"type": "field", "inboundTag": [inbound_tag], "outboundTag": outbound["tag"]})
                metadata["path"] = transport["path"]
            maps[engine][profile].append(proxy_port)
            tag = outbound["tag"]
            endpoint_refs[engine][profile].append(xhttp_bundle_tag(tag) if profile == "p1-xhttp" else tag)
            public.append(metadata)
    for engine, filename, document in (("sing_box", "sing-box.json", standard), ("xray", "xray.json", xray)):
        if maps[engine]:
            files[filename] = document
            runtime[engine] = {"config": str(root / filename), "profiles": maps[engine], "endpoint_refs": endpoint_refs[engine]}
    if "p2-amneziawg" in needed:
        dns_servers = awg_defaults.get("dns_servers") if isinstance(awg_defaults, dict) else None
        if not awg_dns_valid(dns_servers):
            raise ProfileError("invalid-awg-dns")
        awg, address, metadata = _awg(secrets_doc, client, awg_binding, endpoint, private_key,
                                     derive_public_key, awg_defaults, awg_cohort)
        files["awg.conf"] = awg
        runtime["amneziawg"] = {"config": str(root / "awg.conf"), "addresses": address, "mtu": metadata["mtu"],
                                 "dns_servers": list(dns_servers)}
        public.append(metadata)
    digest = hashlib.sha256(json.dumps(public, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"files": files, "runtime": runtime, "public_profiles": public, "public_profile_digest": digest}
