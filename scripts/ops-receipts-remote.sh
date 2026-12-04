#!/usr/bin/env bash
set -euo pipefail
umask 077
dir="$RUNNER_TEMP/ops-receipts-ssh"
mkdir -m 700 "$dir"
printf '%s\n' "$OPS_RECEIPTS_DEPLOY_KEY" > "$dir/key"
printf '%s\n' 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' > "$dir/known_hosts"
git -C "$GITHUB_WORKSPACE/ops" remote set-url origin "$OPS_REMOTE"
git -C "$GITHUB_WORKSPACE/ops" config core.sshCommand \
  "ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes -o IdentityAgent=none -o StrictHostKeyChecking=yes -o UserKnownHostsFile='$dir/known_hosts' -i '$dir/key'"
