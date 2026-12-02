## Context

The split-hop roles, the family egress selector, fail-closed teardown, the transportless Node B deploy and the staging cohort profiles are each owned by an open task. Each task carries its own live acceptance as operator-authorized work. No task owns the decision that the pair is ready for production cohorts.

## Goals / Non-Goals

- Goal: one recorded promotion gate, and production toggles that cannot produce a half pair.
- Non-goal: new routing, firewall or Terraform behaviour. Those belong to the blocking tasks.
- Non-goal: making split-hop the default for every cohort. Each pair doubles hosting cost; the operator chooses the cohorts.
- Non-goal: any address, hostname, key or provider account in the repository.

## Decisions

- The promotion gate is the conjunction of the blocking tasks' staging evidence plus one soak on the same pair. Rejected: a separate test harness, because the evidence already exists per task.
- The soak checks that Node A sources no recipient flow. The pilot procedure asks for upstream flow data; when no upstream vantage is available, the operator records a waiver with a reason in the verification file. Rejected: blocking promotion on provider flow logs that a provider may not offer.
- The pair refusal lives in `site.yml`, beside the existing family-scope refusals. Rejected: a Terraform-only check, because Ansible owns runtime toggles.
- Tier moves to TACTICAL, not CORE: the single-VPS family path stays the baseline.

## Contracts and ownership

- Profile files and `site.yml` refusal: one writer, after the blocking tasks land.
- Decisions and runbooks: same writer, same change.

## Risks / Trade-offs

- Node B burns faster because it carries all recipient traffic -> the egress rotation task is a prerequisite.
- The added hop adds latency -> place A and B in the same region where decision 0007 allows it.
- The public datapoints may describe a different mechanism -> the soak and the rotation records give the operator their own evidence; the decision records the reports as unverified.

## Migration Plan

Forward only. Existing single-VPS cohorts are unchanged. Rollback disables the toggles on Node A and redeploys; clients keep their bundles because Node A keeps its address.
