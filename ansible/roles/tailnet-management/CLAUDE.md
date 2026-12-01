# role: tailnet-management — restricted ordinary OpenSSH overlay

## Design decisions

**Ordinary OpenSSH only** — Tailscale SSH stays disabled. Existing host keys,
authentication and the single effective sshd port remain authoritative.

**No DNS, route or firewall ownership** — enrollment sets accept-dns/routes,
advertised routes, exit-node use and Tailscale netfilter management off. The
firewall role owns exact `tailscale0` SSH source rules.

**The egress node advertises only its SSH relay routes** — `tasks/main.yml` sends `advertised_routes` to the check only for a host in group `egress` with a nonempty `tailnet_management_advertised_routes` (the egress playbook sets it from `egress_ssh_relay_destinations` and runs `tailscale set --advertise-routes=` first). The check then admits 1-16 canonical public IPv4 `/32`s (`ROUTE_DENY_V4` equals the recipient deny list), requires exactly `tag:egress`, and compares the advertised set order-insensitively; every other preference, including `netfilter-mode=off`, is unchanged. Without the key every node still needs the empty string. Enrollment and the bootstrap existing-node guard stay route-free: clear the routes before re-bootstrapping an egress node.

**Guest scripts follow the source** — bootstrap and ordinary `tasks/main.yml` both import `tasks/guest-scripts.yml`, so a converge refreshes `/usr/local/lib/vpn-tailnet/` before its check. A bootstrap-only install left the egress node checking advertised routes with a library older than the controller's.

**Bootstrap owns first enrollment** — ordinary `tasks/main.yml` requires a
confirmed receipt bound to the exact inventory target and current Tailnet
identity, then rejects enrollment keys. An existing node without that receipt
requires a separately approved bootstrap. The dedicated bootstrap playbook
uses `tasks/bootstrap.yml` to install inert components. The controller sends
its key only in the guest transaction RPC on strict SSH stdin; Ansible never
receives it. The guest keeps the temporary auth file private and removes it.

**One transaction, two recovery phases** — the early worker restores firewall
without tailscaled or service activation; the late worker completes owned
identity logout and service reconciliation. Both use the same private lock and
journal. `rolling_back` and `firewall_restored` forbid later confirmation.
Early recovery gates `ssh.socket`; late recovery gates only `ssh.service`,
so socket activation cannot cycle through `basic.target` and tailscaled.
Confirmed recovery never logs out a committed node. Installation and runtime
acceptance for this bootstrap change remain in progress; see
`SEC-1788894219568782` before deployment.

**Both recovery workers are prerequisites** — before arming, verify the early
boot firewall unit is enabled and succeeds, as well as the late worker and
persistent timer. Revalidate their results under the transaction lock.

**Bootstrap probes are predictive inputs** — source admission, status, preferences, package ownership/version and daemon state execute read-only in check mode. Installation, enrollment and service mutation keep their normal predictive behavior.

**tailscaled keeps its logs on the node** — a systemd drop-in sets `TS_NO_LOGS_NO_SUPPORT=true`, so nodes do not upload client logs under one tailnet identity. Bootstrap writes it before the first daemon start. Ordinary convergence writes it without restarting tailscaled, because the deploy can be connected through that daemon; it applies at the next start.

## What's done well

- Exact stable package and repository key pins fail closed.
  The version pin covers the first install only. Enrolled nodes update
  Tailscale themselves, so the ordinary tasks remove the apt version pin and
  a running node can be newer than the default.
- Existing running nodes without a matching confirmed identity are refused
  without writes, including when their preferences look correct.
- Resolver bytes, default route and full `sshd -G` policy are compared across
  fresh enrollment; a failed postcondition logs the new node out.
- Armed and confirmed transaction phases make process death unambiguous: only
  an armed receipt authorizes logout, while confirmed recovery is cleanup-only.

## Pitfalls

- Boot recovery precedes `ssh.service`, which owns `/run/sshd`. Use `sshd -G`
  for syntax validation and the complete effective policy; `-T` additionally
  checks daemon runtime and fails before that directory exists. Molecule
  verifies cold policy and warm `-T` parity in a private mount namespace.
- `tailscale get --json all` represents no advertised routes as the empty
  string, not an array. Both the existing-node guard and enrollment verifier
  must reject arrays, null and nonempty route strings.
- This role does not edit Tailnet ACLs. ACL review and application are a
  separate controller-side action requiring a fresh approved policy diff.
- `netfilter-mode=off` requires the bootstrap firewall foundation before login
  and exact approved source addresses during ordinary firewall convergence.
- Validate the complete boot graph, including `basic.target` and `ssh.socket`.
  A late service before the socket can cycle through `sockets.target`;
  systemd-analyze may remove a job and return 0, so inspect diagnostics too.
  Molecule supplies an inert daemon unit only to exercise that graph under a
  real systemd PID 1; it is not evidence for the pinned vendor Tailscale unit.
- Real tailscaled startup creates empty ip/ip6 filter/nat tables before
  login. Only that exact object-free quartet qualifies as inert; preserve it
  in snapshots and replay without accepting foreign chains, sets or rules.
- An interrupted package install can leave the pinned `/usr/bin/tailscale`
  present while `tailscaled.service` is inactive. Resume only when dpkg owns
  that exact binary and version, no identity state exists, and the daemon is
  inactive; any existing identity or unowned CLI still refuses before writes.
  A `NeedsLogin` CLI answers status, but package installation would still
  overwrite it, so it needs the same dpkg ownership and exact version.
  With no CLI at all, a surviving `tailscaled.state` still refuses: the package
  install would start the daemon on that unconfirmed identity.
- The `site.yml` guard sends `ansible_host` as `transport_address`; the check
  refuses unless it is the confirmed node's Tailnet IPv4 or IPv6 address. The
  role's own check omits it: Molecule connects through Docker, where
  `ansible_host` is a container name, and the site guard already runs first.
- Recovery's address-family sandbox can reorder sshd's IPv4/IPv6 listener
  output. Normalize only listenaddress enumeration, preserving values and
  multiplicity; never sort the whole policy or weaken its validation.
- Recovery state is root-owned mode `0700`/`0600`; an unsafe lock, receipt,
  snapshot or generation refuses without guessing or deleting evidence.
- Local or Molecule success does not prove the Tailnet path, host identity or
  public emergency path on staging or production.

- Recovery generation v4 accepts firewall snapshot schema 2. Legacy conversion
  is source-bound and explicitly approved; rollback always retires RAM console
  ingress. Only absent or exact current-source bundles qualify. Older, unknown
  and partial bundles, including idle ones, remain untouched and refuse.
