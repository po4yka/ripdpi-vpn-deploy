#!/usr/bin/env python3
"""Bind temporary staging cleanup to exact Terraform and UpCloud resources."""
import sys

from opslib.staging_cleanup_guard import GuardError, main

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except GuardError as exc:
        print(f"staging cleanup guard: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
