#!/usr/bin/env python3
"""Prepare the promotion-proof inputs of one ops deploy target from its template and live state.

Usage: ops_deploy_promotion.py --root OPS --out DIR --secrets PLAINTEXT --sops-file FILE
           --age-key-file FILE --identity KEY --known-hosts PINS --inventory INI --digest DIGEST
           --revision SHA ALIAS

The ops repository keeps `config/deploy/<alias>/promotion.json` with two objects:
`provisioning` (the schema-1 provisioning manifest without its run-bound fields: source
revision, state directory, file paths and the `state_sha256` of each row) and `intent`
(the cloud promotion intent without `inputs` and without `target_identity.deployable_digest`).
This command adds those fields: the state digest of target and sentinel from
`tofu_state.pull`, the deployable digest and revision of the public checkout, the
runner-private paths, and, when the cohort needs AmneziaWG, the probe client's key from
the decrypted secrets. It writes the mode-0600 files that `make deploy` reads as
DEPLOY_PROMOTION_CONFIG_FILE and DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE, an SSH config
with one Host block per sentinel target (the CI identity and the pinned host keys), and an
empty mode-0700 state directory, and prints only their paths. Findings name a rule, never a value.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

import fleet_inspection
import recovery_promotion as promotion
import tofu_state
from opslib import safe_io

RUN_BOUND = {"schema_version", "target", "sentinel", "cleanup_manifest"}
ROW_FIELDS = {"provider", "environment", "inventory_alias", "server_id"}
CLIENT_STATUSES = {"active", "issued", "delivered"}


class InputError(Exception):
    """A template, state or secret input that a deploy must not use."""


def prepare(args: argparse.Namespace) -> dict[str, str]:
    alias, out = args.alias, Path(args.out)
    relative = f"config/deploy/{alias}/promotion.json"
    try:
        template = json.loads((Path(args.root) / relative).read_text())
        provisioning, intent = copy.deepcopy(template["provisioning"]), copy.deepcopy(template["intent"])
    except (OSError, ValueError, KeyError, TypeError):
        raise InputError(f"{relative}: missing or not a provisioning and intent template") from None
    if (not isinstance(provisioning, dict) or set(provisioning) != RUN_BOUND or not isinstance(intent, dict)
            or "inputs" in intent or "deployable_digest" in intent.get("target_identity", {})
            or any(not isinstance(provisioning[row], dict) or set(provisioning[row]) != ROW_FIELDS
                   for row in ("target", "sentinel"))
            or provisioning["target"]["inventory_alias"] != alias):
        raise InputError(f"{relative}: template fields do not match the run-bound contract")

    for row in ("target", "sentinel"):
        try:
            raw = tofu_state.pull(provisioning[row]["provider"], provisioning[row]["environment"])
        except tofu_state.StateError:
            raise InputError(f"{relative}: {row} state unavailable") from None
        if raw is None:
            raise InputError(f"{relative}: {row} state is empty")
        provisioning[row]["state_sha256"] = hashlib.sha256(raw).hexdigest()

    state = out / "promotion-state"
    state.mkdir(mode=0o700)
    provisioning.update(source_revision=args.revision, state_directory=str(state), sops_file=args.sops_file,
                        age_key_file=args.age_key_file, sentinel_identity=args.identity,
                        sentinel_known_hosts=args.known_hosts)
    intent["target_identity"]["deployable_digest"] = args.digest
    for sentinel in intent.get("liveness", {}).get("sentinels", []):
        sentinel["target"] = dict(intent["target_identity"])

    awg = None
    if "p2-amneziawg" in promotion.required_profiles(intent.get("cohort", "")):
        try:
            secrets = yaml.safe_load(Path(args.secrets).read_bytes())
            client = secrets["client_registry"][intent["client"]]
            key = client["awg_private_key"]
        except (OSError, yaml.YAMLError, KeyError, TypeError):
            raise InputError(f"{relative}: the probe client has no AmneziaWG key in the secrets") from None
        if client.get("status") not in CLIENT_STATUSES or not isinstance(key, str) or not key:
            raise InputError(f"{relative}: the probe client is not active")
        awg = out / "awg-probe.key"
        safe_io.create_private(awg, (key + "\n").encode())
    manifest = out / "provisioning.json"
    intent["inputs"] = {"provisioning_manifest": str(manifest), "sops_file": args.sops_file,
                        "age_key_file": args.age_key_file, "awg_key_file": str(awg) if awg else None}
    try:
        promotion.validate_intent(intent)
    except (promotion.PromotionError, ValueError, KeyError, TypeError):
        raise InputError(f"{relative}: the prepared intent is not a valid cloud promotion intent") from None

    ssh_text = sentinel_ssh_config(intent, provisioning, args)
    safe_io.create_private(manifest, json.dumps(provisioning, sort_keys=True).encode())
    configs = out / "promotion-configs.json"
    safe_io.create_private(configs, json.dumps({alias: intent}, sort_keys=True).encode())
    sinks = out / "baseline-failure-sinks.json"
    safe_io.create_private(sinks, json.dumps({alias: str(out / "baseline-failure.json")}).encode())
    ssh_config = out / "ssh_config"
    safe_io.create_private(ssh_config, ssh_text.encode())
    return {"DEPLOY_PROMOTION_CONFIG_FILE": str(configs), "DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE": str(sinks),
            "SENTINEL_SSH_CONFIG": str(ssh_config)}


def sentinel_ssh_config(intent: dict, provisioning: dict, args: argparse.Namespace) -> str:
    """One Host block per sentinel SSH target, with the settings the promotion scope compares.

    The probes pass HostName and HostKeyAlias themselves; the block fixes user, port, the
    single CI identity and the pinned host-key file, exactly as the operator's own block does.
    """
    try:
        host = fleet_inspection.select_hosts(args.inventory, [provisioning["sentinel"]["inventory_alias"]],
                                             read_key=False)[0]
    except (fleet_inspection.InspectionError, IndexError):
        raise InputError("the sentinel is not an inventory host") from None
    blocks = []
    for sentinel in intent.get("liveness", {}).get("sentinels", []):
        # The target is "[user@]alias"; a user in the target wins over the inventory user, as in ssh.
        match = re.fullmatch(r"(?:([a-z_][a-z0-9_-]{0,31})@)?([A-Za-z0-9][A-Za-z0-9_.-]{0,127})",
                             str(sentinel.get("ssh_target", "")))
        if not match:
            raise InputError("a sentinel SSH target is not [user@]alias")
        blocks.append("\n".join([
            f"Host {match.group(2)}", f"  User {match.group(1) or host['user']}", f"  Port {host['port']}", f"  IdentityFile {args.identity}",
            "  IdentitiesOnly yes", "  IdentityAgent none", f"  UserKnownHostsFile {args.known_hosts}",
            "  GlobalKnownHostsFile /dev/null", "  StrictHostKeyChecking yes", "  UpdateHostKeys no",
            "  ForwardAgent no", "  ForwardX11 no", "  ProxyCommand none", "  ProxyJump none", "  ControlMaster no",
            "  ControlPersist no", "  ControlPath none", "  PermitLocalCommand no", "  RequestTTY no"]))
    return "\n".join(blocks) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("root", "out", "secrets", "sops-file", "age-key-file", "identity", "known-hosts", "digest", "revision",
                 "inventory"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("alias")
    args = parser.parse_args(argv)
    try:
        written = prepare(args)
    except (KeyError, TypeError, AttributeError):
        # A malformed template names its file, never a value.
        print(f"ops_deploy_promotion: config/deploy/{args.alias}/promotion.json: malformed template", file=sys.stderr)
        return 1
    except InputError as error:
        print(f"ops_deploy_promotion: {error}", file=sys.stderr)
        return 1
    print(json.dumps(written, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
