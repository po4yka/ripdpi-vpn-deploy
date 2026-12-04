# 0018 — Operator script and CI controller decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

The `scripts/` tree holds the template render check, the transport activation check, the disposable CI deployment tooling (secrets generation, the loopback liveness sentinel and the real-deploy executor), the client payload renderer, the client delivery identity and drift check, the cloud-init schema container client, the console bootstrap guest helper, the secrets decryption wrapper, the deploy controller with its maintenance silence, `destroy.sh` and the device lifecycle and migration CLIs. The decisions below were previously recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Decisions that other pages already state stay there: [the CI real-deploy runbook](../how-to/ci-real-deploy.md), [the deploy runbook](../how-to/deploy.md), [the protocol liveness reference](../reference/protocol-liveness.md), [the client notes](../reference/client-notes.md), [the RIPDPI bundle reference](../reference/ripdpi-bundle.md), [the device lifecycle runbook](../how-to/device-lifecycle.md), [Tailnet management](../how-to/tailnet-management.md), [the scripts design notes](../../scripts/DESIGN-NOTES.md) and decision record 0017, the operator scripts and Make surface decisions.

## Decision

### Template render check

#### Per-site log directives are stripped before `nginx -t`

The syntax check replaces every per-site `access_log` and `error_log` directive before it runs `nginx -t`. It keeps `log_format`, so that directive is still syntax-checked. The per-site directives name paths under `/var/log/nginx/` that the unprivileged test runner cannot open, so `nginx -t` would fail for an environmental reason.

Applies to: `scripts/check-templates-render.py`

#### Privileged listen ports are lifted by 18000

The syntax check rewrites every `listen` port below 1024 to the port plus 18000 before `nginx -t`. On Debian and Ubuntu, `nginx -t` opens the listen sockets to probe `SO_REUSEPORT`, and the unprivileged CI runner gets `Permission denied` on a privileged port. The real bind happens at deploy time as root.

Applies to: `scripts/check-templates-render.py`

#### IPv6 listeners are dropped only when the host has no IPv6

The syntax check strips IPv6 `listen` directives only when the local host cannot create an `AF_INET6` socket. `nginx -t` opens every listen socket, and some containers have no IPv6. CI and Molecule hosts that have IPv6 still validate those listeners.

Applies to: `scripts/check-templates-render.py`

#### Xray templates render with deterministic synthetic credentials

The render check replaces the placeholder Xray values of the committed secrets example with deterministic synthetic values: a REALITY private key from the bytes 0 to 31, a client UUID from the client index plus one, an eight-digit hexadecimal short ID from the same number, and an `example.com` target and server name. The committed example contains placeholders that `xray run -test` rejects on purpose. The synthetic values let Xray test the template semantics without reusable credentials and without operator secrets.

Applies to: `scripts/check-templates-render.py`

#### The `observability_kuma` site binds to loopback for the syntax run

The render check sets `observability_kuma.bind_address` to `127.0.0.1` for the `observability_kuma` templates. The fixture's Tailnet bind address does not exist on the runner, so `nginx -t` could not bind it.

Applies to: `scripts/check-templates-render.py`

### Transport activation

#### The TCP reserve must be on a different node from Hysteria2

The `tcp-reserve` capability needs at least one REALITY or XHTTP host that differs from at least one Hysteria2 host. A reserve that shares the node of the only Hysteria2 member does not count. An address-wide block removes every endpoint of one node, so a TCP reserve on the same node as the UDP member gives no failover.

Applies to: `scripts/check-transport-activation.py`

### CI secrets

#### CI secrets are generated per run against reviewed release pins

Every CI run generates its deploy secrets again and never commits them as a SOPS document. The Xray and Hysteria release-asset digests are not generated: the script reads them from the reviewed pin files `ansible/roles/liveness-sentinel/files/runtime-pins.json` (Xray) and `scripts/security-runtime-artifacts.json` (Hysteria), checks that the pins name the `xray.version` and `hysteria.version` of `secrets/prod.secrets.example.yaml`, and refuses any downloaded asset whose digest differs. The REALITY keypair comes from the `xray` binary on `PATH` only after its reported version equals the pinned `xray.version`. Fresh material per run keeps credentials out of the repository. Key generation must use the pinned runtime, not an arbitrary binary: the script checks only the version, so the CI step that installs `xray` on `PATH` must keep verifying its checksum. The script also generates AmneziaWG fields although CI disables that role, because the secrets schema requires them. Its only caller is `scripts/ci-real-deploy.py`.

Applies to: `scripts/ci-bootstrap-secrets.sh`

### CI liveness sentinel

