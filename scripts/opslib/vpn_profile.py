"""Transport toggles and names of the deploy profiles.

Ansible replaces an earlier `vpn` map with a later one; it does not merge them. Each map must therefore set every
known `enable_*` toggle, and a loader that resolves a profile outside Ansible must replace the map too.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


class ProfileRefused(ValueError):
    """A refusal that names only a cohort or toggles, so a caller can print it."""


def manifest(root: Path = ROOT) -> dict:
    return yaml.safe_load((root / "ansible/role-tiers.yml").read_text(encoding="utf-8"))


def missing_toggles(vpn: dict, root: Path = ROOT) -> list[str]:
    """Known toggles that a `vpn` map does not set, in manifest order."""
    return [toggle for toggle in manifest(root)["toggle_role_map"] if toggle not in vpn]


def require_toggles(vpn: dict, root: Path = ROOT) -> None:
    missing = missing_toggles(vpn, root)
    if missing:
        raise ProfileRefused("vpn map does not set " + ", ".join(missing) + "; a later vpn map replaces the earlier one")


def retired_refusal(cohort: str, root: Path = ROOT) -> str:
    """The refusal that names the replacement of a removed profile, or an empty string."""
    replacement = (manifest(root).get("retired_profiles") or {}).get(cohort)
    return f"cohort {cohort} was removed; use {replacement}" if replacement else ""


def refuse_retired(cohort: str, root: Path = ROOT) -> None:
    refusal = retired_refusal(cohort, root)
    if refusal:
        raise ProfileRefused(refusal)
