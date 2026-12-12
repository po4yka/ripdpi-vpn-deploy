# OPS-1797062557215404: Unify reviewed fleet and device operations

## Objective

Apply reviewed changes and deliver consistent credentials across retries.

## Ownership

- Device: scripts/device_lifecycle*, scripts/device-lifecycle.py, secrets/schema.json,
  tests/unit/test_device_lifecycle*, docs/how-to/device-lifecycle.md.
- Deployment: plan and deploy controllers, vpnd deploy and reconverge, reviewed
  apply callers and their tests. Only plan and apply targets in Makefile.
- Delivery: vpnd share, recipient pages, token issuer, restore guide and scripts,
  subscription guide and corresponding tests.
- Integration: CLI, shared contracts, remaining Make targets, generated references,
  task and final validation. Serialize shared file updates through integration.

Review fixes use these separate write scopes.

- Device owns the lifecycle, operation store, probe checks and their tests.
- Delivery owns the issuer, share command, recipient generations, route reader,
  registry schema and their tests. Device records the publisher origin in the lifecycle.
- Deployment owns promotion input snapshots and their focused tests.
- Integration owns deployment admission, recovery, automation, Make, node
  confirmation and runbooks. Integrate controller edits outside promotion handling.

## Execution

- [x] OPS-1797062671194601 Implement reviewed operations and test interrupted fleet and device changes #feature !crit @item:OPS-1797062557215404

## Verification

Run the relevant Python tests, make check and hosted CI. No fleet mutation.