#### Preparation refuses an existing SSH configuration

`prepare` refuses when `~/.ssh/config` exists or when the sentinel root directory is not empty. The helper owns only a disposable runner and must never change an operator SSH configuration.

Applies to: `scripts/ci-liveness-sentinel.py`

#### The owner manifest exists before the sshd unit starts

`prepare` writes `owner.json`, with the exact unit name and the SSH configuration digest, before it writes the SSH configuration and starts the transient sshd unit. Cleanup can then identify and stop exactly the owned unit and configuration, even when the start fails part way. `stop` does nothing when `owner.json` is absent, because preparation then never took ownership of a daemon or an SSH configuration.

Applies to: `scripts/ci-liveness-sentinel.py`

#### `stop` acts only on the per-run random unit

`stop` acts only on the validated `vpn-ci-liveness-<32 hex>` unit from the manifest and never on the generic sshd service. The random unit name is a private per-run capability. Stopping the generic sshd service could cut management access.

Applies to: `scripts/ci-liveness-sentinel.py`

### CI real-deploy executor

#### The recovery recipient is checked with `age` before any mutation

The executor encrypts a test message to the recovery age recipient before any external mutation. The configuration regex checks only the shape. `age` also verifies the Bech32 checksum, so a typing error cannot leave recovery artifacts that nobody can decrypt after resources exist.

Applies to: `scripts/ci-real-deploy.py`

#### Tailscale daemon credentials are not in the recovery archive

The recovery archive excludes `private/tailscale.state` and `private/tailscale.sock`. These root-owned transient daemon credentials are not necessary for provider recovery, and the CI user cannot read them.

Applies to: `scripts/ci-real-deploy.py`

#### Only a `pgrep` no-match proves that no OpenTofu process runs

Before the resume step removes a stale destroy override, it accepts only the categorical command failure of `pgrep -x tofu` (no match) as proof that no OpenTofu process runs. Every other error is raised again. Any other `pgrep` failure leaves open whether OpenTofu still runs beside the override.

Applies to: `scripts/ci-real-deploy.py`

#### A resumed run continues the command log numbering

The resumed runtime starts its command counter at the number of existing `command-*.log` files. Command logs are created exclusively, so a counter that starts at zero would collide with the logs of the stopped run.

Applies to: `scripts/ci-real-deploy.py`

#### Resume-cleanup writes no artifacts

`--resume-cleanup` prints only its JSON verdict to standard output. The stopped run owns the artifact directory, and a write there would overwrite its result.

Applies to: `scripts/ci-real-deploy.py`

#### The fallback result never replaces the executor result

When the run fails, `main` writes a categorical fallback `result.json` with exclusive creation and skips it without an error when the file exists. A result that the executor already wrote is more complete.

Applies to: `scripts/ci-real-deploy.py`

#### The local backend settings keep the `s3.tfbackend` file name

The executor writes its `workspace_dir` setting into `upcloud.s3.tfbackend` in its private backend directory and adds `ci_backend_override.tf`, which declares a `local` backend. `terraform-env.sh` always reads `<provider>.s3.tfbackend` from `TF_BACKEND_ROOT`, so the file keeps that name although the override turns it into local backend settings for the disposable run.

Applies to: `scripts/ci-real-deploy.py`, `scripts/terraform-env.sh`

### Client payload

#### Recipient outputs refuse XHTTP modes that importers cannot carry

Outputs other than native Xray and `--xhttp-only` refuse an `xhttp_mode` other than `auto` or `stream-up`. No unsupported field may disappear silently in a recipient importer.

Applies to: `scripts/client_payload.py`

#### INCY port hopping trusts the producer validation

The INCY conversion unpacks exactly one `server_ports` range and converts the `s`, `m` or `h` hop interval to seconds without a second validation. INCY output always materializes the RIPDPI format, whose Hysteria outbound producer passes the hop settings through `transport_semantics.hysteria_port_hopping`. That function already admits only one `low:high` range and an interval with one of these units.

Applies to: `scripts/client_payload.py`

### Client delivery identity and drift

#### Endpoint health is not part of the delivery digest

The delivery HMAC digest omits the `endpoints` health section of the `ripdpi` extension. Health observations expire and change independently of the delivery configuration, so a digest that included them would report drift for an unchanged delivery.

Applies to: `scripts/client_delivery_identity.py`

#### The drift check uses the current registry selection and expiry

Before it computes the current digest, the drift check replaces the stored delivery options' expiry, hosts, cohorts and AmneziaWG delivery host with the registry's current `token_expires`, `hosts`, `cohorts` and `awg_delivery_host`. These mutable registry fields belong to the delivery contract that the device currently consumes, and stale stored values would hide drift.

