# terraform/providers/hetzner — secondary provider

## Design decisions

The legacy listener set opens no AmneziaWG port: each instance has a generated
port that only an explicit `public_listeners` entry opens.

REALITY alternate listeners are opt-in: examples and the legacy listener set
only declare the primary port. An enabled `xray_fallback_port` also requires an
explicit matching `public_listeners` entry; runtime/provider parity stays strict.

The shared `nat_source_port_range` output is empty here: this root does not
require forwarded TCP/UDP source-port remapping for stateless return filtering.
Keep the same output names as every provider root and the inert exception root.

**Floating IP assignment and guest configuration are separate** — Terraform allocates and routes optional honeypot IPv4; the honeypot role installs its persistent guest `/32` and validates it before binding. No service should treat the provider's assigned address as proof that it exists on a guest interface.

**Mirrors UpCloud's output schema** — `server_ipv4`, `server_ipv6`,
`admin_user`, `ssh_port`, `server_hostname`. So `render-inventory.sh` stays
provider-neutral.

**Cloud-init via `user_data`** — Hetzner accepts cloud-init natively. Same
shared template as UpCloud (`terraform/shared/cloud-init.yaml.tftpl`).

## What's done well

- **Server type validation** — only the curated set (`cx23`, `cx33`, `cpx22`,
  `cpx32`) is accepted. The unrestricted list is a footgun.
- **Region restriction** — datacenter is constrained to fsn1/nbg1/hel1.
  Hetzner US regions are off-limits for our threat model.

**Firewall membership belongs to the server** — `firewall_ids` protects first
boot. The removed standalone attachment uses `destroy = false`; forgetting its
state must not invoke provider detach.

## Pitfalls

- **Port inputs are integers** — singleton and legacy XHTTP ports reject
  fractions before provider calls. Legacy collision tests clear explicit listeners
  so they exercise the effective legacy contract.

- **Bootstrap names are immutable** — changes to the combined SSH-key name,
  including administrator or server-name edits, trigger protected replacement.
  The provider stores only a user-data hash, so retained key naming protects
  first adoption. Review private inputs before adopting the guards.
- **The first key's text is exact identity** — the pinned provider marks
  `hcloud_ssh_key.public_key` RequiresReplace and the server triggers on it,
  so a comment or trailing-newline edit plans a refused replacement
  (`test_public_key_newline_respects_provider_identity_contract`). Normalizing
  the value would replace every node whose stored key has a comment. A no-op
  migration to comment-insensitive identity needs `ignore_changes` on the key
  plus a plan postcondition on its type and body, instead of a new trigger
  resource, whose creation itself triggers the replacement.
- **Retired type inputs now fail** — update private inputs through the reviewed
  disposable-node workflow. A type change can perform a disruptive in-place
  resize; `prevent_destroy` does not protect an ordinary resize operation.

- **Example listener completeness** — the explicit staging/prod contracts include
  HTTP/80 for the nginx public-site redirect; deploy fails closed without it.
- **SSH key handling differs from UpCloud** — Hetzner creates a named
  `hcloud_ssh_key` resource referenced by ID; UpCloud has no key resource and
  inlines the public key through `login.keys`.
- **One operator key per environment** — a project keeps one SSH key per
  fingerprint, so a second environment with the same first `admin_ssh_public_keys` entry
  fails at apply. Give each environment its own key pair; blue-green refuses a
  green tfvars that repeats the blue key before the green plan. Reusing a named
  key is not possible here: the server's replace triggers need this root's key
  resource in every plan to keep the first-adoption identity guard.
- **Volume attachment is async** — adding a separate volume needs a
  `depends_on` against the server resource; otherwise `cloud-init` boots
  without the volume mounted.
- **Floating IP is region-scoped** — moving a host across regions invalidates
  any attached FIP; plan blue-green carefully.
- **AS24940 is in the Avoid tier** — `docs/reference/provider-notes.md` records the
  datacenter-ASN TCP freeze (~14-25 KB) on some filtered paths. Use this
  root for development and unaffected cohorts, and rotate IPs more often than
  on UpCloud.
- **UDP/443 edge rule ≠ UDP delivery** — UDP/443 is opened by the typed
  `public_listeners` contract (`enable_hysteria` only feeds the legacy
  fallback), but a present rule does not
  guarantee the provider network delivers inbound UDP. After deploy, verify
  externally with `make burn-check` (QUIC probe); on-host `nft`/`ss` ACCEPT is
  not evidence. See `docs/reference/provider-notes.md` → "UDP/443 edge reachability".
