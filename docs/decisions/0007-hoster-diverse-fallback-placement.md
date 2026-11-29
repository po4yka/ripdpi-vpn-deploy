# ADR — hoster-diverse fallback placement and the disputed UDP assumption

> **Status:** Current · **Type:** decision · **Tier:** — · **Reviewed:** 2026-11-29

**Date:** 2026-11-29 **Status:** Accepted. **Scope:** where each cohort's TCP and UDP entries sit by hoster family, and whether placement may rely on UDP being unaffected. It reopens [the cascade decision](0004-geoip-split-cascade.md) only on the question of whether hoster placement alone is enough.

## Context

Late-November 2026 public measurements on one filtered mobile segment showed the TCP and TLS handshake to several hosters succeeding and the flow then going silent, with no RST or FIN, after the client received about one full TLS record (~16 KiB). The cut also acted client to server: a large ClientHello got no reply. Many short connections passed while one long connection froze. Other segments and data-centre vantages were unaffected.

Current placement does not survive a cut across a hoster family. The UDP tier (Hysteria2 and AmneziaWG) sits on a family inside the affected set, the TCP tiers sit on other families, and recreating a node inside one provider stays in the same AS. [Decision 0004](0004-geoip-split-cascade.md) closed the domestic-entry alternative as no-go on 2026-07-11 for lack of a measured reachability advantage. The report is a new datapoint for that question; it is not a measured advantage for any candidate ASN, so the no-go on provisioning stands.

## Decision

1. Each cohort keeps at least one TCP-capable entry on a hoster family different from its UDP entry. The rule and its check status are in [multi-cohort](../how-to/multi-cohort.md#fleet-placement-across-hoster-families).
2. "UDP is unaffected" is disputed. The report covers TCP flows only; it does not show that UDP passes on that segment. No placement may rely on UDP being unaffected until a UDP test on the filtered segment, from the hoster families in use, shows it. Record the result as an attestation under `attestations/` or a measurement report under `docs/measurements/`.
3. Decision 0004 stays in force for live provisioning: no domestic hosting is authorized by this record. Reopening it needs a candidate-ASN measurement that shows a reachability advantage over the hoster-diverse placement in rule 1.
4. Mux and unlimited connection reuse are not mitigations for this cut until measured; see [multi-cohort](../how-to/multi-cohort.md) and [XHTTP delivery profiles](../reference/xhttp-delivery-profiles.md).

## Consequences

- A fleet with every entry on one family, or with the UDP entry as its only non-TCP-family entry, breaks rule 1.
- `make hoster-placement-check` checks the rule over `HOSTS`, `COHORTS` and the profile toggles, without state or secrets; see [multi-cohort](../how-to/multi-cohort.md#fleet-placement-across-hoster-families).
- Provider choice for a new node follows the ASN tiers in [provider notes](../reference/provider-notes.md); this record adds only the diversity constraint.
