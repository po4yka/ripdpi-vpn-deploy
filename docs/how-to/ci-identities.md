# CI identities and environments

> **Status:** Current · **Type:** how-to · **Tier:** — · **Reviewed:** 2026-11-28

CI operates the fleet from the private ops repository with its own identities: a CI age recipient, a CI admin SSH key, two Tailnet tags and scoped provider and state tokens. Each identity lives only in the GitHub environments that need it, and the operator can revoke each one alone. This page covers the environment matrix, the pull-request gate and the order of the live setup.

## Environment matrix

| Environment | Runs on | Secrets |
|---|---|---|
| `tofu-plan` | `pull_request_target` preview, schedule, push to `main` (merged `plan` request) | `STATE_PASSPHRASE`, `STATE_ACCESS_KEY_ID`/`STATE_SECRET_ACCESS_KEY` (state bucket `tofu-state-plan`), provider tokens (read-only where the provider offers one) |
| `tofu-apply` | push to `main` | the same names, with the `tofu-state-apply` identity and write tokens, plus `PLAN_AGE_KEY`, the age identity that decrypts the plans the preview saved (its public key is the `tofu-plan` variable `PLAN_AGE_RECIPIENT`) |
| `deploy-check` | `pull_request_target` preview, schedule, push to `main` (merged `dry-run` request) | `SOPS_AGE_KEY_PQ` (CI hybrid age identity), `CI_SSH_PRIVATE_KEY` |
| `deploy` | push to `main` | the same names as `deploy-check`, plus the read-only state identity of `tofu-plan` (`STATE_PASSPHRASE`, `STATE_ACCESS_KEY_ID`/`STATE_SECRET_ACCESS_KEY`): the promotion proof binds target and sentinel to their state digests |
| `ops-secrets` | push to `main` | `SOPS_AGE_KEY_PQ` only |
| `tailnet-policy` | push to `main` | `TS_POLICY_OAUTH_*` only |
| `ci-bootstrap` | push to `main` | `CI_BOOTSTRAP_TOKEN` only: a short-lived fine-grained token that writes the generated CI identities into their environments |
| `ops-receipts` | push to `main`, schedule (the `scheduled` receipt) | `OPS_RECEIPTS_DEPLOY_KEY` only: the executor deploy key, the one identity that may push the protected `ops-receipts` branch |

The four `tofu-*` and `deploy*` environments join the Tailnet with the environment secret `TS_AUTHKEY`. The Tailnet uses Tailnet Lock, which rejects unsigned node keys, and a join through an OIDC trust credential gets no key that can be signed in advance, so each environment holds its own reusable, ephemeral auth key tagged only `tag:ci-tofu` or `tag:ci-deploy`, with an expiry of at most 90 days. Create it in the Tailscale admin console, sign it on a device that holds a Tailnet Lock key (`tailscale lock sign file:<key file>`), and store only the signed form. A job passes it to `tailscale/github-action` as `authkey`. Its catalog entry records the expiry; replace the key before it expires.

An ephemeral runner gets a new Tailnet address on every join, so a node's reviewed SSH source sets cannot list it. Set `firewall_tailnet_ssh_admit_range: true` for the nodes that the `deploy*` environments manage, in each node's `config/deploy/<alias>/extra-vars.yml` of the ops repository: the firewall then accepts SSH on `tailscale0` from all of `100.64.0.0/10` and `fd7a:115c:a1e0::/48`, and the Tailnet policy grant from `tag:ci-deploy` to the node's SSH port decides which devices reach it. Public SSH and the other Tailnet ports do not change.

Provider token names are `HCLOUD_TOKEN`, `UPCLOUD_TOKEN`, `VULTR_API_KEY`, `SCW_ACCESS_KEY`/`SCW_SECRET_KEY` and `PORKBUN_API_KEY`/`PORKBUN_SECRET_API_KEY`. Every environment allows deployments from `main` only. The ops repository's `operator-merge-gate` ruleset blocks direct pushes, force pushes and deletion on `main` and lets only the owner merge, so the operator's merge is the approval for every mutating run.

`scripts/validate-ops-environments.py --root <ops checkout>` enforces the matrix on every workflow in the ops repository:

