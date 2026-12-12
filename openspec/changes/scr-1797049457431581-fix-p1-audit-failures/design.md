## Decisions

Keep device authority in encrypted documents. Check grant identity and expiry at delivery, serialize bounded writes and use the existing operation journal for recovery. Keep role and provider ownership separate. Compare the firewall and sockets with the same listener contract and use authenticated client probes. Preserve logical target identity only from the trusted collector. Compare repository identities before any sync.

## Risks and rollback

Fail closed on missing identity or evidence. Rebuild recipient artifacts with verified bindings when needed. Do not roll back revocation or discard interrupted journals. Run the offline tests and local gate before review. Verify actual node reachability and storage separately under deployment authorization.
