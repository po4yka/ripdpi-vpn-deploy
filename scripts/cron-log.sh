#!/usr/bin/env bash
set -euo pipefail
tag=$1
shift
"$@" 2>&1 | logger -t "$tag"
