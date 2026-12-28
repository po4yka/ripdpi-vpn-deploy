#!/usr/bin/env bash
set -euo pipefail
export ANSIBLE_COLLECTIONS_PATH="$PWD/.ansible/collections"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for attempt in 1 2 3; do
  if ansible-galaxy collection install -r requirements.yml --collections-path "$ANSIBLE_COLLECTIONS_PATH" 2>&1 | tee "$work/galaxy.log"; then
    exit 0
  fi
  if [ "$attempt" -lt 3 ]; then
    sleep $((attempt * 10))
  fi
done
if ! grep -Eq 'galaxy[.]ansible[.]com.*HTTP Code: 5[0-9]{2}' "$work/galaxy.log"; then
  exit 1
fi
while read -r digest archive; do
  if [[ ! $digest =~ ^[0-9a-f]{64}$ || ! $archive =~ ^[a-z._]+-[0-9a-f]{40}\.tar\.gz$ ]]; then
    echo "invalid collection archive pin" >&2
    exit 1
  fi
  repo=${archive%-*}
  revision=${archive##*-}
  curl -fsSL --retry 4 --retry-delay 10 --retry-max-time 480 --connect-timeout 10 --max-time 120 \
    "https://codeload.github.com/ansible-collections/$repo/tar.gz/${revision%.tar.gz}" -o "$work/$archive"
  echo "$digest  $work/$archive" | sha256sum -c -
  tar -xzf "$work/$archive" -C "$work"
done < ".github/actions/setup-ci-python/collections.sha256"
ansible-galaxy collection install --offline --collections-path "$ANSIBLE_COLLECTIONS_PATH" "$work"/*/
ansible-galaxy collection install --offline --collections-path "$ANSIBLE_COLLECTIONS_PATH" -r requirements.yml
