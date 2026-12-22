"""Operator CLI for vpn-deploy."""

from pathlib import Path
import tomllib


def version():
    manifest = Path(__file__).resolve().parents[2] / "pyproject.toml"
    return tomllib.loads(manifest.read_text())["project"]["version"]
