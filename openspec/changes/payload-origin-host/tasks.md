# ANS-1795975692822275: Serve the payload probe from a dedicated operator origin

## Objective

A dedicated, reproducible HTTPS origin serves `/__throttle_probe` with the canonical bytes, so protocol-liveness promotion proofs on `main` have an operator-owned `probe_url` again.

## Ownership

`ansible/roles/payload_origin/`, `ansible/playbooks/payload-origin.yml`, `scripts/fleet_inspection.py`, `scripts/bootstrap-tailnet.py`, `scripts/install-sshd-recovery.py`, `scripts/ssh-ownership.py`, `tests/unit/test_payload_origin.py`, `tests/unit/test_bootstrap_tailnet.py`, `tests/unit/test_install_sshd_recovery.py`, `tests/snapshot/golden/payload_origin/`, `Makefile` (syntax check line), `.github/workflows/ci.yml` (Molecule matrix entry), `docs/how-to/payload-origin.md` and its index and link lines. One writer; the live step runs after the source merges.

## Execution

- [ ] ANS-1795976435714177 Add the payload_origin role with pinned nginx, certbot and the hardened loopback canary unit, plus Molecule proof of the probe round trip, 404 surface, no compression and idempotence #feature !high @item:ANS-1795975692822275
- [ ] ANS-1795976909105040 Add the payload-origin playbook with exact-host, VPN-state and Tailnet tag gates and the fixed public listener contract, plus its structure test and syntax check #feature !high @item:ANS-1795975692822275
- [ ] ANS-1795977292066579 Write the payload-origin runbook and link it from the payload probe and liveness docs #feature !high @item:ANS-1795975692822275
- [ ] ANS-1795977667756400 Provision the Hetzner host, DNS records and Tailnet tag, converge it and accept it with make probe-payload-throttle #feature !high @item:ANS-1795975692822275

## Verification

- Local: `python3 -m pytest tests/unit/test_payload_origin.py tests/unit/test_bootstrap_tailnet.py tests/unit/test_install_sshd_recovery.py tests/unit/test_fleet_inspection.py tests/unit/test_ssh_ownership_controller.py`, `make snapshot-check`, `make validate` (playbook syntax, ansible-lint), `make docs-check`, `make task-check`.
- Remote CI: the `payload_origin` Molecule job (converge, idempotence, verify) and the required aggregate on the PR head.
- Dry run: `ansible-playbook ansible/playbooks/payload-origin.yml --check --diff` against the new host.
- Live: `make probe-payload-throttle HOST=<name> UPLOAD=1 NO_STATE=1` verdict `ok`, and one cloud sentinel node receiving `200 131072` from the probe URL.
- Staging and client: not applicable; the host is not a VPN node and no client consumes it directly.
