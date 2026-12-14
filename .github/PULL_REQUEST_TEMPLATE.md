## Spec and backlog

- Spec: <!-- docs/specs/... updated in this PR, or N/A when behaviour does not change -->
- Backlog: <!-- docs/backlog.md item this PR finishes and deletes, or N/A -->
- Decision: <!-- docs/decisions/NNNN-... for a non-obvious trade-off, or N/A -->

## Summary

<!-- What observable outcome does this PR deliver and why? -->

## Scope

- [ ] Terraform
- [ ] Ansible
- [ ] `vpnd` or scripts
- [ ] Documentation
- [ ] CI / GitHub automation
- [ ] Other: <!-- describe -->

## Evidence

<!-- Exact commands and the observed local, remote CI, dry-run, staging, live, client, and artifact evidence that apply. -->

## Checklist

- [ ] `make check` passes, or unavailable gates and their reason are recorded above
- [ ] A behaviour change updates its spec in the same commit
- [ ] No backlog item is deleted without observed evidence
- [ ] No secret, decrypted value, address feed, state, credential, or host inventory is exposed
- [ ] Changes to runtime policy remain disabled by default unless separately approved