Applies to: `scripts/client-drift.py`

### Cloud-init schema container

#### The bounded stdin writer tolerates an early child close

`BrokenPipeError` while the writer writes or closes the child's standard input ends input delivery without an error. This matches `subprocess.communicate`: the child can close its input early, and its exit status must still be kept after cleanup.

Applies to: `scripts/cloud-init-schema-container.py`

#### A failed container removal is never confirmed by absence

When `docker rm --force` fails or times out, cleanup reports failure even when a bounded `docker container inspect` then finds no container. An absent container cannot exclude a creation request that the Docker daemon already accepted and still processes.

Applies to: `scripts/cloud-init-schema-container.py`

### Console bootstrap guest

#### Revocation works from the armed receipt alone

Revocation reads only `armed.json` and finds the owned rules by their nonce marker. After a lost reply, the armed receipt is sufficient to remove exactly the rules of that request.

Applies to: `scripts/console_bootstrap_guest.py`

### Secrets decryption

#### The decrypted secrets file lives in volatile per-user storage

`decrypt-secrets.sh` writes the plaintext with mode `0600` under `XDG_RUNTIME_DIR`, or else under a `TMPDIR` path, never under `~/.cache`. Desktop backup agents exclude runtime and temporary locations, and a reboot clears them; backup tools often include `~/.cache`. The `TMPDIR` fallback directory is `vpn-provision-<uid>`, because one shared predictable directory would belong to the first local account that created it and lock out every other account. The script creates a missing parent directory, stages the temporary file in the destination directory so that the rename stays atomic, and never changes the mode of an existing directory: an operator directory can be shared, so the script refuses an unsafe one instead. The caller removes the file with the Makefile `clean` target.

Applies to: `scripts/decrypt-secrets.sh`

### Deploy controller

#### The secrets input limit is 4 MiB

The controller accepts a decrypted secrets document of up to 4,194,304 bytes. The device lifecycle journal lives in the secrets document and grows with each device operation, so a small limit would eventually refuse valid deploy inputs.

Applies to: `scripts/deploy-controller.py`

#### The inventory snapshot pass reads only group membership

The inventory snapshot pass resolves only canonical group membership and keeps the original lines. The existing strict selector validates the whole snapshot exactly once. A second full validation in this pass would be a second parser that could diverge from the first.

Applies to: `scripts/deploy-controller.py`

#### Short SSH flags become `-o` options for `scp` and `sftp`

When the controller builds arguments that `ssh`, `scp` and `sftp` share, it rewrites `-i`, `-l` and `-p` to the `IdentityFile=`, `User=` and `Port=` `-o` options. The three tools accept the same `-o` forms but give `-p`, `-l` and `-i` different meanings; for example, `scp` uses `-P` for the port and `-p` to preserve file times.

Applies to: `scripts/deploy-controller.py`

#### `tailscale ping` durations are parsed as Go durations

The pong parser accepts a number with an optional fraction followed by `ms` or `s`. The `tailscale` CLI prints a Go duration rounded to milliseconds, such as `180ms`, `1.234s` or `0s`, so the parser must accept both units.

Applies to: `scripts/deploy-controller.py`

#### Liveness runtime pins are checked before any site write

For onboarding intents, the controller checks the liveness runtime pins during preparation, before any site write. The probe that the controller installs after convergence needs these engines. A missing engine found after convergence would leave a changed node without its probe.

Applies to: `scripts/deploy-controller.py`

#### Every selected host must belong to `DEPLOY_ENV`

The controller refuses a selection unless the `env` of every selected host equals `DEPLOY_ENV`. One decrypted secrets file belongs to one environment, and a mixed inventory must never deliver it to a host of another environment.

Applies to: `scripts/deploy-controller.py`

#### Ansible's temporary root keeps its default

The secrets precheck runs with `TMPDIR` set to the run's private directory, for the reason in [the scripts folder notes](../../scripts/CLAUDE.md). Ansible's own temporary root is not moved into that directory, because the nested paths would exceed the socket path limit of macOS.

Applies to: `scripts/deploy-controller.py`

#### All output sinks are checked again before the host loop

In deploy mode, the controller checks the private failure-receipt sink of every selected host again before it changes the first host. A check inside the host loop could find an unsafe sink of a later host only after earlier hosts had already converged.

Applies to: `scripts/deploy-controller.py`

#### The management route check precedes the source identity recheck

