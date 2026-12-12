# SCR-1797049457431581: Fix P1 audit failures

## Objective

Restore the delivery, network, telemetry and backup guarantees in this change.

## Ownership

Device lane owns scripts/device_lifecycle*.py, scripts/device-lifecycle.py, scripts/issue_sub_token.py, device journal schema and the migration functions in vpn-bootstrap.py.j2. Delivery lane owns vpnd, share tasks, nginx and non-migration handlers in vpn-bootstrap.py.j2. Network lane owns verify-public-listeners.py and smoke playbooks. Each lane owns its tests. Integration owns Makefile, bundle health, observability, backup, docs, task metadata and integration tests. Integrate shared template hunks serially. Only integration stages and commits.

## Verification

Run targeted regression tests and make check. Record external acceptance separately.

## Execution
- [x] SCR-1797049582154319 Repair P1 delivery, network, monitoring and recovery paths with regression tests #bug !high @item:SCR-1797049457431581
