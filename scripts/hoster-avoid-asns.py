#!/usr/bin/env python3
"""Print the avoid-tier hoster ASNs from contract/hoster-asn-tiers.json, space separated.

Single source of truth for scripts/asn-drift.sh and scripts/scan-reality-targets.sh.
Fails closed: a missing or malformed file exits non-zero with a message and no ASN output.
"""
import json
import sys
from pathlib import Path

TIERS = {"avoid", "acceptable", "unmeasured"}
DEFAULT = Path(__file__).resolve().parents[1] / "contract" / "hoster-asn-tiers.json"


def load(path: Path) -> list[dict]:
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
        for e in entries:
            # type() rather than isinstance(): JSON true is a Python bool, which isinstance() accepts as an int.
            if not (type(e["asn"]) is int and e["asn"] > 0 and isinstance(e["family"], str) and e["family"]
                    and e["tier"] in TIERS):
                raise ValueError(f"bad entry {e!r}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"hoster-avoid-asns: cannot use {path}: {exc}")
    return entries


if __name__ == "__main__":
    entries = load(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
    avoid = [str(e["asn"]) for e in entries if e["tier"] == "avoid"]
    if not avoid:
        sys.exit("hoster-avoid-asns: no avoid-tier entries; refusing to run unfiltered")
    print(" ".join(avoid))
