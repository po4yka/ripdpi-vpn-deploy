# Run operations from the ops repository

> **Status:** Current · **Type:** how-to · **Tier:** TACTICAL · **Reviewed:** 2026-11-28

## Purpose and scope

Every operation that the operator runs from the MacBook can run from the private ops repository instead: a reviewed request file, merged by pull request, tells a trusted workflow what to do. This page defines the request file contract and its validator. It also describes the workflows and receipts that exist now. The open work, such as the cloud-session path, is in [the backlog](../backlog.md#run-plan-deploy-verify-rotate-and-issue-from-ops-repository-workflows).

## Write a request

Add one file `requests/<request-id>.yaml` to the ops repository in the same pull request as the change it acts on. The request ID is 3 to 63 lowercase letters, digits and hyphens, starts with a letter or digit, and equals the file name. A merged request is immutable: to run an operation again, add a new request.

```yaml
schema_version: 1
request_id: deploy-node-c-release
operation: deploy
targets: [node-c]
reason: roll out the pinned release
```

| Field | Required | Value |
|---|---|---|
| `schema_version` | yes | `1` |
| `request_id` | yes | The file name without `.yaml` |
| `operation` | yes | One operation from the table below |
| `targets` | yes | A list of unique names; empty for `tailnet-policy` and `none` |
| `parameters` | only where the table lists them | A mapping with the listed keys; only a key marked optional can be absent |
| `reason` | no | Text of at most 500 characters |
| `reconciles` | no | ID of one earlier unsuccessful mutation with the same inputs |

| Operation | Targets | Parameters |
|---|---|---|
| `plan`, `apply`, `destroy`, `dns` | `<provider>/<environment>`, for which `config/tfvars/<provider>/<environment>.tfvars` exists; `dns` accepts only `porkbun/<environment>`, because it applies the whole plan of its root | none |
| `dry-run`, `deploy`, `verify`, `acceptance`, `rotate-credentials` | Inventory host aliases from `config/inventories/*.ini` | none |
| `issue-device` | Inventory host aliases | `device` (lowercase name, at most 32 characters) and `recipient` (the device owner's age public key, `age1…`); optional `xray_cohorts` (a list of cohort names) and `awg_instance` |
| `revoke-device` | Inventory host aliases | `device` |
| `set-recipient` | Inventory host aliases, exactly the hosts of the device | `device` and `recipient` (the device owner's age public key, `age1…`) |
| `deliver-device` | Inventory host aliases | optional `device` |
| `tailnet-policy` | none | none |
| `none` | none | none |

A pull request that changes anything outside `requests/`, `receipts/` and README files must add at least one request; use `operation: none` for a configuration change that needs no run.

## Validate a request

```bash
scripts/validate-ops-request.py --root <ops checkout>
```

```bash
scripts/validate-ops-request.py --root <ops checkout> --pr <base commit> <head commit>
```

The first form checks every `requests/*.yaml` (or the request files you name) against the targets of the working tree. The second form checks a pull request at its head commit: every added request must be valid, no merged request may change or disappear, and a change outside `requests/` needs a new request. The validator refuses unknown fields, operations, targets and parameters, a repeated YAML key, template or shell syntax (`{{`, `{%`, `$`, backticks, `;`, `|`, `&`, `<`, `>`, backslash) and values that look like secrets (private key headers, known token prefixes, long unbroken key-like strings). Only the `recipient` parameter may hold a long key, and only a well-formed age public key. Findings name fields and paths, never values. It exits 0 when clean, 1 with findings and 2 on usage or repository errors. It reads no credentials, so a workflow runs it before its first secret.

## Check the content of every change

The `content` workflow (`templates/ops-repo/.github/workflows/content.yml`) runs for each pull request and for each push to `main`. It has no secrets. It does these checks:

1. The revision in `upstream.lock` is on the public `main` branch. The daily `scheduled` workflow does the same check. The revision must also contain the files that this workflow uses, so a pin cannot go back to a revision from before this check.
2. `scripts/validate-ops-repo.py` accepts the tree.
3. gitleaks finds no secret. For a pull request it reads each new commit, and on `main` it reads the complete history. It uses the rules of the public repository, reads files that `.gitattributes` marks as binary, reads the changes of merge commits, and ignores `gitleaks:allow` comments. It prints `file:rule:line` and the commit, not the secret.

For a false positive, add the printed `file:rule:line` to `.gitleaksignore`, so that the exception is visible in the pull request. Do not use the form with a commit, because a squash or a rebase changes the commit. The line is the line in the commit that added the text, so rebase the branch on the current `main` as one commit before the merge. If the check on `main` prints a different line, add that line in a new pull request. Review each change of `.gitleaksignore` as a security exception.

A pull request uses the validator and the rules of the trusted base revision. On `main`, the `route` job starts only after this check passes, so a failed check stops every job of `merge-execute` until the problem is solved. The daily `scheduled` checks are read-only and continue. In a pull request, `classify` waits for this check, so a failed check also stops the previews.

To adopt the workflow in an existing ops repository:

1. Set `upstream.lock` to a public revision that contains `.github/actions/install-gitleaks`, and merge that pull request.
2. From the public checkout at that revision, run `gitleaks git --redact --ignore-gitleaks-allow --config .gitleaks.toml --log-opts "--text --diff-merges=first-parent HEAD" <ops checkout>`. These are the options of the workflow. Rotate each real secret, and add an exception for each finding that stays in the history. A finding without an exception stops every job on `main`.
3. Copy the four files from `templates/ops-repo/.github/workflows/`, and merge that pull request.
4. Make `content / validate` a required status check in the ruleset of the default branch, and require branches to be up to date before a merge. Without this step a pull request with a failed check can still merge.

If the check finds a secret, treat the secret as exposed. Removal in a later commit is not sufficient. Rotate it ([rotate](rotate.md)), then add the exception.

## Preview a pull request

The ops repository's `pr-preview` workflow (canonical copy: `templates/ops-repo/.github/workflows/pr-preview.yml` in the public repository) runs on `pull_request_target`, so it always executes the trusted base. It checks the pull request head out only as data under `pr/` and fetches its commits into the trusted clone. Before any secret it runs `validate-ops-request.py --pr` and the untrusted-input classifier `validate-ops-environments.py --pr`; a pull request may add request files, flip the reviewed boolean toggles of existing tfvars and move exactly one inventory host from one cohort group to one other, and anything else waits for the operator's merge. The job summary shows the verdict and its reasons.

For a `preview` verdict with `plan`, `apply`, `destroy` or `dns` requests, one job per target runs in the `tofu-plan` environment. It applies only the validated toggles to the base configuration, joins the Tailnet with the environment's pre-signed `TS_AUTHKEY` as `tag:ci-tofu`, and runs `make plan` with the read-only state identity. Provider APIs and the state backend go through the egress proxy (`HTTPS_PROXY`, from the environment variable `EGRESS_PROXY_HOST`, the proxy's Tailnet IPv4); provider downloads go direct. The job is named `plan (<target> @ <base>)` and runs `scripts/ops-ci-tofu.sh plan`; for a `destroy` request it is named `destroy-plan (<target> @ <base>)` and runs `scripts/ops-ci-tofu.sh destroy-plan`, which saves the destroy plan of `scripts/destroy.sh --save-plan` instead. A pull request that both destroys a root and plans or applies it fails its preview. The summary lists the action counts, the policy result and one line for each changed resource: actions, address and the attributes that force a replacement. Deletions and replacements come first. It contains no attribute values. Read these lines before you merge an `apply` or `destroy` request. The script prefixes the binary plan with `tofu-v2 <plan|destroy-plan> <provider>/<environment>` and one newline. It encrypts the complete file with `PLAN_AGE_RECIPIENT` and prints the SHA-256 of that file before encryption. The job uploads the ciphertext as the artifact `tofu-v2-plan-<provider>_<environment>-<sha256>` (`tofu-v2-destroy-plan-…` for a destroy) with 7 days of retention. Only `tofu-apply` holds the matching identity `PLAN_AGE_KEY`.

A `dry-run` or `deploy` request, and a cohort move of a host (its protocol toggles come from the cohort profile), gets a dry-run preview in `deploy-check` of the base configuration with only the validated cohort move rebuilt into the base inventory (the head's inventory file is never used), one job per target and one target at a time; the summary names each cohort change. The job joins the Tailnet as `tag:ci-deploy`, reaches node public SSH through the egress node's `/32` routes and management SSH through the Tailnet range that `firewall_tailnet_ssh_admit_range` admits, writes `CI_SSH_PRIVATE_KEY` to a runner-private file in place of the inventory's operator key path, and materializes the node's `config/deploy/<alias>/` inputs with `scripts/ops_deploy_inputs.py` ([layout](../reference/ops-repository.md#layout)). It runs `make decrypt`, `make dry-run` and `make clean`, and the summary shows only the play recap and the names of the changed and failed tasks. `verify` and `acceptance` get no credentialed preview yet; the summary says so, and the merge run validates those requests.

`pull_request_target` is a trigger zizmor reports as dangerous. The workflow keeps it because the request path needs a preview with credentials: it never runs pull request code, checks the head out only as data, and loads no secret before both validators pass.

## Claim and record a merged request

A merged request runs once. `scripts/ops_execution.py` keeps the execution state on the ops repository branch `ops-receipts`: `state/<request-id>.json` holds the claim (request digest, operation, targets, run, phase, outcome) and `receipts/<request-id>/<run>.json` one receipt per run (request ID, operation, targets, public revision from `upstream.lock`, ops commit, environment, approver, run URL, outcome). Every write is one commit on top of the branch tip that it read, pushed without force, so a concurrent writer is refused instead of overwriting a record.

```bash
python3 scripts/ops_execution.py pending --root <ops checkout>
python3 scripts/ops_execution.py claim --root <ops checkout> --request <id> --run <run id>
python3 scripts/ops_execution.py record --root <ops checkout> --request <id> --run <run id> --outcome success --environment deploy-check --run-url <run URL> --approver <login>
```

- `pending` lists the merged requests without a `success` outcome. A request it cannot accept (malformed, or an ID whose file changed after its claim) is listed with a `refused` category instead of being dropped.
- `claim` skips a successful request. It refuses a changed request file and a second claim for an unsuccessful mutation. Check the durable result before you submit a new mutation. To reconcile a failed request, add `reconciles: <earlier-request-id>` to the new request. The two claims must have the same operation, targets, parameters (including device) and tree outside `requests/`. A changed configuration or an old claim without an input digest requires separate review. On success, `pending` lists the referenced request with `superseded_by`. A successful preparation only confirms the offline step. Check the separate deploy receipt before you rely on a revocation. A failed or interrupted read-only request can be claimed again.
- `record` accepts only the run that holds the claim (a re-run of that run may replace the recorded failure of a read-only request, never the failure of a mutation or a success) and only an `https://github.com/` run URL without credentials or a query.

The `merge-execute` workflow runs these commands after each push to `main`. Its `route` job claims every pending `none`, `plan`, `dry-run` and previewed `deploy`, `apply`, `dns` and `destroy` request, the `plan` job plans each claimed root of a `plan` request on the merged tree in `tofu-plan` and keeps no plan, the `dry-run` job validates the merged requests again and dry-runs each claimed target in `deploy-check` with `scripts/ops-ci-host.sh dry-run` (the same script as the pull request preview), and the `record` job writes each request's outcome (success only when every one of its target jobs succeeded) and a receipt. A refused request is named in the summary and as a warning and does not stop the others. The record job checks all pages of the current attempt against the routed jobs. Each target must have exactly one success. The offline preparation and delivery jobs each cover all targets of one request in a single job. Missing, duplicate or unexpected results prevent success. A partial rerun cannot borrow successes from a previous attempt. All attempts share the same run ID for the claim. The receipt names the person who merged to `main` as the approver. `issue-device`, `revoke-device`, `set-recipient` and `rotate-credentials` run in the `ops-secrets` job (see "Prepare device credentials offline"). The `ops-delivery` job handles `deliver-device`. `verify`, `acceptance` and `tailnet-policy` stay unclaimed until their merge execution lands, and the summary names them.

A merged `deploy` request runs only on the inputs that its pull-request preview dry-ran: `ops_execution.py previewed` finds the pull request that merged the request and the latest `pr-preview` run on its head. That run must have succeeded, and its dry-run jobs (`dry-run (<target> @ <base>)`, where the base is the ops commit the preview checked out) must have succeeded for every target on one base. The merged tree must equal that base outside `requests/`, so a configuration change merged after the preview refuses the deploy. When the pull request merges while its preview still runs, the route waits for that run before it decides: at most 2 hours in all for the previews of one route run, inside the route job's 150-minute limit. The dry-runs of a preview run one target at a time, so a three-node preview takes about 50 minutes. The claim and the receipt record the preview run. Otherwise the request is claimed, recorded as `failure` without any host action, and needs a new request after a new preview. A previewed deploy runs `scripts/ops-ci-host.sh deploy` in the `deploy` environment, one target at a time and only in the first attempt of the workflow run (a re-run refuses, because the earlier attempt may have changed hosts; reconcile, then merge a new request): the same dry-run first, then `make deploy` and `make verify`. Before the deploy it installs the pinned sing-box and Xray (`scripts/install-liveness-engines.py`), initializes the state backend of target and sentinel with the read-only plan identity, and prepares the promotion proof from `config/deploy/<alias>/promotion.json` with `scripts/ops_deploy_promotion.py`: the provisioning manifest and the cloud promotion intent of the node without their run-bound fields, which that script binds to the current state digests, the public revision and deployable digest, the CI SSH key, the pinned host keys and, for an AmneziaWG cohort, the probe client's key from the decrypted secrets.

A merged `apply` or `dns` request applies only the plan that its pull-request preview saved. `previewed` requires a successful `plan (<target> @ <base>)` job for every target on one base, the same merged-tree check as for a deploy, and exactly one unexpired `tofu-v2-plan-<provider>_<environment>-<sha256>` artifact per target in that preview run; otherwise the request is recorded as `failure` with nothing applied. The `apply` job runs in `tofu-apply`, one target at a time and only in the first attempt of the workflow run. It downloads the artifact by ID and requires exactly one file named `<artifact>.age`. Before backend initialization, `scripts/ops-ci-tofu.sh apply` decrypts the file with `PLAN_AGE_KEY` and checks the digest, plan kind and target. It passes only the original plan bytes and their target-specific approval to `make apply`. The policy runs again. OpenTofu refuses a plan whose state changed after the preview. Run a fresh preview for any older artifact. A change to the configuration therefore needs two merges: the change with a `plan` request (its first credentialed plan runs after the merge), then an `apply` request alone, whose preview saves the plan that the merge applies. An interrupted apply leaves its claim `running`; the next run refuses it with `mutation-needs-reconciliation` until a successful request explicitly names it in `reconciles` and matches its input digest. Two `apply` requests for one root in one push share one saved plan, so the second finds it stale and fails. A preview that was re-run in full may hold two plans of one root and then refuses the apply with `saved-plan-unavailable`: push a new commit to get one fresh preview.

A merged `destroy` request works the same way with its own plan kind: `previewed` requires the `destroy-plan (<target> @ <base>)` jobs and one `tofu-v2-destroy-plan-…` artifact per target, so a plan saved for an `apply` never serves a destroy and the reverse. Its targets must be server roots (`upcloud`, `hetzner`, `vultr`, `scaleway`) outside `ci-staging-*`, whose manifest-bound cleanup stays with `make staging-destroy`. The `apply` job runs `scripts/ops-ci-tofu.sh destroy`, which is `scripts/destroy.sh --apply-saved-plan` with the decrypted plan: it lifts `prevent_destroy` for that root only during the run, refuses a plan that does not delete the root's server or that changes any managed resource other than by deleting it, and applies the plan without the plan policy (which refuses every server deletion). The preview plans with `-lock=false`, because its state identity is read-only. The operator's merge replaces the typed hostname and `DESTROY` confirmations, and the receipt on `ops-receipts` is the durable record: the audit log of the runner ends with the job. Remove the destroyed node from the ops inventory, its tfvars and its `config/deploy/<alias>/` inputs in a later pull request with a `none` request.

Only the executor writes `ops-receipts`: a deploy key with write access, held as an environment secret that only `main` can use and listed as the only bypass of the branch ruleset, which blocks creation, other pushes, force pushes and deletion. A ruleset bypass covers every deploy key of the repository, so the executor key must be the only deploy key with write access.

## Prepare device credentials offline

The `ops-secrets` job of `merge-execute` prepares a merged `issue-device`, `revoke-device`, `set-recipient` or `rotate-credentials` request. It locks and reads the encrypted documents `config/<env>.secrets.sops.yaml` for every VPN node in `config/inventories/current.ini`. The CI age key must open all of them. It edits only the target documents and makes no host connection. Before issuance, recipient registration or rotation, it builds each proposed configuration and encrypts it to the recipient in memory. It discards that ciphertext. The job prints no secret, URL or QR code. Use a separate request for [encrypted delivery](#deliver-client-configurations-encrypted).

The job commits only the changed `*.sops.yaml` files, one prepared request and `config/device-generation` to the branch `ops-secrets/<request-id>` and opens a pull request. The operator reviews and merges that pull request. If the branch already exists, the job does not generate a second time and only makes sure that a pull request exists. A request is refused when the device already exists (`issue-device`) or does not exist (`revoke-device`), and the refusal category is printed in the job log.

The job can use the latest `main` only if the source request and every path outside `requests/` still match the claimed revision. A change stops the job before checkout with `inputs-changed-since-claim`. Review the new inputs and submit a new request. The parent of a preparation branch must pass the same comparison before reuse. The commit also adds a request `requests/prepared-<first 16 hex digits of the SHA-256 of the request ID>.yaml` of operation `none`, so that the pull request meets the ops pull request rule; the job runs `scripts/validate-ops-request.py` on the prepared tree before it commits. The pull request body names the source request and its targets. A pull request that `GITHUB_TOKEN` opens starts no `pr-preview` run and no `content / validate` check. The owner closes the pull request and opens it again, which starts both, then reviews and merges it. The job runs `scripts/validate-ops-repo.py` on the prepared tree before the commit.

If a pull request from this repository for the branch is merged, the job generates nothing. A branch that exists is used only if it is one commit by `ops-executor` on an ancestor of `main` that adds or changes at least one secrets document, the matching generation pointer and the prepared request, with no other edits; otherwise the job fails with `prepared-branch-untrusted`. A trusted branch with an open pull request needs nothing more, a trusted branch without a pull request gets one only if its parent is the current tip of `main` (otherwise the job fails with `prepared-branch-stale`: delete the branch and merge a new request), and a pull request closed without a merge fails the job with `prepared-pull-request-closed`. Pull requests from forks are ignored.

The request validator uses the pinned age binary to check each classic or hybrid recipient, including its checksum. This check cannot prove that the owner still has the identity. Resolve any invalid recipient or unsupported profile before retrying.

An `issue-device` request stores its `recipient` age key in the registry entry of the device (`delivery_recipient`, encrypted with the rest of the document); a revocation removes it. An `issue-device` request can set the optional parameters `xray_cohorts` (a list of cohort names) and `awg_instance`. The job applies them to every target. Without them, a node that has Xray cohorts is refused. The job refuses when any VPN authority has an unfinished device operation (`device-operation-in-progress`). A `revoke-device` request must target every host with credentials or a registry entry for the device and all hosts that those entries list (`revoke-targets-must-cover-device-hosts`).

Use `set-recipient` for an active device that has no recipient, including after a live `device-lifecycle` replacement. List exactly the hosts of the device. All copies must agree on the ordered host list. CI checks the current configuration and tests encryption to the supplied age key before it adds `delivery_recipient` on every host. This changes no credential. Once the prepared pull request merges, you can request `rotate-credentials` or `deliver-device` immediately. No deploy is necessary.

CI refuses a missing device (`device-not-found-in-fleet`), an inactive device (`device-not-active`), a different host set (`set-recipient-targets-must-match-device-hosts`) or an existing recipient (`device-recipient-already-set`). To replace a recipient, revoke the device and issue it under a new name. The revoked name stays in the registry, so `issue-device` refuses it (`device-already-exists-in-fleet`). A later success for a different device cannot reconcile a failed request. Reconciliation requires an explicit `reconciles` reference and matching input digests.

The pull request does not deploy anything. After the merge of an issuance, a revocation or a rotation, file a normal `deploy` request for the host aliases that the pull request body names. The pull request preview of that request dry-runs the merged secrets. A revocation also adds the token hashes of the device to `subscription.revoked_tokens`, which the deploy applies.

A `rotate-credentials` request takes no parameters. The job replaces the credentials of every active device on the targets (new Xray identity, passwords and AmneziaWG keys, same cohorts and AmneziaWG instance), adds the old token hashes of each device to `subscription.revoked_tokens`, and keeps `delivery_recipient`. It refuses with `rotation-device-without-recipient` when one active device has no recipient, and with `rotate-targets-must-cover-device-hosts` when the targets differ from the hosts of a device. A rotation cuts off every device on the node until the device receives its new configuration, so file the `deliver-device` request for the same targets right after the deploy succeeds. A device that was issued before recipients were stored needs a merged `set-recipient` request or a re-issue first.

Offline revocation cannot see a grant whose token hash is no longer in the registry. A live revocation through `device-lifecycle` covers those grants.

The generation pointer contains the prepared request ID. Two preparations from the same generation conflict, even on separate targets. Merge one reviewed change, close the stale pull request and submit a fresh request against the new generation. Never resolve this conflict by selecting one pointer and keeping both credential changes.

If `device-transaction-recovery-required` appears, stop using that checkout. The encrypted backups in `config/.device-transaction/before` belong to the interrupted batch. Preserve the checkout for reconciliation. In CI, verify the branch and pull request state before retrying from a clean checkout of the reviewed revision. Never commit the recovery directory.

An `ops-secrets` receipt with `stage: preparation` and `outcome: success` can mean that the pull request is still open. Check the merge separately. For credential changes, also check the deploy receipt and verify activation or revocation on the affected nodes. A closed pull request without a merge causes the preparation job to fail if it runs again.

## Deliver client configurations encrypted

After the `deploy` of an issuance or a rotation succeeds, merge a `deliver-device` request. Use the same host aliases in `targets`. Set the optional `device` parameter for a single device. Otherwise the job delivers to every active device on the targets. All registry copies must agree on the ordered host list and recipient. A device without a recipient fails with `device-without-recipient`.

The `ops-delivery` job decrypts the merged secrets documents in memory. It builds every required file for each device and encrypts it with age to the stored `delivery_recipient`. It writes only ASCII-armored ciphertext. `scripts/ops_client_delivery.py check` checks file names and age armor before upload. If any file fails, the job publishes no part of the batch.

Download the artifact `client-delivery-<request-id>` within 3 days. The summary lists each device and file. Use the suffix to identify the client format. Open every applicable file with the identity of the device. A mixed profile can require several files.

A request that specifies a device name accepts only `[a-z0-9][a-z0-9-]{0,31}`. For an existing device such as `Phone_1`, omit `device` to deliver to all active devices on the targets. Rotation and batch delivery preserve the exact registry name.

| Transport | Encrypted file |
| --- | --- |
| REALITY and Hysteria2 | `<device>.json.age` for sing-box |
| XHTTP | `<device>.xray.json.age` for native Xray; each loopback listener requires the account in its `settings.accounts` |
| AmneziaWG | `<device>.<provider>.<env>.awg.conf.age` with the matching device key |
| Naive | `<device>.<provider>.<env>.naive.txt.age` |

The RIPDPI bundle is not delivered here, because it needs an attested node address that CI does not have. Why the recipient lives in the registry and why delivery is a separate request: [decision 0035](../decisions/0035-encrypted-client-delivery-in-ops-ci.md).

## Check the fleet on a schedule

The `scheduled` workflow runs daily at 04:17 UTC on `main` and needs no request. Its `drift` job runs `scripts/ops-ci-tofu.sh drift <provider>/<environment>` in `tofu-plan` for every root that has a `config/tfvars/<provider>/<environment>.tfvars` file: it plans the default branch, keeps no plan, and fails with `drift in <root>: <n> resource changes` when the plan has any change other than `no-op` or `read`. Its `verify` job runs `scripts/ops-ci-host.sh verify <alias>` in `deploy-check` for every host with a `config/deploy/<alias>/extra-vars.yml` file (a host without this optional file gets no scheduled check): it runs `make verify` with `VPN_SCHEDULED_VERIFY=1` and then `make security-verify`. Deploy the updated watchdog role before you enable this schedule. The authenticated check starts `vpn-watchdog-probe.service`. This unit uses the shared probe lock, sends real test traffic and writes results to the journal. It cannot update the watchdog budget, send watchdog notifications or start recovery. If the unit is absent, the check fails. An ordinary operator run of `make verify` still uses the active watchdog and can restart services. A drifted root or a failed check fails the run, so GitHub notifies the operator.

The `record` job then runs `scripts/ops_execution.py scheduled --root <ops checkout> --run <run id> --run-url <run URL> --checks <file>`, which writes `receipts/scheduled/<run id>.json` on `ops-receipts`. The receipt lists every drift and verify check with its target, environment and outcome, the ops commit and public revision, and the outcome of the run. The recorder compares the current attempt with the committed tfvars and host inputs. It fails for a missing, duplicate, unexpected or unsuccessful check. `ops-receipts` is the only mutating environment that may run on the schedule; `scripts/validate-ops-environments.py` refuses any other.
