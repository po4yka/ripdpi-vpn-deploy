#!/usr/bin/env bash
# Point the ops checkout's origin at the repository over SSH with the executor deploy key,
# the only identity that may push the protected ops-receipts branch (W7 merge runs).
# Expects the ops checkout at $GITHUB_WORKSPACE/ops, OPS_REMOTE (git@github.com:<owner>/<repo>.git)
# and OPS_RECEIPTS_DEPLOY_KEY in the environment. GitHub's host key is pinned, never learned.
set -euo pipefail
umask 077
dir="$RUNNER_TEMP/ops-receipts-ssh"
mkdir -m 700 "$dir"
printf '%s\n' "$OPS_RECEIPTS_DEPLOY_KEY" > "$dir/key"
# GitHub's published ed25519 host key (api.github.com/meta, ssh_keys).
printf '%s\n' 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' > "$dir/known_hosts"
git -C "$GITHUB_WORKSPACE/ops" remote set-url origin "$OPS_REMOTE"
git -C "$GITHUB_WORKSPACE/ops" config core.sshCommand \
  "ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes -o IdentityAgent=none -o StrictHostKeyChecking=yes -o UserKnownHostsFile='$dir/known_hosts' -i '$dir/key'"
