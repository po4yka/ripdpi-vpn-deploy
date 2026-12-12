## Context

Multiple commands implement different checks for the same resources.

## Goals / Non-Goals

Use shared transaction rules across the CLI and Make. Keep all live effects out of source verification.

## Decisions

Use a private plan and check its identity on apply. Separate temporary encrypted intent,
completed summaries and observations. Release recipient data as one generation.
Resolve named device operations through the existing controller.

Validate each request with the same parser used for execution. Use a fresh
operation ID for each change. Lock the selected authorities in sorted order.
Bind the manifest to the inventory, host pins, transport keys and overrides.
Bind the review to the current documents, publisher snapshots and source.

The encrypted journal owns recovery. Keep full intent until the runtime,
publication and recipient output checks succeed. Then keep only the hashes,
counts and other completion evidence needed for later checks. Retain at most
64 records. Keep a private file per operation next to the authority for request
IDs, request digests and the most recent verification outcome. Never use that
index to authorize a mutation. If the process stops between the two writes,
resume from encrypted intent. Do not reconstruct credentials from the index.

Use one private target directory per recipient generation. Switch the current
link only after all files are ready. New handoffs stop if the previous bundle
has unexpected files. For snapshot recovery, restore the selected ID to a
private staging directory and review the files before promotion.

## Contracts and ownership

Make dispatches to the controllers. OpenTofu owns infrastructure, Ansible owns host state,
and SOPS protects pending credentials. The CLI owns input selection and safe output.

## Risks / Trade-offs

An interrupted change can hold credentials. Preserve resumable intent until settlement.
Do not make a failed health check a new write to a completed operation.
The index is local to one operator directory. Keep its backup with the
authority. Losing the index loses replay detection for evicted records.
Verification of a compact record cannot replay deleted credentials.

## Migration Plan

Finish pending operations on their original revision. Review new plans before apply.
Retain the last verified generation until the successor passes. Roll back code only after
reconciling active operations. Never restore retired access as part of rollback.
