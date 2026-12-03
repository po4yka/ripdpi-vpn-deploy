# ANS-1796295992948470: Offer X25519MLKEM768 first in the nginx TLS profiles on OpenSSL 3.5

## Objective

On OpenSSL 3.5 and later, P1 XHTTP, the REALITY self-steal site and the subscription host select X25519MLKEM768 for a hybrid client and X25519 for a classical client. Older OpenSSL keeps the classical list and passes `nginx -t`.

## Ownership

`ansible/roles/nginx-xhttp/`, `ansible/roles/reality-self-steal/`, `ansible/roles/subscription-host/`, their snapshot goldens and unit tests. One writer.

## Execution

- [ ] ANS-1796296055359486 Set one group-list fact from the node OpenSSL version and render it in the three nginx profiles, with snapshot goldens for both lists #feature !high @item:ANS-1796295992948470
- [ ] ANS-1796296082307441 Qualify Debian 13 for managed public TLS with an exact Certbot pin and an explicit ECDSA P-256 key type #feature !high @item:ANS-1796295992948470
- [ ] ANS-1796296107268291 Run Molecule for the three roles on Debian 13 and Ubuntu 24.04 and check the selected group for hybrid and classical clients #feature !high @item:ANS-1796295992948470
- [ ] ANS-1796296137294373 Update the nginx-xhttp folder note and observe the selected group on a Debian 13 staging node #feature !high @item:ANS-1796295992948470

## Verification

Planning: `./taskctl validate`, strict OpenSpec validation and `make docs-check`. Implementation: `make snapshot-check`, the matching unit tests, `make molecule-test ROLE=<role>` for the three roles, then `make check`. Staging: the selected group for a hybrid and a classical client on a Debian 13 node.
