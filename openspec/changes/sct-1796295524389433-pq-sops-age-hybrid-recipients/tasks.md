# SCT-1796295524389433: Move SOPS and age recipients to hybrid ML-KEM-768 with X25519

## Objective

Every SOPS document and age file of the operator kit, the ops repository and CI is encrypted to one hybrid `age1pq1` recipient with a new data key, and every repository check detects and validates the hybrid format.

## Ownership

The detector and validator files listed in `design.md`, a new mixed-recipient check, the operator kit through its tooling, and the ops repository `.sops.yaml`. Steps 1 to 3 are repository-local; steps 4 to 6 touch credentials and need operator authorization. One writer.

## Execution

- [ ] SCT-1796295725895304 Detect hybrid age secret keys in gitleaks, the user-data policy, the operator kit scanner and vpnd doctor, with lab-key tests #feature !high @item:SCT-1796295524389433
- [ ] SCT-1796295751082517 Accept hybrid age recipients in the eight recipient validators, with tests for valid and malformed recipients #feature !high @item:SCT-1796295524389433
- [ ] SCT-1796295777807533 Refuse SOPS rules and documents that mix hybrid and classical age recipients, with a test #feature !high @item:SCT-1796295524389433
- [ ] SCT-1796295802906794 Make and store the hybrid identity, test its restore, and publish its recipient in the kit and the ops repository #feature !high @item:SCT-1796295524389433
- [ ] SCT-1796295829991776 Update and rotate every SOPS document, re-encrypt receipts, state backups and age files, and replace the CI identity #feature !high @item:SCT-1796295524389433
- [ ] SCT-1796295856125098 Rotate the secrets held in classical copies made before the move #feature !high @item:SCT-1796295524389433

## Verification

Planning: `./taskctl validate`, strict OpenSpec validation and `make docs-check`. Implementation: the matching unit tests, `make tf-policy-verify`, `make vpnd-test` and `make check`. Migration: a kit audit that counts recipient fields and stanza types without decryption, and a credentialed dry run with the new CI identity.
