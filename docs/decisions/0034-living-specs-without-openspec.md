# 0034 — Living specs and a plain backlog replace OpenSpec and the task board

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-14

## Context

Planned work used two linked systems. OpenSpec kept the behaviour specs in `openspec/specs/` and every change as a proposal, design, task list, verification record and delta specs in `openspec/changes/`. Archival merged the deltas into the main specs. The portfolio board kept one record per task in `docs/tasks/issues/` with the statuses `backlog`, `todo`, `doing`, `review`, `blocked`, `done` and `dropped`. `taskctl` (about 5,300 lines), the pinned OpenSpec and mdtask CLIs, a pre-commit hook and a required CI job enforced the transitions, the evidence records and the close, archive and purge commits.

The repository has one maintainer. The ceremony cost more than it returned. At migration time, 94 changes were open and 42 tasks sat in `review`, because closing a task needed a complete evidence record. Their deltas never reached the main specs, so the specs did not describe merged behaviour. Agents spent turns on status transitions, receipts and archive order instead of on the change.

The value that remains is the specs themselves: requirements and testable scenarios that an agent can read before a change and check its work against. A status machine and a merge step for deltas do not add to that value.

## Decision

- The behaviour specs live in `docs/specs/<area>/<capability>.md` in the existing Requirement and Scenario format. A pull request that changes behaviour edits the matching spec in the same commit. There are no delta files and no archive step. [The specs index](../specs/README.md) holds the format rules.
- Planned work lives in one file, [the backlog](../backlog.md). Items have no status. The pull request that finishes an item deletes it. Git history is the record of finished work.
- A plan for one change is temporary: the agent's plan mode, or an ignored file under `.plans/`. A long autonomous run that must survive context compaction or a restart keeps `.work/<slug>/progress.md` on its branch (goal, done criteria, decisions, dead ends) and deletes it before merge.
- A non-obvious trade-off gets a decision record in `docs/decisions/`. A temporary plan does not keep the reason, so a reason that a later change must respect goes here.
- `taskctl`, `docs/tasks/`, `openspec/`, the OpenSpec and mdtask toolchain in `tools/tasking/`, the `task-*` Make targets, the task-contract pre-commit hook and the task-contract CI job are removed.

## Migration

The migration ran against `1b55dc26b65c` (`origin/main`).

- Of the 37 open changes in `review`, 32 had a complete task list. 23 of them recorded a passed local source check, or their implementation was found in source. Their deltas were merged into the specs with the pinned OpenSpec CLI. The taskctl gate refused them because their live, CI or artifact evidence was incomplete. The open acceptance steps are backlog items under "Awaiting acceptance".
- The other 9 complete changes in `review` were not merged. Seven had no passed local source check. Two contradict the source: the field-report contract is now version 2 while the delta specifies version 1, and two bundle contract examples have no probe interval while the delta requires one. These, the five `review` changes with open steps, and all `doing` and `backlog` work are backlog items. Each item names the commit and path that still hold its proposal and delta. The pull request that implements the item writes the spec change.
- `done` and `dropped` tasks and the 119 archived changes were not carried over. They stay in Git history.
- The two spec folders `transport/` and `transports/` were merged into `docs/specs/transports/`.

## Consequences

- Cross-repository task identifiers of the form `po4yka/ripdpi-vpn-deploy#<TASK-ID>` and the federation contract no longer resolve. Each backlog item keeps its old identifier in its metadata line, so a search for the identifier still finds the item. The peer repository must drop its federation check for this repository.
- No tool checks that a behaviour change updates its spec. Review and the agent instructions carry that rule until a drift check is added.
- Task identifiers in commit messages, changelog entries and dated documents remain as history and are not rewritten.
