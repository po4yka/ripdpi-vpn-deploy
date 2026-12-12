# Manage Porkbun DNS records

> **Status:** Current · **Type:** how-to · **Tier:** TACTICAL · **Reviewed:** 2026-11-28

## Purpose and scope

The OpenTofu root `terraform/ops/porkbun` owns the DNS records of the managed Porkbun domains. Changes go through a reviewed plan, not the Porkbun web console. The root touches only records: registration, transfers, nameservers and DNSSEC stay in the console. The provider is `marcfrederick/porkbun`, pinned and vetted in [the vetting record](../research/porkbun-provider-vetting-2026-11.md).

## Inputs

- The ops repository holds `config/tfvars/porkbun/prod.tfvars` and `config/backend/porkbun.s3.tfbackend` (key `state/porkbun/terraform.tfstate`). State uses the same encrypted, locked backend as the other roots.
- `managed_domains` lists the domains the root owns, each a two-label name such as `example.com`. `records` maps a stable record ID to `domain`, `subdomain` (empty for the domain itself, `*` for a wildcard), `type`, `content`, and optional `ttl` (default and minimum 600) and `prio` (default 0). Record content, including node addresses, lives only in the ops tfvars.
- `PORKBUN_API_KEY` and `PORKBUN_SECRET_API_KEY` come from the environment only. Use the read key for plans and the DNS key for applies, each limited to the managed domains and to the egress proxy address.
- Every call leaves through the egress proxy: set `HTTPS_PROXY=http://<egress Tailnet IPv4>:3128` ([egress proxy](egress-proxy.md#call-provider-apis-through-the-proxy)).

The root's variable validation and the `porkbun_scope` plan policy both refuse a record outside `managed_domains` and a TTL below 600, so `make PROVIDER=porkbun ENV=prod plan` stops before apply.

## Change a record

Edit `records` in the ops tfvars, then run `make PROVIDER=porkbun ENV=prod plan`. Review the plan, set `reviewed_plan` to its printed `TF_PLAN_APPROVAL` value and run `make PROVIDER=porkbun ENV=prod apply TF_PLAN_APPROVAL="$reviewed_plan"`. A domain change replaces the record. The provider cannot move a record between domains.

## Adopt existing records

Adoption brings records that already exist at Porkbun under the root without changing them. Run it once per new managed domain, before any ordinary change to that domain.

1. Turn on API access in the Porkbun console for each managed domain only, not for the whole account.
2. Write every existing record of those domains into `records`, exactly as it is live.
3. Read the live records: `scripts/porkbun-import-blocks.py fetch --domain <domain> --out <private live.json>`. The file is mode 0600; keep it in the operator kit.
4. Make a plan without imports into a private file of its own, never the default `prod.tfplan`: this plan creates a copy of every live record and must never be applied. Run `TF_PLAN_FILE=<kit>/porkbun-no-imports.tfplan make PROVIDER=porkbun ENV=prod plan`, then save its JSON with `umask 077; PROVIDER=porkbun ENV=prod scripts/terraform-env.sh show -json <kit>/porkbun-no-imports.tfplan > <kit>/porkbun-no-imports.json`. Do not print plan JSON to a terminal or a session transcript. Records already adopted show as unchanged; every other record must be a create.
5. Generate the import blocks: `scripts/porkbun-import-blocks.py blocks --plan <kit>/porkbun-no-imports.json --live <live.json> --exclude <domain>:<id> --out terraform/ops/porkbun/imports.tf`. Every planned record needs exactly one identical live record, and every live record must be planned or named with `--exclude` (for example a record another service manages). The script refuses otherwise and names the keys and IDs, never the content. Then delete both no-imports files. `imports.tf` names real domains and record IDs and is ignored by Git.
6. Make the import plan into a second private file, `TF_PLAN_FILE=<kit>/porkbun-import.tfplan make PROVIDER=porkbun ENV=prod plan`, save its JSON the same way, and run `scripts/porkbun-import-blocks.py check --plan <kit>/porkbun-import.json --imports terraform/ops/porkbun/imports.tf`. It accepts only a plan that imports exactly those IDs with no create, update, replace or delete.
7. Set `reviewed_plan` to the import plan's printed approval value. Apply that same file with `TF_PLAN_FILE=<kit>/porkbun-import.tfplan make PROVIDER=porkbun ENV=prod apply TF_PLAN_APPROVAL="$reviewed_plan"`. Delete `imports.tf` and the plan files and make one more plan. It must report no changes.

## Pitfalls

- The provider derives a record's subdomain by dropping the last two labels of its name, so a domain under a multi-label suffix such as `example.co.uk` would import with a wrong subdomain. The root refuses such a domain.
- Porkbun returns `ttl` and `prio` as strings and can omit `prio`; the adoption script compares them as numbers, with 600 and 0 as defaults.
- A Porkbun outage leaves records as they are. The web console stays the break-glass path; record the change and bring the tfvars back in line afterwards.
