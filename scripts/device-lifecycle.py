#!/usr/bin/env python3
"""Review, resume and verify fleet device operations."""
import argparse
import json
import signal
import sys

from bootstrap_readiness import cancellation
from device_lifecycle import Lifecycle
from device_lifecycle_io import LocalIO, load_manifest, operation_locks
from operation_store import OperationConflict, dispatch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('plan', 'prepare', 'run', 'resume', 'status', 'verify'))
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--approve')
    args = parser.parse_args()
    try:
        manifest = load_manifest(args.manifest)
        authorities = [node['secrets_file'] for node in manifest['nodes']]
        with cancellation((signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)), operation_locks(authorities):
            operation = Lifecycle(manifest, LocalIO(manifest, args.manifest))
            result = dispatch(operation, args.command, args.approve)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (Exception, KeyboardInterrupt) as failure:
        reason, next_step = diagnostic(failure, args.command)
        print(json.dumps({"status": "refused", "reason": reason, "next": next_step}), file=sys.stderr)
        return 2


def diagnostic(error, command):
    if isinstance(error, OperationConflict):
        return str(error), "check-operation-identity-and-private-store"
    if isinstance(error, BlockingIOError):
        return "operation-busy", "wait-for-active-owner"
    if isinstance(error, KeyboardInterrupt):
        return "interrupted", "inspect-status-before-resuming"
    if isinstance(error, (FileNotFoundError, PermissionError)):
        return "private-input-unavailable", "check-paths-and-permissions"
    if isinstance(error, ValueError):
        reason = str(error)
        if reason in {"device-operation-incomplete", "resume-existing-device-operation-first",
                      "device-operation-not-prepared-or-manifest-changed", "device-source-changed",
                      "device-reviewed-input-changed", "device-authority-changed-during-operation"}:
            return reason, "inspect-status-and-original-inputs"
        if reason in {"exact-device-operation-approval-required", "device-already-exists-in-fleet",
                      "device-not-found-in-fleet", "device-has-no-active-grant-to-refresh",
                      "device-output-already-exists", "rotation-requires-published-delivery"}:
            return reason, "check-request-and-repeat-plan"
        if reason in {"device-native-probe-incomplete", "device-final-publication-unconfirmed",
                      "device-delivery-expired", "device-revocation-runtime-witness-incomplete"}:
            return reason, "inspect-status-runtime-and-publisher"
    if command == "verify":
        return "verification-unconfirmed", "check-runtime-and-publisher"
    if command in {"plan", "prepare"}:
        return "review-refused", "check-inputs-and-repeat-plan"
    return "operation-unconfirmed", "inspect-private-intent-before-resuming"


if __name__ == '__main__':
    sys.exit(main())
