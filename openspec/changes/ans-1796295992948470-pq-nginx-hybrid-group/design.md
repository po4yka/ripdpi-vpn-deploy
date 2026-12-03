## Context

See `proposal.md`. Lab evidence is in the "Negotiated groups, local loopback lab" section of `docs/tasks/work/SEC-1796287450681858.md`: nginx 1.26.3 with OpenSSL 3.5.9 on Debian 13 accepts the hybrid-first list, selects X25519MLKEM768 for a hybrid client and X25519 for a classical client. A client that offers only the hybrid group fails against the current list. `ansible/roles/nginx-xhttp/tasks/tls-prepare.yml` admits managed public TLS on Ubuntu 24.04 only, where OpenSSL 3.0 refuses a hybrid group name.

## Goals / Non-Goals

- Goal: hybrid key agreement on every node that can offer it, with no failed handshake for classical clients.
- Goal: keep the profiles shaped like an ordinary site: the same four groups that large sites offer, in the same order.
- Non-goal: post-quantum certificates. Certificates stay ECDSA P-256; public CAs issue no ML-DSA certificates.
- Non-goal: moving existing Ubuntu 24.04 nodes. New and recreated nodes take Debian 13 through the existing image choice.

## Decisions

- Select the list from the OpenSSL version that the node reports at run time, not from the distribution name. A backported OpenSSL then works without a rule change. Rejected: a per-profile operator toggle, which adds a variable that can drift.
- One shared group-list fact for the three roles, set by the task that already inspects TLS prerequisites. Rejected: three copies of the version test.
- Qualify Debian 13 for managed public TLS with an exact Certbot package pin. Pass the ECDSA P-256 key type explicitly in `ansible/roles/nginx-xhttp/files/activate_public_tls.py`, which today relies on the Certbot default, so that a newer Certbot cannot change it. Rejected: a Certbot snap or pip install, which breaks the "distribution package, exact pin" rule.
- Keep `X25519` second, so that a classical client gets the same choice as today.

## Contracts and ownership

- Ansible: the three role templates, `ansible/roles/nginx-xhttp/tasks/tls-prepare.yml`, and `ansible/roles/nginx-xhttp/CLAUDE.md`.
- Tests: snapshot goldens for both lists, the unit tests that read the directive, and Molecule converge on Debian 13 and Ubuntu 24.04.
- No secrets, schema or client contract change.

## Risks / Trade-offs

- A larger ClientHello reply on the hybrid path (about 1.1 KB of key share) → matches what large sites send; no MTU-sensitive path is affected because the reply is TCP.
- A middlebox that drops large server hellos → classical clients are unaffected; hybrid clients retry per their own policy. Staging checks both client kinds.
- A fleet with two OS families shows two server shapes → both are ordinary shapes; record the split in the inventory.

## Migration Plan

1. Land the template change, the Debian 13 gate and the tests.
2. Deploy to a staging node on Debian 13 and observe the selected group for a hybrid and a classical client.
3. Roll out through the normal deploy transaction. Ubuntu 24.04 nodes render the classical list and do not change.

Rollback: revert the template change and redeploy; the classical list returns on every node.
