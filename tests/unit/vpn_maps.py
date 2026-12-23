"""Complete `vpn` maps for tests that do not start from a committed profile."""
from pathlib import Path

import yaml

MANIFEST = Path(__file__).resolve().parents[2] / "ansible/role-tiers.yml"


def complete_vpn(**values):
    """Every known toggle off, then the given values."""
    return {**dict.fromkeys(yaml.safe_load(MANIFEST.read_text())["toggle_role_map"], False), **values}
