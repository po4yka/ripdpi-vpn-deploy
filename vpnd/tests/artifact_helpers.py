"""Local synthetic command fixtures; never access operator state or providers."""

import os
from hashlib import sha256
import hmac
import json
import shutil
from pathlib import Path
import subprocess
import sys
import yaml
from vpnd.config import Context

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "vpnd/src"
SAMPLE = (REPO / "tests/fixtures/secrets-sample.yml").read_text()
SHARE_TOKEN = "test-token_12345"


def with_grant(contents, token=SHARE_TOKEN, profile="singbox", origin="https://sub.example.com:8444"):
    data = yaml.safe_load(contents)
    digest = sha256(token.encode()).hexdigest()
    data.setdefault("client_registry", {})["phone"] = {
        "status": "delivered", "token_hash_prefix": digest[:8], "token_sha256": digest,
        "token_expires": "", "delivery_options": {"format": profile, "expires": ""},
        "formats": [profile], "subscription_origin": origin,
    }
    if profile == "singbox":
        key = bytes(range(32))
        generation = sha256(b"vpn-client-authority-v1\0" + key).hexdigest()[:32]
        data["client_delivery_identity"] = {"version": 1, "key": key.hex(), "generation": generation}
        message = {"version": 1, "domain": "vpn-client-delivery", "client": "phone", "bindings": [],
                   "options": {"format": "singbox", "expires": ""}, "payload": {"outbounds": []}}
        expected = hmac.digest(key, json.dumps(message, sort_keys=True, separators=(",", ":")).encode(), "sha256")
        data["client_registry"]["phone"]["last_payload_identity"] = {
            "version": 1, "generation": generation, "digest": expected.hex(),
        }
    return yaml.safe_dump(data)


def private(path, content):
    path.write_text(content)
    path.chmod(0o600)
    return path


def share_makefile(root, emit="""printf '%s\\n' '{"outbounds":[]}'"""):
    (root / "Makefile").write_text(
        "_share-authority:\n\t@echo encrypted\n"
        'decrypt:\n\t@cp "$(SOPS_FILE)" "$(SECRETS_FILE)"\n'
        'clean:\n\t@rm -f "$(SECRETS_FILE)"\n'
        f"emit-singbox:\n\t@{emit}\n"
    )


def scaffold(root):
    for name in ["ansible/inventory", "terraform/providers/upcloud", "runtime", "bin"]:
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "Makefile").touch()
    subscription_fixture(root)
    return root


def subscription_fixture(root):
    scripts = root / "scripts"
    scripts.mkdir(exist_ok=True)
    shutil.copyfile(REPO / "scripts/resolve-subscription-port.py", scripts / "resolve-subscription-port.py")
    helper = scripts / "terraform-env.sh"
    helper.write_text("#!/bin/sh\nprintf '%s\\n' fixture-node\n")
    helper.chmod(0o700)
    group_vars = root / "ansible/group_vars"
    group_vars.mkdir(parents=True, exist_ok=True)
    (group_vars / "all.yml").write_text("subscription_port: 8444\n")


def context(root, explain=False):
    return Context(
        root,
        root / "ansible",
        root / "terraform/providers/upcloud",
        "test",
        "upcloud",
        root / "encrypted",
        root / "runtime/vpn-test.secrets.yaml",
        root / "config",
        explain,
        True,
    )


def environment(root, **extra):
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ["MAKEFLAGS", "MFLAGS", "GNUMAKEFLAGS", "MAKEFILES"]
    }
    env.update(
        HOME=str(root / "home"),
        XDG_CONFIG_HOME=str(root / "home/.config"),
        XDG_RUNTIME_DIR=str(root / "runtime"),
        VPN_ENV="test",
        VPN_PROVIDER="upcloud",
        PYTHONPATH=str(SOURCE),
        PATH=str(root / "bin") + os.pathsep + env["PATH"],
    )
    env.update(extra)
    return env


def command(root, *args):
    return [
        sys.executable,
        "-m",
        "vpnd",
        "--root",
        str(root),
        "--env",
        "test",
        "--provider",
        "upcloud",
        *map(str, args),
    ]


def cli(root, *args, input=None, **extra):
    return subprocess.run(
        command(root, *args),
        env=environment(root, **extra),
        input=input,
        text=True,
        capture_output=True,
        timeout=12,
    )


def executable(root, name, text):
    path = root / "bin" / name
    path.write_text(text)
    path.chmod(0o700)
    return path
