"""Validate an ops device recipient with the installed age implementation."""
from functools import lru_cache
import re
import subprocess

AGE_RECIPIENT = re.compile(r"age1(?:pq1[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{1952}|[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{58})")


@lru_cache(maxsize=256)
def valid_recipient(value: str) -> bool:
    if not AGE_RECIPIENT.fullmatch(value):
        return False
    try:
        result = subprocess.run(["age", "--recipient", value], input=b"", capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.startswith(b"age-encryption.org/v1\n")