- a job uses only the secrets of its own environment, and every secret needs an environment;
- `tofu-apply`, `deploy`, `ops-secrets`, `tailnet-policy`, `ci-bootstrap` and `ops-receipts` run only on a push to `main`;
- preview environments run no mutating command (`make apply`, `deploy*`, `rotate-*`, `issue-*`, `tofu apply`, `sops` writes and similar);
- a `pull_request_target` job checks out the pull request head only into a separate directory and runs the `--pr` classifier before its first secret;
- `secrets: inherit`, the whole `secrets` context and dynamic environment names are refused;
- a `tailscale/github-action` join passes no `--accept-routes` in `args`: the action always runs `tailscale up --accept-routes`, and a second copy makes `tailscale up` refuse. Every runner therefore takes the egress node's `/32` subnet routes, and the Tailnet policy grant decides that only `tag:ci-deploy` reaches node public SSH through them;
- each environment secret has a `catalog.json` entry with `authority: gh-environment`, `environment`, `secret`, `scope`, `expires_at` and `revoke_procedure`.

With `--public-repo <public checkout>` it also refuses an `upstream.lock` revision that `origin/main` of the public repository does not contain.

## Pull-request previews

A preview job runs default-branch workflow code. Before any secret step it runs:

```bash
python3 scripts/validate-ops-environments.py --root <pr checkout> --pr <base sha> <head sha> --public-repo <public checkout>
```

The classifier prints a JSON verdict. `preview` (exit 0) means that the diff only adds `requests/<request-id>.yaml` files, changes boolean toggles (`enable_hysteria`, `enable_backups`, `enable_provider_firewall`, `additional_public_ip`) on existing `config/tfvars/<provider>/<workspace>.tfvars` files, or moves exactly one existing `[vpn]` host of `config/inventories/current.ini` from one cohort group to one other (each group named `vpn-<cohort>` with a profile in the public checkout's `ansible/group_vars/`). The job then builds the preview from the trusted tree plus those values. `defer` (exit 1) lists the reasons. The job then loads no credential, and the change gets its first credentialed run after the operator merges it. Other additions, deletions, renames, mode or symlink changes, any other inventory change, `known_hosts`, backend files, `.sops.yaml`, workflows, `fleet.mk` and `upstream.lock` always defer.

## Live setup order

Each step is a live action that needs the operator's authorization:

1. Create the eight environments with a deployment branch policy of `main` only. Confirm that the `operator-merge-gate` ruleset is active.
2. Generate the CI age identity and the CI SSH key in one `ci-bootstrap` run, so that the private halves exist only as environment secrets. The operator creates a fine-grained token limited to the ops repository with environment write access and the shortest expiry, stores it as `CI_BOOTSTRAP_TOKEN` in `ci-bootstrap`, and revokes it and deletes the secret after the run. The run refuses to replace an existing identity secret. Commit the public recipient to the ops `.sops.yaml` and the public key to the tfvars `admin_ssh_public_keys` lists and the inventory variables.
3. Run `sops updatekeys` over every `config/*.secrets.sops.yaml`, then dry-run and deploy `baseline` so that every node accepts both admin keys.
4. Import the live Tailnet policy byte for byte into `tailnet/policy.hujson`, then add `tag:ci-tofu` and `tag:ci-deploy` with their `tagOwners` and grants. Create a Tailscale OAuth client with only the policy-file write scope, store its ID and secret as `TS_POLICY_OAUTH_CLIENT_ID` and `TS_POLICY_OAUTH_SECRET` in `tailnet-policy`, and merge the `tailnet-policy` workflow. Each later push to `main` that changes the file runs the policy tests and then applies the file.
5. Issue the provider tokens and record a catalog entry for each environment secret. Then run the validator on the ops repository.
6. Create the executor deploy key for `ops-receipts`: add its public half as a deploy key with write access, store the private half as `OPS_RECEIPTS_DEPLOY_KEY` in the `ops-receipts` environment, and add a ruleset on `refs/heads/ops-receipts` that restricts creation and blocks updates, force pushes and deletion, with deploy keys as the only bypass; keep this the only deploy key with write access, because the bypass covers every deploy key. Record its catalog entry.

## Revocation

- **CI SSH key:** remove it from `admin_ssh_public_keys` and the inventory list, then deploy with the operator key. Do not deploy the removal with the CI key: `baseline` removes that key during the run, and the later plays lose their connection. `baseline` writes the admin `authorized_keys` exclusively from the list, so the key disappears from every node while the operator key stays. Delete the secret from `deploy-check` and `deploy`.
- **CI age identity:** remove the CI recipient from `.sops.yaml`, run `sops updatekeys` and rotate the data key (`sops rotate -i`) of every affected document, then replace the credentials that the identity could read. Delete the secret from `deploy-check`, `deploy` and `ops-secrets`.
- **Tailnet join:** revoke the environment's auth key in the Tailscale admin console, remove any runner node it left, then delete the environment's `TS_AUTHKEY` secret.
- **Tailnet policy and provider tokens:** revoke each one at its provider, following the `revoke_procedure` in its catalog entry, then delete the environment secret.
