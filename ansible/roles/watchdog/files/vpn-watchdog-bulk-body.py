#!/usr/bin/env python3
"""Write the exact payload-origin body of SIZE bytes to stdout.

The bytes match scripts/payload_probe_content.payload, which the operator's
serve-payload-probe.py origin verifies on upload and returns on download.
"""
import hashlib
import sys

PREFIX = b"vpn-deploy-payload-v1:"


def payload(size: int) -> bytes:
    return b"".join(hashlib.sha256(PREFIX + counter.to_bytes(8, "big")).digest()
                    for counter in range((size + 31) // 32))[:size]


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit() or not 65536 <= int(sys.argv[1]) <= 262144:
        print("vpn-watchdog-bulk-body: SIZE must be 65536..262144", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(payload(int(sys.argv[1])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
