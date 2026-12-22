#!/usr/bin/env python3
"""Validate the narrow, non-secret overrides accepted by live Make targets."""
from opslib.ansible_extra_vars import main

if __name__ == "__main__":
    raise SystemExit(main())
