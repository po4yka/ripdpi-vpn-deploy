## Context

`_singbox_payload` builds one tun inbound, the proxy outbounds, a `select` selector with `auto`, `direct` and `block`, per-app rules, a sniff rule and a DNS hijack rule, with `final: select`. DNS uses one DoH server detoured through `select`. The RIPDPI bundle carries this payload to the client.

## Goals / Non-Goals

- Goal: domestic destinations leave the device directly by default, so the node egress address does not source ordinary domestic requests.
- Non-goal: hiding the VPN from applications. An application that inspects interfaces, reads routes or binds a socket to the tunnel still sees it; the client repository owns those leaks.
- Non-goal: any country, carrier or network name in the repository. The dataset reference is operator input.

## Decisions

- The rule uses a sing-box rule set that the operator pins by version and digest, delivered as a local or inline set in the payload. Rejected: a remote rule set without a digest, because the client would fetch an unpinned file at run time.
- A direct DNS server resolves names that match the domestic domain rules. Rejected: resolving them through the tunnel, because geo-aware answers would then point at the wrong region and the query would still leave from the node.
- Rule order: per-app rules first, then sniff, DNS hijack, the domestic rule, then `final: select`. The per-app flags keep precedence because the user set them for one device.
- Default on with a per-device opt-out. Rejected: default off, because the exposure comes from the users who do not configure split tunneling.

## Contracts and ownership

- `scripts/client_payload.py` and its tests, the bundle reference page: one writer.
- The RIPDPI consumer change: the client repository, linked by qualified ID.

## Risks / Trade-offs

- A stale dataset sends new domestic ranges through the tunnel -> the operator refreshes the pinned version; the reference page names the refresh step.
- A direct domestic connection can fail on a filtered network -> the user can opt out per device.
- The payload grows with an inline set -> prefer a compact rule set format and measure the bundle size in the tests.

## Migration Plan

New profiles get the rule. Existing devices get it on their next refresh through the subscription. Rollback re-emits profiles with the option off.
