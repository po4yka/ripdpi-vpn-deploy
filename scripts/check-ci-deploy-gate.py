#!/usr/bin/env python3
"""Read-only verification of the hosted credentialed-deploy environment gates."""

import json
import subprocess
import sys


REPOSITORY = "repos/po4yka/ripdpi-vpn-deploy"
ENVIRONMENTS = f"{REPOSITORY}/environments"
REVIEWED = "ci-real-deploy"
SCHEDULED = "ci-real-deploy-scheduled"
OPT_IN = "CI_REAL_DEPLOY_UNATTENDED"


class Unverified(Exception):
    pass


def has_required_reviewer(document: object) -> bool:
    if not isinstance(document, dict):
        return False
    rules = document.get("protection_rules")
    if not isinstance(rules, list):
        return False
    return any(
        isinstance(rule, dict)
        and rule.get("type") == "required_reviewers"
        and isinstance(rule.get("reviewers"), list)
        and any(
            isinstance(entry, dict)
            and entry.get("type") in {"User", "Team"}
            and isinstance(entry.get("reviewer"), dict)
            and isinstance(entry["reviewer"].get("id"), int)
            and entry["reviewer"]["id"] > 0
            for entry in rule["reviewers"]
        )
        for rule in rules
    )


def allows_only_main(document: object, policies: object) -> bool:
    if not isinstance(document, dict) or not isinstance(policies, dict):
        return False
    policy = document.get("deployment_branch_policy")
    entries = policies.get("branch_policies")
    return (
        isinstance(policy, dict)
        and policy.get("custom_branch_policies") is True
        and isinstance(entries, list)
        and len(entries) == 1
        and policies.get("total_count") == 1
        and isinstance(entries[0], dict)
        and entries[0].get("name") == "main"
        and entries[0].get("type") == "branch"
    )


def read_api(path: str) -> dict:
    try:
        result = subprocess.run(
            ["gh", "api", path], capture_output=True, text=True, check=False, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise Unverified("GitHub API unavailable; protection is unverified") from None
    if result.returncode != 0:
        raise Unverified("cannot read environment; protection is unverified")
    try:
        document = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise Unverified("invalid API response") from None
    if not isinstance(document, dict):
        raise Unverified("invalid API response")
    return document


def list_entries(path: str, key: str) -> list[dict]:
    listing = read_api(f"{path}?per_page=30")
    entries = listing.get(key)
    if (
        not isinstance(entries, list)
        or listing.get("total_count") != len(entries)
        or not all(isinstance(entry, dict) for entry in entries)
    ):
        raise Unverified(f"incomplete or invalid list of {key}")
    return entries


def main() -> int:
    try:
        if not has_required_reviewer(read_api(f"{ENVIRONMENTS}/{REVIEWED}")):
            print("CI deploy gate: required-reviewer protection is missing", file=sys.stderr)
            return 1
        print("CI deploy gate: required-reviewer protection verified")
        if all(entry.get("name") != SCHEDULED for entry in list_entries(ENVIRONMENTS, "environments")):
            variables = list_entries(f"{REPOSITORY}/actions/variables", "variables")
            if any(entry.get("name") == OPT_IN and entry.get("value") == "true" for entry in variables):
                print(f"CI deploy gate: {OPT_IN} is true but {SCHEDULED} is absent", file=sys.stderr)
                return 1
            print(f"CI deploy gate: {SCHEDULED} is absent; unattended scheduled runs are not set up")
            return 0
        document = read_api(f"{ENVIRONMENTS}/{SCHEDULED}")
        policy = document.get("deployment_branch_policy")
        custom = isinstance(policy, dict) and policy.get("custom_branch_policies") is True
        policies = read_api(f"{ENVIRONMENTS}/{SCHEDULED}/deployment-branch-policies") if custom else {}
        if not allows_only_main(document, policies):
            print(f"CI deploy gate: {SCHEDULED} must allow deployments from branch main only", file=sys.stderr)
            return 1
        print(f"CI deploy gate: {SCHEDULED} allows deployments from branch main only")
        return 0
    except Unverified as error:
        print(f"CI deploy gate: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