In dry-run and deploy mode, the controller checks each node's management route before that node's bootstrap readiness wait and before it compares the source identity again. [The deploy runbook](../how-to/deploy.md#management-route-check-and-slow-channels) gives the reason for the order before readiness. The order before the recheck means that a source change during the route probes is still caught before the site run.

Applies to: `scripts/deploy-controller.py`

#### Dry-run and deploy use the same tags

The controller applies `DEPLOY_TAGS` in both dry-run and deploy mode, and the Makefile exports it for both goals. The reviewed dry-run diff must match what the deploy changes.

Applies to: `scripts/deploy-controller.py`, `Makefile`

#### The site run timeout and the maintenance silences

Each per-host `site.yml` run has a 7200-second timeout, because the complete first-convergence graph can take more than one hour on small nodes. The main coverage silence lasts 7500 seconds, the site timeout plus the round trip that creates the silence. After a successful deploy, the controller creates a 300-second tail silence before it deletes the main silence. The tail spans the next heartbeat, the alert's `for` duration and its `keep_firing_for`, so an alert raised during the deploy clears without firing. Deleting the main silence first would release the suppressed firing alert.

Applies to: `scripts/deploy-controller.py`, `scripts/deployment_silence.py`

### Destroy

#### The inventory check matches provider and environment literally

`destroy.sh` counts the other inventory hosts with `awk` `index()` literal matching, under `set -e`. A literal comparison does not interpret provider or environment values as a regex. An `awk` failure stops the script, so an inventory that cannot be read is kept, not removed.

Applies to: `scripts/destroy.sh`

### Device lifecycle and migration

#### The device CLIs print no exception detail

Any unexpected exception or interrupt is reported with a fixed message and exit code 2, never with the exception text. Private subprocess errors and exceptions can contain credentials, full client profiles, private JSON, endpoints, file names or command data. `device-migration.py` prints only its categorical `MigrationRefused` reason.

Applies to: `scripts/device-lifecycle.py`, `scripts/device-migration.py`

#### Definition of a private delivery

A manifest with a `delivery` section is private when the delivery format is `native` or when the manifest declares no publishers. A private delivery produces one recipient artifact and no subscription grant, so it never publishes the profile.

Applies to: `scripts/device_lifecycle.py`

## Consequences

- The template render check validates syntax and semantics only. A change to it must keep every environmental rewrite (log directives, port lift, IPv6 drop, Kuma loopback bind) limited to the syntax run, and must keep the synthetic Xray values deterministic and non-reusable. Real binds and real credentials stay with Molecule and deployment.
- The disposable CI tooling must only touch resources that it created in the same run: its own SSH configuration, its own random sshd unit, its own artifact directory and its own command logs. A change that widens any of these scopes can damage an operator runner or overwrite evidence from a stopped run.
- CI secrets must stay generated per run, with release digests from the reviewed pin files. Committing a CI secrets document or generating keys with an unpinned binary breaks the credential boundary.
- Recovery evidence must stay decryptable and free of daemon credentials: the recipient is checked before mutation, and transient Tailscale daemon credentials stay out of the archive.
- Recipient outputs must refuse every field that their importer cannot carry, so a profile never loses a setting silently.
- The delivery digest covers only delivery configuration, and the drift check compares it with the registry's current selection and expiry. Adding expiring health data to the digest, or comparing stale stored options, makes drift reports wrong.
- Container cleanup reports success only after a successful removal; an inspection that finds nothing is not proof.
- The deploy controller must refuse before the first host changes: environment membership, output sinks and liveness runtime pins are checked for the whole selection first. Moving any of these checks into the host loop can leave a partly converged fleet. Inside the loop, the management route check stays before the source identity recheck.
- The site timeout, the main silence and the tail silence are coupled. A change to the site timeout must change `MAIN_SECONDS`, and a change to the alert's `for` or `keep_firing_for` must be checked against `TAIL_SECONDS`.
- `decrypt-secrets.sh` must keep the plaintext in volatile per-user storage and must not change the mode of an existing directory.
- The device CLIs must keep their fixed messages. Printing exception text can put credentials or client profiles in logs.

## Alternatives considered

- Validating the whole inventory in the snapshot pass was rejected because it would create a second, divergent parser.
- Moving Ansible's temporary root into the run directory was rejected because the nested paths exceed the macOS socket path limit.
- Deleting the main silence before the tail silence exists was rejected because it releases the suppressed firing alert.
- Keeping the decrypted secrets under `~/.cache` was rejected because backup tools routinely include that directory.
- A shared fallback directory under `TMPDIR` was rejected because the first account to create it would own it.
- Checking the recovery recipient with the regex alone was rejected because it does not verify the Bech32 checksum.
- Stopping the generic sshd service in sentinel cleanup was rejected because it can cut management access.
