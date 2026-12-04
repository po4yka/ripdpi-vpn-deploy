from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import TestCase, main, mock

from scripts.tasks import taskctl


DEPLOY_AREA_PREFIXES = {
    "ansible": "ANS",
    "terraform": "TFR",
    "vpnd": "VPD",
    "xray-config": "XRY",
    "operations": "OPS",
    "monitoring": "MON",
    "security": "SEC",
    "secrets": "SCT",
    "testing": "TST",
    "ci": "CIC",
    "scripts": "SCR",
    "sbom": "SBM",
    "docs": "DOC",
    "epic": "EPC",
}
DEPLOY_PREFIX_AREAS = {prefix: area for area, prefix in DEPLOY_AREA_PREFIXES.items()}
DEPLOY_EVIDENCE_CATEGORIES = (
    "local",
    "remote_ci",
    "dry_run",
    "staging",
    "live",
    "client",
    "artifact",
)


class TaskctlFixture(TestCase):
    def setUp(self) -> None:
        # Scope configuration isolation to these synthetic repository fixtures.
        environment = {key: value for key, value in os.environ.items()
                       if not key.startswith("GIT_CONFIG_")}
        environment.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.enterContext(mock.patch.dict(os.environ, environment, clear=True))
        self.temp = tempfile.TemporaryDirectory(prefix="ripdpi-taskctl-test-")
        self.root = Path(self.temp.name)
        for relative in (
            "docs/tasks/issues",
            "docs/tasks/work",
            "openspec/changes/archive",
            "tools/tasking",
        ):
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        generated_files: dict[str, str] = {}
        for relative in taskctl.GENERATED_ASSET_PATHS:
            asset = self.root / relative
            asset.parent.mkdir(parents=True, exist_ok=True)
            asset.write_text(f"fixture for {relative}\n", encoding="utf-8")
            generated_files[relative] = hashlib.sha256(asset.read_bytes()).hexdigest()
        repository_skill = self.root / ".agents/skills/repo-task-board/SKILL.md"
        repository_skill.parent.mkdir(parents=True, exist_ok=True)
        repository_skill.write_text("repository task board fixture\n", encoding="utf-8")
        for alias_root, target_root in taskctl.COMPATIBILITY_SKILL_ROOTS.items():
            root = self.root / alias_root
            root.mkdir(parents=True, exist_ok=True)
            for name in taskctl.ALIAS_SKILL_NAMES:
                (root / name).symlink_to(f"{target_root}/{name}")
        self.write_project_config()
        self.write_federation_contract(self.root)
        (self.root / "tools/tasking/generated-assets.lock.json").write_text(
            json.dumps(
                {
                    "mdtask": "0.1.17",
                    "openspec": "1.14.3",
                    "schema": 1,
                    "files": generated_files,
                }
            )
            + "\n",
            encoding="utf-8",
        )

    def write_project_config(
        self,
        *,
        project: str = "po4yka/ripdpi-vpn-deploy",
        peers: list[str] | None = None,
        contract: int = 1,
        evidence_transfer_policy: int = 1,
        committed_review_policy: int = 1,
    ) -> None:
        (self.root / "tools/tasking/project.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "federation_contract": contract,
                    "project": project,
                    "areas": DEPLOY_AREA_PREFIXES,
                    "evidence_categories": list(DEPLOY_EVIDENCE_CATEGORIES),
                    "evidence_transfer_policy": evidence_transfer_policy,
                    "committed_review_policy": committed_review_policy,
                    "openspec_schema": "ripdpi-deploy-change",
                    "allowed_peers": peers if peers is not None else ["po4yka/RIPDPI"],
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )

    def write_federation_contract(self, root: Path) -> None:
        (root / taskctl.FEDERATION_CONTRACT_PATH).write_text(
            json.dumps(
                {
                    "contract_version": 1,
                    "identity": "owner/repository#TASK-ID",
                    "relations": ["parent", "blocked_by", "related_tasks"],
                    "required_task_fields": [
                        "id", "task_id", "path", "kind", "risk", "status", "progress", "parent",
                        "blocked_by", "related_tasks", "openspec_change", "historical",
                    ],
                    "terminal_states": ["done", "dropped"],
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def add_simple_task(
        self,
        *,
        task_id: str = "CIC-1786234567890001",
        status: str = "todo",
        kind: str = "chore",
        parent: str | None = None,
        blockers: list[str] | None = None,
        reason: str = "tooling-only",
        risk: str = "standard",
        related: list[str] | None = None,
    ) -> Path:
        values = {
            "id": task_id,
            "title": f"Task {task_id}",
            "kind": kind,
            "status": status,
            "area": DEPLOY_PREFIX_AREAS[task_id.split("-", 1)[0]],
            "priority": "high",
            "risk": risk,
            "owner": "test",
            "parent": parent,
            "blocked_by": blockers or [],
            "related_tasks": related or [],
            "spec_mode": "not-required",
            "openspec_change": None,
            "created": "2026-08-09",
            "updated": "2026-08-09",
            "spec_reason": reason,
        }
        path = self.root / "docs/tasks/issues" / f"{task_id.casefold()}.md"
        path.write_text(taskctl.render_document(values, "## Goal\n\nFixture.\n"), encoding="utf-8")
        prefix, suffix = task_id.split("-", 1)
        step_id = f"{prefix}-{int(suffix) + 1:016d}"
        (self.root / "docs/tasks/work" / f"{task_id}.md").write_text(
            f"# Work\n\n- [ ] {step_id} Execute fixture !high #chore @item:{task_id}\n",
            encoding="utf-8",
        )
        return path

    def write_board(self) -> None:
        documents, steps = taskctl.load_state(self.root)
        (self.root / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.root, documents, steps), encoding="utf-8"
        )

    def add_archived_spec_task(
        self,
        *,
        receipt: bool,
        task_id: str = "ANS-1786234567890101",
        kind: str = "feature",
        area: str = "ansible",
    ) -> Path:
        change = f"{task_id.casefold()}-change"
        prefix, suffix = task_id.split("-", 1)
        step_id = f"{prefix}-{int(suffix) + 1:016d}"
        values = {
            "id": task_id,
            "title": "Change ansible behavior",
            "kind": kind,
            "status": "review",
            "area": area,
            "priority": "high",
            "risk": "high",
            "owner": "test",
            "parent": None,
            "blocked_by": [],
            "spec_mode": "required",
            "openspec_change": change,
            "created": "2026-08-09",
            "updated": "2026-08-09",
        }
        issue = self.root / "docs/tasks/issues/change-ansible.md"
        issue.write_text(
            taskctl.render_document(values, "## Goal\n\nFixture.\n"), encoding="utf-8"
        )
        archive = self.root / "openspec/changes/archive" / f"2026-08-09-{change}"
        archive.mkdir(parents=True)
        (archive / ".openspec.yaml").write_text(
            "schema: ripdpi-deploy-change\n", encoding="utf-8"
        )
        (archive / "proposal.md").write_text(
            f"Task ID: `{task_id}`\n", encoding="utf-8"
        )
        spec = archive / "specs/change/spec.md"
        spec.parent.mkdir(parents=True)
        spec.write_text(
            f"### Requirement: REQ-{task_id}-001 — Fixture\n",
            encoding="utf-8",
        )
        (archive / "tasks.md").write_text(
            f"- [x] {step_id} Implement fixture @item:{task_id}\n",
            encoding="utf-8",
        )
        verification = {
            "task_id": task_id,
            "change": change,
            "commit_sha": "a" * 40,
        }
        for category in DEPLOY_EVIDENCE_CATEGORIES:
            verification[category] = (
                "passed" if category == "local" else "not_applicable"
            )
            verification[f"{category}_evidence"] = "Fixture evidence."
        verification_body = f"""# Verification

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-{task_id}-001 | {step_id} | Fixture evidence. | passed |
"""
        (archive / "verification.md").write_text(
            taskctl.render_document(
                verification,
                verification_body,
                order=tuple(verification),
            ),
            encoding="utf-8",
        )
        if receipt:
            (archive / ".taskctl-archive.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "task_id": task_id,
                        "change": change,
                        "outcome": "review",
                        "commit_sha": "a" * 40,
                        "archived_at": "2026-08-09T00:00:00Z",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
        return issue

    def add_active_spec_task(
        self,
        *,
        status: str = "review",
        done: bool = False,
        task_id: str = "ANS-1786234567890101",
        slug: str = "change-ansible",
        related: list[str] | None = None,
    ) -> Path:
        change = f"{task_id.casefold()}-change"
        prefix, suffix = task_id.split("-", 1)
        values = {
            "id": task_id,
            "title": "Change ansible behavior",
            "kind": "feature",
            "status": status,
            "area": DEPLOY_PREFIX_AREAS[prefix],
            "priority": "high",
            "risk": "high",
            "owner": "test",
            "parent": None,
            "blocked_by": [],
            "related_tasks": related or [],
            "spec_mode": "required",
            "openspec_change": change,
            "created": "2026-08-09",
            "updated": "2026-08-09",
        }
        issue = self.root / "docs/tasks/issues" / f"{slug}.md"
        issue.write_text(
            taskctl.render_document(values, "## Goal\n\nFixture.\n"), encoding="utf-8"
        )
        change_dir = self.root / "openspec/changes" / change
        spec = change_dir / "specs/change/spec.md"
        spec.parent.mkdir(parents=True)
        (change_dir / ".openspec.yaml").write_text(
            "schema: ripdpi-deploy-change\n", encoding="utf-8"
        )
        (change_dir / "proposal.md").write_text(
            f"Task ID: `{task_id}`\n", encoding="utf-8"
        )
        spec.write_text(
            f"### Requirement: REQ-{task_id}-001 — Fixture\n", encoding="utf-8"
        )
        mark = "x" if done else " "
        step_id = f"{prefix}-{int(suffix) + 1:016d}"
        (change_dir / "tasks.md").write_text(
            f"- [{mark}] {step_id} Implement fixture @item:{task_id}\n",
            encoding="utf-8",
        )
        verification = {"task_id": task_id, "change": change, "commit_sha": None}
        for category in DEPLOY_EVIDENCE_CATEGORIES:
            verification[category] = (
                "required" if category == "local" else "not_applicable"
            )
            verification[f"{category}_evidence"] = (
                None
                if category == "local"
                else "Fixture does not require this evidence."
            )
        body = f"""# Verification

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-{task_id}-001 | {step_id} | Pending | required |
"""
        (change_dir / "verification.md").write_text(
            taskctl.render_document(verification, body, order=tuple(verification)),
            encoding="utf-8",
        )
        return issue

    def add_shared_evidence_mapping(
        self,
        verification_path: Path,
        *,
        source_task: str,
        owner_task: str,
        requirement: str,
        command: str,
        category: str,
        source_revision: str,
    ) -> None:
        verification = taskctl.read_document(verification_path)
        row = (
            f"| {source_task} | {owner_task} | {requirement} | `{command}` | "
            f"{category} | {source_revision} |"
        )
        heading = "## Shared operational evidence ownership"
        if heading in verification.body:
            lines = verification.body.rstrip().splitlines()
            heading_index = lines.index(heading)
            index = heading_index + 3
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                index += 1
            lines.insert(index, row)
            body = "\n".join(lines) + "\n"
        else:
            body = verification.body.rstrip() + f"""

{heading}

| Source task | Operational owner | Requirement | Acceptance command | Evidence category | Source revision |
|---|---|---|---|---|---|
{row}
"""
        verification_path.write_text(
            taskctl.render_document(
                dict(verification.values),
                body,
                order=tuple(verification.values),
            ),
            encoding="utf-8",
        )


class TaskctlContractTest(TaskctlFixture):
    def test_missing_pinned_tools_fail_before_history_processes(self) -> None:
        self.add_simple_task()
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("history process started")):
            with self.assertRaisesRegex(taskctl.ContractError, "missing pinned mdtask"):
                taskctl.validate_repository(self.root, base=None)

    def test_simple_portfolio_does_not_require_openspec(self) -> None:
        self.add_simple_task()
        self.write_board()
        binary = self.root / "tools/tasking/node_modules/.bin/mdtask"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o700)
        documents, steps = taskctl.validate_repository(self.root, base=None)
        self.assertEqual((len(documents), len(steps)), (1, 1))

    def test_missing_openspec_fails_before_history_when_required(self) -> None:
        self.add_active_spec_task()
        binary = self.root / "tools/tasking/node_modules/.bin/mdtask"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o700)
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("history process started")):
            with self.assertRaisesRegex(taskctl.ContractError, "missing pinned openspec"):
                taskctl.validate_repository(self.root, base=None)

    def test_valid_simple_task_and_generated_board(self) -> None:
        self.add_simple_task()
        self.write_board()

        documents, steps = taskctl.validate_repository(
            self.root, base=None, upstreams=False
        )

        self.assertEqual(1, len(documents))
        self.assertEqual(1, len(steps))
        self.assertIn("| CIC-1786234567890001 |", (self.root / "docs/tasks/board.md").read_text())

    def test_duplicate_numeric_suffix_across_prefixes_is_rejected(self) -> None:
        self.add_simple_task(task_id="CIC-1786234567890001")
        self.add_simple_task(
            task_id="TST-1786234567890001", reason="test-only"
        )

        with self.assertRaisesRegex(taskctl.ContractError, "numeric ID suffix"):
            taskctl.load_state(self.root)

    def test_feature_cannot_waive_openspec(self) -> None:
        self.add_simple_task(kind="feature")

        with self.assertRaisesRegex(taskctl.ContractError, "cannot waive OpenSpec"):
            taskctl.load_state(self.root)

    def test_high_risk_task_cannot_waive_openspec(self) -> None:
        self.add_simple_task(risk="high")

        with self.assertRaisesRegex(taskctl.ContractError, "high-risk task cannot waive OpenSpec"):
            taskctl.load_state(self.root)

    def test_missing_blocker_is_rejected(self) -> None:
        self.add_simple_task(blockers=["CIC-1786234567890999"])

        with self.assertRaisesRegex(taskctl.ContractError, "missing or self blocker"):
            taskctl.load_state(self.root)


    def test_shared_evidence_mapping_must_match_source_and_owner_records(self) -> None:
        source_task = "ANS-1786234567890101"
        owner_task = "OPS-1786234567890201"
        self.add_active_spec_task(
            task_id=source_task,
            slug="source",
            done=True,
        )
        self.add_active_spec_task(
            task_id=owner_task,
            slug="owner",
            done=True,
            related=[source_task],
        )
        for task_id, category_state in (
            (source_task, "blocked"),
            (owner_task, "blocked"),
        ):
            verification_path = (
                self.root
                / "openspec/changes"
                / f"{task_id.casefold()}-change"
                / "verification.md"
            )
            verification = taskctl.read_document(verification_path)
            values = dict(verification.values)
            values["commit_sha"] = "a" * 40 if task_id == source_task else None
            values["live"] = category_state
            values["live_evidence"] = "External acceptance is pending."
            verification_path.write_text(
                taskctl.render_document(values, verification.body, order=tuple(values)),
                encoding="utf-8",
            )
        owner_verification = (
            self.root
            / "openspec/changes"
            / f"{owner_task.casefold()}-change"
            / "verification.md"
        )
        self.add_shared_evidence_mapping(
            owner_verification,
            source_task=source_task,
            owner_task=owner_task,
            requirement=f"REQ-{source_task}-001",
            command="make verify LIMIT=fixture",
            category="live",
            source_revision="a" * 40,
        )

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "shared live mapping does not match source record",
        ):
            taskctl.load_state(self.root)

    def test_text_ready_reports_unresolved_external_blocker(self) -> None:
        self.add_simple_task(
            blockers=["po4yka/RIPDPI#CIC-1786234567890999"]
        )
        output = StringIO()

        with redirect_stdout(output):
            taskctl.command_ready(argparse.Namespace(root=self.root, json=False))

        self.assertIn("UNRESOLVED_EXTERNAL\tCIC-1786234567890001", output.getvalue())

    def test_blocker_cycle_is_rejected(self) -> None:
        first = "CIC-1786234567890001"
        second = "CIC-1786234567890003"
        self.add_simple_task(task_id=first, blockers=[second])
        self.add_simple_task(task_id=second, blockers=[first])

        with self.assertRaisesRegex(taskctl.ContractError, "blocker cycle"):
            taskctl.load_state(self.root)

    def test_stale_board_is_rejected(self) -> None:
        self.add_simple_task()
        (self.root / "docs/tasks/board.md").write_text("stale\n", encoding="utf-8")

        with self.assertRaisesRegex(taskctl.ContractError, "board.md is stale"):
            taskctl.validate_repository(self.root, base=None, upstreams=False)

    def test_malformed_mdtask_checkbox_is_rejected(self) -> None:
        task_id = "CIC-1786234567890001"
        self.add_simple_task(task_id=task_id)
        (self.root / "docs/tasks/work" / f"{task_id}.md").write_text(
            "- [ ] Missing identifier\n", encoding="utf-8"
        )

        with self.assertRaisesRegex(taskctl.ContractError, "not a valid mdtask"):
            taskctl.load_state(self.root)

    def test_generated_asset_drift_is_rejected(self) -> None:
        self.add_simple_task()
        self.write_board()
        (self.root / ".agents/skills/mdtask/SKILL.md").write_text("drift\n", encoding="utf-8")

        with self.assertRaisesRegex(taskctl.ContractError, "generated asset drift"):
            taskctl.validate_repository(self.root, base=None, upstreams=False)

    def test_generated_asset_lock_cannot_omit_canonical_skill(self) -> None:
        lock_path = self.root / "tools/tasking/generated-assets.lock.json"
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
        del payload["files"][".agents/skills/mdtask/SKILL.md"]
        lock_path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

        with self.assertRaisesRegex(taskctl.ContractError, "wrong canonical set"):
            taskctl.validate_generated_assets(self.root)

    def test_generated_reference_drift_is_rejected(self) -> None:
        for relative in (
            ".agents/skills/openspec-explore/references/exploration-examples.md",
            ".agents/skills/openspec-sync-specs/references/spec-merge-examples.md",
        ):
            with self.subTest(path=relative):
                path = self.root / relative
                original = path.read_bytes()
                path.write_bytes(original + b"changed example\n")
                try:
                    with self.assertRaisesRegex(taskctl.ContractError, "generated asset drift"):
                        taskctl.validate_generated_assets(self.root)
                finally:
                    path.write_bytes(original)

    def test_generated_skill_alias_cannot_be_retargeted(self) -> None:
        alias = self.root / ".claude/skills/repo-task-board"
        alias.unlink()
        alias.symlink_to("../../.github/skills/repo-task-board")

        with self.assertRaisesRegex(taskctl.ContractError, "alias retargeted"):
            taskctl.validate_generated_assets(self.root)

    def test_generated_skill_alias_cannot_be_omitted(self) -> None:
        (self.root / ".github/skills/repo-task-board").unlink()

        with self.assertRaisesRegex(taskctl.ContractError, "alias missing"):
            taskctl.validate_generated_assets(self.root)

    def test_generated_contract_constants_match_independent_literal_oracle(self) -> None:
        expected_assets = {
            ".agents/skills/.openspec-target",
            ".agents/skills/mdtask-create/SKILL.md",
            ".agents/skills/mdtask-next/SKILL.md",
            ".agents/skills/mdtask/SKILL.md",
            ".agents/skills/openspec-apply-change/SKILL.md",
            ".agents/skills/openspec-archive-change/SKILL.md",
            ".agents/skills/openspec-explore/SKILL.md",
            ".agents/skills/openspec-explore/references/exploration-examples.md",
            ".agents/skills/openspec-propose/SKILL.md",
            ".agents/skills/openspec-sync-specs/SKILL.md",
            ".agents/skills/openspec-sync-specs/references/spec-merge-examples.md",
            ".agents/skills/openspec-update-change/SKILL.md",
            ".agents/skills/sdd/SKILL.md",
        }
        skill_names = {
            "mdtask",
            "mdtask-create",
            "mdtask-next",
            "openspec-apply-change",
            "openspec-archive-change",
            "openspec-explore",
            "openspec-propose",
            "openspec-sync-specs",
            "openspec-update-change",
            "repo-task-board",
            "sdd",
        }
        expected_aliases = {
            (f".claude/skills/{name}", f"../../.agents/skills/{name}")
            for name in skill_names
        } | {
            (f".github/skills/{name}", f"../../.agents/skills/{name}")
            for name in skill_names
        }
        actual_aliases = {
            (f"{alias_root}/{name}", f"{target_root}/{name}")
            for alias_root, target_root in taskctl.COMPATIBILITY_SKILL_ROOTS.items()
            for name in taskctl.ALIAS_SKILL_NAMES
        }

        self.assertEqual(expected_assets, taskctl.GENERATED_ASSET_PATHS)
        self.assertEqual(expected_aliases, actual_aliases)

    def test_transition_state_machine_rejects_terminal_shortcut(self) -> None:
        self.assertTrue(taskctl.transition_allowed("doing", "review"))
        self.assertFalse(taskctl.transition_allowed("todo", "done"))
        self.assertFalse(taskctl.transition_allowed("done", "doing"))

    def test_terminal_state_requires_taskctl_close_receipt(self) -> None:
        path = self.add_simple_task(status="review")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        work.write_text(work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"), encoding="utf-8")
        document = taskctl.read_document(path)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Manual edit.",
                "evidence_summary": "Untrusted manual claim.",
            }
        )
        path.write_text(taskctl.render_document(values, document.body), encoding="utf-8")

        with self.assertRaisesRegex(taskctl.ContractError, "lacks taskctl close receipt"):
            taskctl.load_state(self.root)

    def test_done_spec_task_cannot_keep_an_active_change(self) -> None:
        path = self.add_active_spec_task(status="review", done=True)
        document = taskctl.read_document(path)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Fixture.",
                "evidence_summary": "Fixture.",
            }
        )
        path.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        terminal = taskctl.read_document(path)
        execution = self.root / "openspec/changes/ans-1786234567890101-change/tasks.md"
        taskctl.write_lifecycle_receipt(
            self.root,
            terminal,
            execution,
            "close",
            {
                "schema": 1,
                "task_id": terminal.task_id,
                "change": terminal.values["openspec_change"],
                "outcome": "done",
                "issue_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "execution_sha256": hashlib.sha256(execution.read_bytes()).hexdigest(),
            },
        )

        with self.assertRaisesRegex(taskctl.ContractError, "requires an archived OpenSpec change"):
            taskctl.load_state(self.root)

    def test_prepare_dropped_spec_preserves_open_step_as_dropped(self) -> None:
        self.add_active_spec_task(status="review", done=False)
        execution = self.root / "openspec/changes/ans-1786234567890101-change/tasks.md"
        with execution.open("a", encoding="utf-8") as handle:
            handle.write("- [ ] DOC-1786234567890103 Document fixture @item:ANS-1786234567890101\n")
        self.add_simple_task()
        args = argparse.Namespace(
            root=self.root,
            query="ANS-1786234567890101",
            outcome="dropped",
            reason="Owner cancelled the capability.",
            evidence="Cancellation decision recorded.",
        )

        self.assertEqual(0, taskctl.command_close_prepare(args))
        documents, steps = taskctl.load_state(self.root)
        tasks_text = (
            self.root / "openspec/changes/ans-1786234567890101-change/tasks.md"
        ).read_text(encoding="utf-8")

        self.assertEqual("dropped", documents[0].values["status"])
        self.assertEqual(
            ["CIC-1786234567890002"],
            [step.task_id for step in steps],
        )
        self.assertIn("DROPPED:", tasks_text)
        self.assertNotIn("- [x]", tasks_text)
        receipt = json.loads(
            (
                self.root
                / "openspec/changes/ans-1786234567890101-change/.taskctl-drop.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(["ANS-1786234567890102", "DOC-1786234567890103"], receipt["dropped_step_ids"])
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                0,
                taskctl.command_list(
                    argparse.Namespace(
                        root=self.root,
                        status=["dropped"],
                        area=None,
                        kind=None,
                        json=True,
                    )
                ),
            )
        listed = json.loads(output.getvalue())
        self.assertEqual({"done": 0, "total": 0}, listed["tasks"][0]["progress"])

        receipt_path = execution.parent / ".taskctl-drop.json"
        original_ids = list(receipt["dropped_step_ids"])
        for invalid_ids in (original_ids + ["CIC-1786234567890104"], original_ids[:1]):
            with self.subTest(dropped_ids=invalid_ids):
                receipt["dropped_step_ids"] = invalid_ids
                receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
                with self.assertRaisesRegex(taskctl.ContractError, "do not match execution"):
                    taskctl.load_state(self.root)
        receipt["dropped_step_ids"] = list(original_ids)
        receipt["dropped_step_ids"].append("UNKNOWN-1786234567890104")
        (execution.parent / ".taskctl-drop.json").write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaisesRegex(taskctl.ContractError, "not a configured area"):
            taskctl.load_state(self.root)

        receipt["dropped_step_ids"] = original_ids + original_ids[:1]
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaisesRegex(
            taskctl.ContractError, "duplicate dropped_step_ids"
        ):
            taskctl.load_state(self.root)

        receipt["dropped_step_ids"] = original_ids
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        tasks_text = execution.read_text(encoding="utf-8")
        dropped_line = next(
            line for line in tasks_text.splitlines() if " DROPPED: " in line
        )
        execution.write_text(tasks_text + f"{dropped_line}\n", encoding="utf-8")
        close_path = execution.parent / ".taskctl-close.json"
        close_receipt = json.loads(close_path.read_text(encoding="utf-8"))
        close_receipt["execution_sha256"] = hashlib.sha256(
            execution.read_bytes()
        ).hexdigest()
        close_path.write_text(json.dumps(close_receipt), encoding="utf-8")
        with self.assertRaisesRegex(
            taskctl.ContractError, "duplicate dropped execution records"
        ):
            taskctl.load_state(self.root)

    def test_new_simple_task_uses_global_allocator_and_execution_contract(self) -> None:
        self.add_simple_task()
        args = argparse.Namespace(
            root=self.root,
            title="Add another tooling check",
            kind="chore",
            area="ci",
            priority="medium",
            risk="standard",
            owner="test",
            parent=None,
            slug=None,
            spec_mode="not-required",
            spec_reason="tooling-only",
            openspec_change=None,
        )

        self.assertEqual(0, taskctl.command_new(args))
        documents, steps = taskctl.load_state(self.root)

        self.assertEqual(2, len(documents))
        self.assertEqual(2, len(steps))
        suffixes = [taskctl.ID_RE.fullmatch(document.task_id).group(2) for document in documents]
        suffixes.extend(taskctl.ID_RE.fullmatch(step.task_id).group(2) for step in steps)
        self.assertEqual(len(suffixes), len(set(suffixes)))
        created = next(document for document in documents if document.values["title"] == args.title)
        work = self.root / "docs/tasks/work" / f"{created.task_id}.md"
        self.assertNotIn("!medium", work.read_text(encoding="utf-8"))

    def test_new_rejects_high_risk_waiver_before_writing(self) -> None:
        self.add_simple_task()
        before = set(self.root.glob("docs/tasks/issues/*.md"))
        args = argparse.Namespace(
            root=self.root,
            title="Add unsafe waiver",
            kind="chore",
            area="ci",
            priority="high",
            risk="high",
            owner="test",
            parent=None,
            slug=None,
            spec_mode="not-required",
            spec_reason="tooling-only",
            openspec_change=None,
        )

        with self.assertRaisesRegex(taskctl.ContractError, "high-risk task cannot waive OpenSpec"):
            taskctl.command_new(args)

        self.assertEqual(before, set(self.root.glob("docs/tasks/issues/*.md")))

    def test_new_rejects_missing_openspec_before_writing(self) -> None:
        self.add_simple_task()
        before = set(self.root.glob("docs/tasks/*/*.md"))
        args = argparse.Namespace(
            root=self.root,
            title="Add spec backed check",
            kind="bug",
            area="ci",
            priority="medium",
            risk="standard",
            owner="test",
            parent=None,
            slug=None,
            spec_mode="required",
            spec_reason=None,
            openspec_change=None,
        )

        with self.assertRaisesRegex(taskctl.ContractError, "missing pinned openspec"):
            taskctl.command_new(args)

        self.assertEqual(before, set(self.root.glob("docs/tasks/*/*.md")))

    def test_new_removes_task_when_openspec_scaffold_fails(self) -> None:
        self.add_simple_task()
        before = set(self.root.glob("docs/tasks/*/*.md"))
        openspec = self.root / "tools/tasking/node_modules/.bin/openspec"
        openspec.parent.mkdir(parents=True)
        openspec.write_text(
            '#!/bin/sh\necho "scaffold $1 $2 refused"\nexit 1\n', encoding="utf-8"
        )
        openspec.chmod(0o755)
        args = argparse.Namespace(
            root=self.root,
            title="Add spec backed check",
            kind="bug",
            area="ci",
            priority="medium",
            risk="standard",
            owner="test",
            parent=None,
            slug=None,
            spec_mode="required",
            spec_reason=None,
            openspec_change=None,
        )

        with self.assertRaisesRegex(taskctl.ContractError, "scaffold new change refused"):
            taskctl.command_new(args)

        self.assertEqual(before, set(self.root.glob("docs/tasks/*/*.md")))

    def test_new_task_uses_supported_mdtask_priority_tokens(self) -> None:
        self.add_simple_task()
        for priority, token in (
            ("critical", "!crit"),
            ("high", "!high"),
            ("medium", None),
            ("low", "!low"),
        ):
            with self.subTest(priority=priority):
                args = argparse.Namespace(
                    root=self.root,
                    title=f"Repair {priority} tooling",
                    kind="bug",
                    area="ci",
                    priority=priority,
                    risk="standard",
                    owner="test",
                    parent=None,
                    slug=None,
                    spec_mode="not-required",
                    spec_reason="tooling-only",
                    openspec_change=None,
                )

                self.assertEqual(0, taskctl.command_new(args))
                documents, _ = taskctl.load_state(self.root)
                created = next(document for document in documents if document.values["title"] == args.title)
                work = self.root / "docs/tasks/work" / f"{created.task_id}.md"
                text = work.read_text(encoding="utf-8")

                if token is None:
                    self.assertNotRegex(text, r" !(?:crit|critical|high|medium|low) ")
                else:
                    self.assertIn(f" {token} ", text)

    def test_archived_change_requires_taskctl_receipt(self) -> None:
        self.add_archived_spec_task(receipt=False)

        with self.assertRaisesRegex(taskctl.ContractError, "was not created by taskctl"):
            taskctl.load_state(self.root)

    def test_archived_change_with_receipt_remains_valid_during_review(self) -> None:
        self.add_archived_spec_task(receipt=True)
        documents, steps = taskctl.load_state(self.root)

        self.assertEqual("review", documents[0].values["status"])
        self.assertTrue(steps[0].done)

    def test_verification_requires_evidence_for_non_pending_states(self) -> None:
        path = self.root / "verification.md"
        path.write_text(
            """---
task_id: CIC-1786234567890001
change: tasking
commit_sha: null
local: passed
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: No dry-run evidence required.
staging: not_applicable
staging_evidence: No staging evidence required.
live: not_applicable
live_evidence: No live evidence required.
client: not_applicable
client_evidence: No client evidence required.
artifact: not_applicable
artifact_evidence: No shipped artifact.
---

# Verification
""",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(taskctl.ContractError, "local_evidence required"):
            taskctl.evidence_values(path)

    def test_shared_evidence_mapping_parses_escaped_command_pipe(self) -> None:
        task_id = "ANS-1786234567890101"
        self.add_active_spec_task(task_id=task_id, done=True)
        verification_path = (
            self.root
            / "openspec/changes"
            / f"{task_id.casefold()}-change"
            / "verification.md"
        )
        self.add_shared_evidence_mapping(
            verification_path,
            source_task=task_id,
            owner_task="OPS-1786234567890201",
            requirement=f"REQ-{task_id}-001",
            command=r"probe \| validator",
            category="live",
            source_revision="a" * 40,
        )

        mappings = taskctl.shared_evidence_mappings(
            taskctl.read_document(verification_path),
            taskctl.load_project_config(self.root),
        )

        self.assertEqual("probe | validator", mappings[0].command)


class TaskctlHistoryTest(TaskctlFixture):
    def git(self, *args: str) -> str:
        result = subprocess.run(
            ("git", *args),
            cwd=self.root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
        )
        return result.stdout.strip()

    def setUp(self) -> None:
        super().setUp()
        self.git("init", "-q")
        self.git("config", "user.name", "Taskctl Test")
        self.git("config", "user.email", "taskctl@example.invalid")

    def commit_all(self, message: str) -> str:
        self.git("add", ".")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def prepare_simple_terminal(self, path: Path) -> None:
        document = taskctl.read_document(path)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Verified.",
                "evidence_summary": "Unit fixture passed.",
            }
        )
        path.write_text(
            taskctl.render_document(values, document.body), encoding="utf-8"
        )
        work = self.root / "docs/tasks/work" / f"{document.task_id}.md"
        work.write_text(
            work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"), encoding="utf-8"
        )
        terminal = taskctl.read_document(path)
        taskctl.write_lifecycle_receipt(
            self.root,
            terminal,
            work,
            "close",
            {
                "schema": 1,
                "task_id": terminal.task_id,
                "change": None,
                "outcome": "done",
                "issue_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
            },
        )

    def purge_simple_task(self, path: Path) -> None:
        task_id = taskctl.read_document(path).task_id
        path.unlink()
        work = self.root / "docs/tasks/work" / f"{task_id}.md"
        work.unlink()
        work.with_suffix(".close.json").unlink()

    def test_deletion_without_terminal_commit_is_rejected(self) -> None:
        path = self.add_simple_task()
        self.write_board()
        base = self.commit_all("add task")
        path.unlink()
        self.commit_all("delete task")

        with self.assertRaisesRegex(taskctl.ContractError, "without a preceding committed terminal"):
            taskctl.validate_deleted_history(self.root, base)

    def test_task_added_and_deleted_within_range_requires_terminal_history(self) -> None:
        (self.root / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.root, [], []),
            encoding="utf-8",
        )
        base = self.commit_all("bootstrap strict task contract")
        path = self.add_simple_task(status="review")
        self.commit_all("add task in reviewed range")
        path.unlink()
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        work.unlink()
        self.commit_all("delete task in reviewed range")

        with self.assertRaisesRegex(taskctl.ContractError, "without a preceding committed terminal"):
            taskctl.validate_deleted_history(self.root, base)

    def test_malformed_terminal_shape_cannot_satisfy_deletion_guard(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add task")
        self.prepare_simple_terminal(path)
        document = taskctl.read_document(path)
        values = dict(document.values)
        del values["title"]
        path.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        receipt = work.with_suffix(".close.json")
        payload = json.loads(receipt.read_text(encoding="utf-8"))
        payload["issue_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(payload) + "\n", encoding="utf-8")
        self.commit_all("publish malformed terminal task")
        self.purge_simple_task(path)
        self.commit_all("purge malformed task")

        with self.assertRaisesRegex(taskctl.ContractError, "title must be a non-empty string"):
            taskctl.validate_deleted_history(self.root, base)

    def test_repaired_malformed_intermediate_snapshot_is_rejected(self) -> None:
        source_task = "CIC-1786234567890101"
        source = self.add_simple_task(task_id=source_task, status="review")
        self.add_simple_task(
            task_id="CIC-1786234567890201",
            related=[source_task],
        )
        self.write_board()
        base = self.commit_all("add source and related owner")

        document = taskctl.read_document(source)
        values = dict(document.values)
        del values["title"]
        source.write_text(
            taskctl.render_document(values, document.body), encoding="utf-8"
        )
        self.commit_all("publish malformed intermediate source")

        values["title"] = "Repaired source"
        source.write_text(
            taskctl.render_document(values, document.body), encoding="utf-8"
        )
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("repair and complete source")
        self.purge_simple_task(source)
        self.commit_all("purge repaired source")

        for action in (
            lambda: taskctl.load_state(self.root),
            lambda: taskctl.command_graph(
                argparse.Namespace(root=self.root, json=True)
            ),
            lambda: taskctl.validate_deleted_history(self.root, base),
        ):
            with self.subTest(action=action):
                with self.assertRaisesRegex(taskctl.ContractError, "title"):
                    action()

    def test_terminal_task_cannot_reopen_before_final_purge(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add task")
        self.prepare_simple_terminal(path)
        self.commit_all("record first terminal state")
        document = taskctl.read_document(path)
        values = dict(document.values)
        values["status"] = "review"
        for field in ("closed_at", "closed_reason", "evidence_summary"):
            values.pop(field)
        path.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        work.write_text(work.read_text(encoding="utf-8").replace("- [x]", "- [ ]"), encoding="utf-8")
        work.with_suffix(".close.json").unlink()
        self.commit_all("reopen terminal task")
        self.prepare_simple_terminal(path)
        self.commit_all("record second terminal state")
        self.purge_simple_task(path)
        self.commit_all("purge reopened task")

        with self.assertRaisesRegex(taskctl.ContractError, "transitioned out of terminal"):
            taskctl.validate_deleted_history(self.root, base)

    def test_rename_cannot_hide_disappearing_task_id(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add task")
        replacement = path.with_name("renamed-task.md")
        path.rename(replacement)
        replacement.write_text(
            replacement.read_text(encoding="utf-8").replace(
                "CIC-1786234567890001", "CIC-1786234567890003"
            ),
            encoding="utf-8",
        )
        self.commit_all("rename task as replacement identity")

        with self.assertRaisesRegex(taskctl.ContractError, "without a preceding committed terminal"):
            taskctl.validate_deleted_history(self.root, base)

    def test_modification_cannot_replace_task_id_without_terminal_history(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add task")
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "CIC-1786234567890001", "CIC-1786234567890003"
            ),
            encoding="utf-8",
        )
        self.commit_all("replace task identity in place")

        with self.assertRaisesRegex(taskctl.ContractError, "without a preceding committed terminal"):
            taskctl.validate_deleted_history(self.root, base)

    def test_rename_preserving_task_id_is_not_a_deletion(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add task")
        path.rename(path.with_name("renamed-task.md"))
        self.commit_all("rename task without changing identity")

        taskctl.validate_deleted_history(self.root, base)

    def test_forged_todo_to_done_history_with_open_step_is_rejected(self) -> None:
        path = self.add_simple_task(status="todo")
        self.write_board()
        base = self.commit_all("add task")
        document = taskctl.read_document(path)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Forged.",
                "evidence_summary": "Forged.",
            }
        )
        path.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        receipt = work.with_suffix(".close.json")
        receipt.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": "CIC-1786234567890001",
                    "change": None,
                    "outcome": "done",
                    "issue_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
                }
            ),
            encoding="utf-8",
        )
        self.commit_all("forge terminal state")
        path.unlink()
        work.unlink()
        receipt.unlink()
        self.commit_all("delete forged task")

        with self.assertRaisesRegex(taskctl.ContractError, "invalid terminal transition todo -> done"):
            taskctl.validate_deleted_history(self.root, base)

    def test_terminal_commit_then_deletion_is_accepted(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add task")
        document = taskctl.read_document(path)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Verified.",
                "evidence_summary": "Unit fixture passed.",
            }
        )
        path.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        work.write_text(work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"), encoding="utf-8")
        terminal = taskctl.read_document(path)
        taskctl.write_lifecycle_receipt(
            self.root,
            terminal,
            work,
            "close",
            {
                "schema": 1,
                "task_id": terminal.task_id,
                "change": None,
                "outcome": "done",
                "issue_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
            },
        )
        self.commit_all("prepare terminal state")
        path.unlink()
        work.unlink()
        work.with_suffix(".close.json").unlink()
        self.commit_all("purge task")

        taskctl.validate_deleted_history(self.root, base)

    def prepare_dropped_terminal(self, task_id: str = "CIC-1786234567890001") -> Path:
        path = self.root / "docs/tasks/issues" / f"{task_id.casefold()}.md"
        self.assertEqual(
            0,
            taskctl.command_close_prepare(
                argparse.Namespace(
                    root=self.root,
                    query=task_id,
                    outcome="dropped",
                    reason="Owner cancelled the capability.",
                    evidence="Cancellation decision recorded.",
                )
            ),
        )
        return path

    def purge_task_files(self, path: Path, work: Path, *, dropped: bool) -> None:
        path.unlink()
        work.unlink()
        work.with_suffix(".close.json").unlink()
        if dropped:
            work.with_suffix(".drop.json").unlink()

    def test_purged_dropped_task_history_validates(self) -> None:
        path = self.add_simple_task(status="review")
        self.add_simple_task(task_id="CIC-1786234567890005")
        self.write_board()
        base = self.commit_all("add reviewed tasks")
        self.prepare_dropped_terminal()
        self.write_board()
        self.commit_all("prepare dropped terminal state")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        self.purge_task_files(path, work, dropped=True)
        self.write_board()
        self.commit_all("purge dropped task")

        taskctl.validate_deleted_history(self.root, base)

    def test_purged_drop_receipt_with_phantom_id_is_rejected(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add reviewed task")
        self.prepare_dropped_terminal()
        self.write_board()
        self.commit_all("prepare dropped terminal state")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        drop_receipt = json.loads(
            work.with_suffix(".drop.json").read_text(encoding="utf-8")
        )
        drop_receipt["dropped_step_ids"].append("CIC-1786234567890104")
        work.with_suffix(".drop.json").write_text(
            json.dumps(drop_receipt) + "\n", encoding="utf-8"
        )
        self.commit_all("forge terminal state with phantom drop ID")
        self.purge_task_files(path, work, dropped=True)
        self.commit_all("purge forged dropped task")

        with self.assertRaisesRegex(
            taskctl.ContractError, "dropped receipt IDs do not match execution records"
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_purged_drop_receipt_with_duplicate_ids_is_rejected(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add reviewed task")
        self.prepare_dropped_terminal()
        self.write_board()
        self.commit_all("prepare dropped terminal state")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        text = work.read_text(encoding="utf-8")
        dropped_line = next(line for line in text.splitlines() if " DROPPED: " in line)
        work.write_text(text + f"{dropped_line}\n", encoding="utf-8")
        close_receipt = json.loads(
            work.with_suffix(".close.json").read_text(encoding="utf-8")
        )
        close_receipt["execution_sha256"] = hashlib.sha256(
            work.read_bytes()
        ).hexdigest()
        work.with_suffix(".close.json").write_text(
            json.dumps(close_receipt) + "\n", encoding="utf-8"
        )
        drop_receipt = json.loads(
            work.with_suffix(".drop.json").read_text(encoding="utf-8")
        )
        drop_receipt["dropped_step_ids"] = drop_receipt["dropped_step_ids"] * 2
        work.with_suffix(".drop.json").write_text(
            json.dumps(drop_receipt) + "\n", encoding="utf-8"
        )
        self.commit_all("forge terminal state with duplicated drop records")
        self.purge_task_files(path, work, dropped=True)
        self.commit_all("purge duplicated dropped task")

        with self.assertRaisesRegex(
            taskctl.ContractError, "duplicate dropped step IDs in drop receipt"
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_done_close_requires_committed_review_snapshot(self) -> None:
        path = self.add_simple_task(status="doing")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        work.write_text(
            work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("record implementation in progress")
        document = taskctl.read_document(path)
        values = dict(document.values)
        values["status"] = "review"
        path.write_text(
            taskctl.render_document(values, document.body), encoding="utf-8"
        )

        with self.assertRaisesRegex(
            taskctl.ContractError, "done closure requires committed review status"
        ):
            taskctl.command_close_prepare(
                argparse.Namespace(
                    root=self.root,
                    query="CIC-1786234567890001",
                    outcome="done",
                    reason="Verified.",
                    evidence="Unit fixture passed.",
                )
            )

        self.assertEqual("review", taskctl.read_document(path).values["status"])
        self.assertFalse(work.with_suffix(".close.json").exists())

    def test_openspec_adoption_ignores_pre_openspec_evidence_history(self) -> None:
        task_id = "CIC-1786234567890001"
        self.add_simple_task(
            task_id=task_id,
            status="review",
            kind="bug",
        )
        work = self.root / f"docs/tasks/work/{task_id}.md"
        work.write_text(
            work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("record pre-OpenSpec review")

        path = self.add_active_spec_task(
            status="doing",
            done=False,
            task_id=task_id,
            slug=task_id.casefold(),
        )
        work.unlink()
        self.write_board()
        self.commit_all("adopt OpenSpec")

        taskctl.validate_current_evidence_transfers(
            self.root,
            taskctl.read_document(path),
            taskctl.load_project_config(self.root),
        )

    def test_purged_openspec_adoption_ignores_pre_openspec_evidence_history(
        self,
    ) -> None:
        task_id = "CIC-1786234567890001"
        self.add_simple_task(
            task_id=task_id,
            status="review",
            kind="bug",
        )
        work = self.root / f"docs/tasks/work/{task_id}.md"
        work.write_text(
            work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"),
            encoding="utf-8",
        )
        self.write_board()
        base = self.commit_all("record pre-OpenSpec review")

        path = self.add_active_spec_task(
            status="review",
            done=True,
            task_id=task_id,
            slug=task_id.casefold(),
        )
        work.unlink()
        change = f"{task_id.casefold()}-change"
        active = self.root / "openspec/changes" / change
        verification_path = active / "verification.md"
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["commit_sha"] = base
        values["local"] = "passed"
        values["local_evidence"] = "Fixture passed."
        verification_path.write_text(
            taskctl.render_document(
                values,
                verification.body.replace(
                    "| Pending | required |", "| Fixture passed. | passed |"
                ),
                order=tuple(values),
            ),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("adopt OpenSpec in review")

        archive = self.root / "openspec/changes/archive" / f"2026-08-09-{change}"
        active.rename(archive)
        (archive / ".taskctl-archive.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": task_id,
                    "change": change,
                    "outcome": "review",
                    "commit_sha": base,
                    "archived_at": "2026-08-09T00:00:00Z",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query=task_id,
                outcome="done",
                reason="Verified.",
                evidence="Fixture passed.",
            )
        )
        self.write_board()
        self.commit_all("prepare terminal state")
        path.unlink()
        self.commit_all("purge task")

        taskctl.validate_deleted_history(self.root, base)

    def test_done_close_accepts_committed_review_snapshot(self) -> None:
        path = self.add_simple_task(status="review")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        work.write_text(
            work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("record reviewed task")

        self.assertEqual(
            0,
            taskctl.command_close_prepare(
                argparse.Namespace(
                    root=self.root,
                    query="CIC-1786234567890001",
                    outcome="done",
                    reason="Verified.",
                    evidence="Unit fixture passed.",
                )
            ),
        )

        self.assertEqual("done", taskctl.read_document(path).values["status"])
        self.assertTrue(work.with_suffix(".close.json").is_file())

    def test_committed_review_requires_same_task_at_selected_path(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        self.commit_all("record reviewed task")

        renamed = path.with_name("renamed.md")
        path.rename(renamed)
        with self.assertRaisesRegex(
            taskctl.ContractError, "done closure requires committed review status"
        ):
            taskctl.require_committed_review(
                self.root, taskctl.read_document(renamed)
            )

        renamed.rename(path)
        document = taskctl.read_document(path)
        values = dict(document.values)
        values["id"] = "CIC-1786234567890099"
        path.write_text(
            taskctl.render_document(values, document.body), encoding="utf-8"
        )
        with self.assertRaisesRegex(
            taskctl.ContractError, "done closure requires committed review status"
        ):
            taskctl.require_committed_review(
                self.root, taskctl.read_document(path)
            )

    def test_committed_review_reads_only_selected_task_from_head(self) -> None:
        path = self.add_simple_task(status="review")
        for offset in range(10, 310, 10):
            self.add_simple_task(
                task_id=f"CIC-{1786234567890001 + offset:016d}"
            )
        self.write_board()
        self.commit_all("record reviewed task with unrelated portfolio")
        document = taskctl.read_document(path)
        relative = path.relative_to(self.root).as_posix()

        original = taskctl.run_command
        git_commands: list[tuple[str, ...]] = []

        def tracked(command, *, root, capture=True):
            if command and command[0] == "git":
                git_commands.append(tuple(command))
            return original(command, root=root, capture=capture)

        with mock.patch.object(taskctl, "run_command", side_effect=tracked):
            taskctl.require_committed_review(self.root, document)

        self.assertEqual(
            [("git", "show", f"HEAD:{relative}")],
            git_commands,
        )

    def test_terminal_task_in_first_strict_revision_resolves(self) -> None:
        path = self.add_simple_task(status="review")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.prepare_simple_terminal(path)
        self.write_board()
        self.commit_all("bootstrap strict contract with terminal task")
        self.purge_simple_task(path)
        self.write_board()
        self.commit_all("purge initial terminal task")

        resolved = taskctl.resolve_terminal_task(
            self.root,
            "CIC-1786234567890001",
            taskctl.load_project_config(self.root),
        )

        self.assertIsNotNone(resolved)
        self.assertEqual("done", resolved["status"])

    def test_required_evidence_cannot_be_reclassified_not_applicable_before_purge(
        self,
    ) -> None:
        path = self.add_active_spec_task(status="review", done=True)
        change = "ans-1786234567890101-change"
        active = self.root / "openspec/changes" / change
        verification_path = active / "verification.md"
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["local"] = "blocked"
        values["local_evidence"] = "Required isolated acceptance is unavailable."
        body = verification.body.replace(
            "| Pending | required |", "| Source passed. | passed |"
        )
        verification_path.write_text(
            taskctl.render_document(values, body, order=tuple(values)),
            encoding="utf-8",
        )
        self.write_board()
        base = self.commit_all("record blocked acceptance")

        archive = self.root / "openspec/changes/archive" / f"2026-08-09-{change}"
        active.rename(archive)
        verification_path = archive / "verification.md"
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["commit_sha"] = base
        values["local"] = "not_applicable"
        values["local_evidence"] = "Delegated elsewhere."
        verification_path.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        (archive / ".taskctl-archive.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": "ANS-1786234567890101",
                    "change": change,
                    "outcome": "review",
                    "commit_sha": base,
                    "archived_at": "2026-08-09T00:00:00Z",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(
            taskctl.ContractError,
            "local evidence changed from blocked to not_applicable without a shared mapping",
        ):
            taskctl.command_close_prepare(
                argparse.Namespace(
                    root=self.root,
                    query="ANS-1786234567890101",
                    outcome="done",
                    reason="All acceptance passed.",
                    evidence="Source and delegated checks passed.",
                )
            )
        self.assertEqual("review", taskctl.read_document(path).values["status"])
        self.assertTrue(archive.is_dir())
        self.assertFalse((archive / ".taskctl-close.json").exists())

    def test_archive_rejects_unmapped_evidence_reclassification_before_mutation(
        self,
    ) -> None:
        self.write_project_config(evidence_transfer_policy=0)
        task_id = "ANS-1786234567890101"
        change = f"{task_id.casefold()}-change"
        self.add_active_spec_task(
            status="review",
            done=True,
            task_id=task_id,
        )
        verification_path = self.root / "openspec/changes" / change / "verification.md"
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Source checks passed."
        values["live"] = "blocked"
        values["live_evidence"] = "Operational acceptance is unavailable."
        verification_path.write_text(
            taskctl.render_document(
                values,
                verification.body.replace(
                    "| Pending | required |", "| Source checks passed. | passed |"
                ),
                order=tuple(values),
            ),
            encoding="utf-8",
        )
        self.write_board()
        source_revision = self.commit_all("record blocked operational evidence")

        config_path = self.root / "tools/tasking/project.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["evidence_transfer_policy"] = 1
        config_path.write_text(json.dumps(config, sort_keys=True) + "\n", encoding="utf-8")
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["commit_sha"] = source_revision
        values["live"] = "not_applicable"
        values["live_evidence"] = "Delegated elsewhere."
        verification_path.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("activate policy with invalid transfer")

        openspec = self.root / "tools/tasking/node_modules/.bin/openspec"
        marker = self.root / "archive-invoked"
        openspec.parent.mkdir(parents=True)
        openspec.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = archive ]; then touch archive-invoked; fi\n"
            "exit 0\n",
            encoding="utf-8",
        )
        openspec.chmod(0o755)

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "live evidence changed from blocked to not_applicable without a shared mapping",
        ):
            taskctl.command_openspec_archive(
                argparse.Namespace(root=self.root, change=change)
            )

        self.assertTrue((self.root / "openspec/changes" / change).is_dir())
        self.assertFalse(marker.exists())

    def test_archive_ready_rejects_unmapped_transfer_created_in_merged_lane(
        self,
    ) -> None:
        owner_task = "CIC-1786234567890001"
        source_task = "ANS-1786234567890101"
        self.add_simple_task(task_id=owner_task)
        self.write_board()
        self.commit_all("bootstrap strict contract")
        integration_branch = self.git("branch", "--show-current")

        self.git("switch", "-c", "unmapped-transfer")
        self.add_active_spec_task(
            status="review",
            done=True,
            task_id=source_task,
            slug="source",
        )
        change = f"{source_task.casefold()}-change"
        verification_path = (
            self.root / "openspec/changes" / change / "verification.md"
        )
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Local checks passed."
        values["live"] = "blocked"
        values["live_evidence"] = "Live acceptance is unavailable."
        verification_path.write_text(
            taskctl.render_document(
                values,
                verification.body.replace(
                    "| Pending | required |", "| Local checks passed. | passed |"
                ),
                order=tuple(values),
            ),
            encoding="utf-8",
        )
        self.write_board()
        source_revision = self.commit_all("record blocked live evidence")

        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["commit_sha"] = source_revision
        values["live"] = "not_applicable"
        values["live_evidence"] = "Delegated elsewhere without mapping."
        verification_path.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("reclassify live evidence without mapping")

        self.git("switch", integration_branch)
        self.git(
            "merge",
            "--no-ff",
            "unmapped-transfer",
            "-m",
            "merge unmapped transfer",
        )
        openspec = self.root / "tools/tasking/node_modules/.bin/openspec"
        openspec.parent.mkdir(parents=True)
        openspec.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        openspec.chmod(0o755)

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "live evidence changed from blocked to not_applicable without a shared mapping",
        ):
            taskctl.command_verify(
                argparse.Namespace(
                    root=self.root,
                    query=source_task,
                    archive_ready=True,
                )
            )

    def test_validate_and_verify_reject_an_uncommitted_unmapped_transfer(
        self,
    ) -> None:
        # Once committed, an unmapped transfer can never be archived, so the
        # pre-commit validate and a plain verify must refuse it first.
        source_task = "ANS-1786234567890101"
        self.add_active_spec_task(status="review", done=True, task_id=source_task)
        verification_path = (
            self.root
            / "openspec/changes"
            / f"{source_task.casefold()}-change"
            / "verification.md"
        )
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["live"] = "blocked"
        values["live_evidence"] = "Live acceptance is unavailable."
        verification_path.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("record blocked live evidence")

        values["live"] = "not_applicable"
        values["live_evidence"] = "Delegated elsewhere without mapping."
        verification_path.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        openspec = self.root / "tools/tasking/node_modules/.bin/openspec"
        openspec.parent.mkdir(parents=True)
        openspec.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        openspec.chmod(0o755)

        message = "live evidence changed from blocked to not_applicable without a shared mapping"
        with self.assertRaisesRegex(taskctl.ContractError, message):
            taskctl.validate_repository(self.root, base=None, upstreams=False)
        with self.assertRaisesRegex(taskctl.ContractError, message):
            taskctl.command_verify(
                argparse.Namespace(root=self.root, query=source_task, archive_ready=False)
            )

    def test_validate_base_rejects_an_unmapped_transfer_reverted_in_the_range(
        self,
    ) -> None:
        source_task = "ANS-1786234567890101"
        self.add_active_spec_task(status="review", done=True, task_id=source_task)
        verification_path = (
            self.root
            / "openspec/changes"
            / f"{source_task.casefold()}-change"
            / "verification.md"
        )
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["live"] = "blocked"
        values["live_evidence"] = "Live acceptance is unavailable."
        blocked = taskctl.render_document(values, verification.body, order=tuple(values))
        verification_path.write_text(blocked, encoding="utf-8")
        self.write_board()
        base = self.commit_all("record blocked live evidence")

        values["live"] = "not_applicable"
        values["live_evidence"] = "Delegated elsewhere without mapping."
        verification_path.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        self.commit_all("reclassify live evidence without mapping")
        verification_path.write_text(blocked, encoding="utf-8")
        self.commit_all("restore blocked live evidence")

        # Without a range nothing changed, so the slow history scan is skipped.
        taskctl.validate_repository(self.root, base=None, upstreams=False)
        with self.assertRaisesRegex(
            taskctl.ContractError,
            "live evidence changed from blocked to not_applicable without a shared mapping",
        ):
            taskctl.validate_repository(self.root, base=base, upstreams=False)

    def test_historical_related_task_rejects_unmapped_evidence_transfer(
        self,
    ) -> None:
        source_task = "ANS-1786234567890101"
        owner_task = "CIC-1786234567890001"
        source = self.add_active_spec_task(
            status="review",
            done=True,
            task_id=source_task,
            slug="source",
        )
        self.add_simple_task(task_id=owner_task, related=[source_task])
        change = f"{source_task.casefold()}-change"
        verification_path = (
            self.root / "openspec/changes" / change / "verification.md"
        )
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Local checks passed."
        values["live"] = "blocked"
        values["live_evidence"] = "Live acceptance is unavailable."
        verification_path.write_text(
            taskctl.render_document(
                values,
                verification.body.replace(
                    "| Pending | required |", "| Local checks passed. | passed |"
                ),
                order=tuple(values),
            ),
            encoding="utf-8",
        )
        self.write_board()
        source_revision = self.commit_all("record blocked source evidence")

        active = self.root / "openspec/changes" / change
        archive = (
            self.root
            / "openspec/changes/archive"
            / f"2026-08-09-{change}"
        )
        active.rename(archive)
        verification_path = archive / "verification.md"
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["commit_sha"] = source_revision
        values["live"] = "not_applicable"
        values["live_evidence"] = "Delegated elsewhere without mapping."
        verification_path.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        (archive / ".taskctl-archive.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": source_task,
                    "change": change,
                    "outcome": "review",
                    "commit_sha": source_revision,
                    "archived_at": "2026-08-09T00:00:00Z",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        source_document = taskctl.read_document(source)
        source_values = dict(source_document.values)
        source_values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Forged closure after unmapped transfer.",
                "evidence_summary": "Structurally valid receipts only.",
            }
        )
        source.write_text(
            taskctl.render_document(source_values, source_document.body),
            encoding="utf-8",
        )
        execution = archive / "tasks.md"
        (archive / ".taskctl-close.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": source_task,
                    "change": change,
                    "outcome": "done",
                    "issue_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                    "execution_sha256": hashlib.sha256(
                        execution.read_bytes()
                    ).hexdigest(),
                }
            )
            + "\n",
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("forge structurally valid terminal snapshot")
        source.unlink()
        self.commit_all("purge source with unmapped transfer")

        for action in (
            lambda: taskctl.load_state(self.root),
            lambda: taskctl.command_graph(
                argparse.Namespace(root=self.root, json=True)
            ),
        ):
            with self.subTest(action=action):
                with self.assertRaisesRegex(
                    taskctl.ContractError,
                    "live evidence changed from blocked to not_applicable without a shared mapping",
                ):
                    action()

    def test_legacy_not_applicable_evidence_survives_policy_activation(self) -> None:
        self.write_project_config(evidence_transfer_policy=0)
        task_id = "ANS-1786234567890101"
        task = self.add_active_spec_task(status="review", done=True, task_id=task_id)
        verification_path = (
            self.root
            / "openspec/changes"
            / f"{task_id.casefold()}-change"
            / "verification.md"
        )
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Source checks passed."
        verification_path.write_text(
            taskctl.render_document(
                values,
                verification.body.replace(
                    "| Pending | required |", "| Source checks passed. | passed |"
                ),
                order=tuple(values),
            ),
            encoding="utf-8",
        )
        self.write_board()
        source_revision = self.commit_all("record legacy not-applicable evidence")

        self.write_project_config(evidence_transfer_policy=1)
        verification = taskctl.read_document(verification_path)
        values = dict(verification.values)
        values["commit_sha"] = source_revision
        verification_path.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("activate evidence transfer policy")
        openspec = self.root / "tools/tasking/node_modules/.bin/openspec"
        openspec.parent.mkdir(parents=True)
        openspec.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        openspec.chmod(0o755)

        result = taskctl.command_verify(
            argparse.Namespace(root=self.root, query=task_id, archive_ready=True)
        )

        self.assertEqual(0, result)
        self.assertEqual("review", taskctl.read_document(task).values["status"])

    def test_archive_ready_requires_resolved_requirement_rows(self) -> None:
        task_id = "ANS-1786234567890101"
        self.add_active_spec_task(status="review", done=True, task_id=task_id)
        self.write_board()
        self.commit_all("add review task")
        verification_path = (
            self.root
            / "openspec/changes"
            / f"{task_id.casefold()}-change"
            / "verification.md"
        )
        openspec = self.root / "tools/tasking/node_modules/.bin/openspec"
        openspec.parent.mkdir(parents=True)
        openspec.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        openspec.chmod(0o755)
        template = taskctl.read_document(verification_path)
        values = dict(template.values)
        values["local"] = "passed"
        values["local_evidence"] = "Source checks passed."
        values["commit_sha"] = "a" * 40
        for row_result, refused in (
            ("Passed locally; CI pending", True),
            ("passed", False),
        ):
            with self.subTest(row_result=row_result):
                verification_path.write_text(
                    taskctl.render_document(
                        values,
                        template.body.replace(
                            "| Pending | required |",
                            f"| Source checks passed. | {row_result} |",
                        ),
                        order=tuple(values),
                    ),
                    encoding="utf-8",
                )
                verify = argparse.Namespace(
                    root=self.root, query=task_id, archive_ready=True
                )
                if refused:
                    with self.assertRaisesRegex(
                        taskctl.ContractError,
                        f"REQ-{task_id}-001 lacks resolved archive evidence",
                    ):
                        taskctl.command_verify(verify)
                else:
                    self.assertEqual(0, taskctl.command_verify(verify))

    def test_exact_shared_mapping_allows_evidence_ownership_transfer(self) -> None:
        source_task = "ANS-1786234567890101"
        owner_task = "OPS-1786234567890201"
        change = f"{source_task.casefold()}-change"
        self.add_active_spec_task(
            status="review",
            done=True,
            task_id=source_task,
            slug="source",
        )
        self.add_active_spec_task(
            status="review",
            done=True,
            task_id=owner_task,
            slug="owner",
            related=[source_task],
        )
        active = self.root / "openspec/changes" / change
        second_requirement = f"REQ-{source_task}-002"
        second_step = "ANS-1786234567890103"
        source_spec = active / "specs/change/spec.md"
        source_spec.write_text(
            source_spec.read_text(encoding="utf-8")
            + f"\n### Requirement: {second_requirement} — Second fixture\n",
            encoding="utf-8",
        )
        source_tasks = active / "tasks.md"
        source_tasks.write_text(
            source_tasks.read_text(encoding="utf-8")
            + f"- [x] {second_step} Verify second fixture @item:{source_task}\n",
            encoding="utf-8",
        )
        source_verification = active / "verification.md"
        verification = taskctl.read_document(source_verification)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Source checks passed."
        values["live"] = "blocked"
        values["live_evidence"] = "Exact operational acceptance is unavailable."
        body = (
            verification.body.replace(
                "| Pending | required |", "| Source passed. | passed |"
            ).rstrip()
            + f"\n| {second_requirement} | {second_step} | Source passed. | passed |\n"
        )
        source_verification.write_text(
            taskctl.render_document(values, body, order=tuple(values)),
            encoding="utf-8",
        )
        self.write_board()
        base = self.commit_all("record blocked source acceptance")

        archive = self.root / "openspec/changes/archive" / f"2026-08-09-{change}"
        active.rename(archive)
        source_verification = archive / "verification.md"
        verification = taskctl.read_document(source_verification)
        values = dict(verification.values)
        values["commit_sha"] = base
        values["live"] = "not_applicable"
        values["live_evidence"] = f"Transferred to {owner_task}."
        source_verification.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        mapping = {
            "source_task": source_task,
            "owner_task": owner_task,
            "requirement": f"REQ-{source_task}-001",
            "command": "make verify LIMIT=fixture",
            "category": "live",
            "source_revision": base,
        }
        self.add_shared_evidence_mapping(source_verification, **mapping)
        owner_verification = (
            self.root
            / "openspec/changes"
            / f"{owner_task.casefold()}-change"
            / "verification.md"
        )
        owner_document = taskctl.read_document(owner_verification)
        owner_values = dict(owner_document.values)
        owner_values["live"] = "blocked"
        owner_values["live_evidence"] = "Owned external acceptance is pending."
        owner_verification.write_text(
            taskctl.render_document(
                owner_values,
                owner_document.body,
                order=tuple(owner_values),
            ),
            encoding="utf-8",
        )
        self.add_shared_evidence_mapping(owner_verification, **mapping)
        (archive / ".taskctl-archive.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": source_task,
                    "change": change,
                    "outcome": "review",
                    "commit_sha": base,
                    "archived_at": "2026-08-09T00:00:00Z",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(
            taskctl.ContractError, "does not map every source requirement"
        ):
            taskctl.load_state(self.root)

        second_mapping = dict(mapping, requirement=second_requirement)
        self.add_shared_evidence_mapping(source_verification, **second_mapping)
        self.add_shared_evidence_mapping(owner_verification, **second_mapping)
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query=source_task,
                outcome="done",
                reason="Source acceptance transferred.",
                evidence="Exact operational ownership mapping retained.",
            )
        )
        self.commit_all("record mapped terminal closure")
        taskctl.command_close_purge(
            argparse.Namespace(root=self.root, query=source_task)
        )
        self.commit_all("purge mapped source")

        documents, _ = taskctl.load_state(self.root)
        self.assertEqual([owner_task], [document.task_id for document in documents])
        taskctl.validate_deleted_history(self.root, base)

        owner_issue = self.root / "docs/tasks/issues/owner.md"
        original_issue = owner_issue.read_bytes()
        original_verification = owner_verification.read_bytes()
        owner = taskctl.read_document(owner_issue)
        owner_values = dict(owner.values)
        owner_values["related_tasks"] = []
        owner_issue.write_text(
            taskctl.render_document(owner_values, owner.body), encoding="utf-8"
        )
        owner_document = taskctl.read_document(owner_verification)
        owner_body = owner_document.body.split(
            "\n## Shared operational evidence ownership\n", 1
        )[0].rstrip() + "\n"
        owner_verification.write_text(
            taskctl.render_document(
                dict(owner_document.values),
                owner_body,
                order=tuple(owner_document.values),
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(
            taskctl.ContractError,
            "historical source record requires retained related task",
        ):
            taskctl.load_state(self.root)
        owner_issue.write_bytes(original_issue)
        owner_verification.write_bytes(original_verification)

        owner_document = taskctl.read_document(owner_verification)
        owner_body = owner_document.body.split(
            "\n## Shared operational evidence ownership\n", 1
        )[0].rstrip() + "\n"
        owner_verification.write_text(
            taskctl.render_document(
                dict(owner_document.values),
                owner_body,
                order=tuple(owner_document.values),
            ),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "shared live mapping does not match historical source record",
        ):
            taskctl.load_state(self.root)

    def test_later_complete_mapping_cures_a_committed_unmapped_transfer(self) -> None:
        source_task = "ANS-1786234567890101"
        owner_task = "OPS-1786234567890201"
        self.add_active_spec_task(
            status="review", done=True, task_id=source_task, slug="source"
        )
        self.add_active_spec_task(
            status="review",
            done=True,
            task_id=owner_task,
            slug="owner",
            related=[source_task],
        )
        source_verification = (
            self.root / "openspec/changes" / f"{source_task.casefold()}-change" / "verification.md"
        )
        verification = taskctl.read_document(source_verification)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Source checks passed."
        values["live"] = "blocked"
        values["live_evidence"] = "Live acceptance is unavailable."
        body = verification.body.replace("| Pending | required |", "| Source passed. | passed |")
        source_verification.write_text(
            taskctl.render_document(values, body, order=tuple(values)), encoding="utf-8"
        )
        self.write_board()
        base = self.commit_all("record blocked live evidence")

        values["commit_sha"] = base
        values["live"] = "not_applicable"
        values["live_evidence"] = f"Transferred to {owner_task}."
        source_verification.write_text(
            taskctl.render_document(values, body, order=tuple(values)), encoding="utf-8"
        )
        transfer = self.commit_all("transfer live evidence before recording the mapping")

        openspec =self.root / "tools/tasking/node_modules/.bin/openspec"
        openspec.parent.mkdir(parents=True)
        openspec.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        openspec.chmod(0o755)
        verify = argparse.Namespace(root=self.root, query=source_task, archive_ready=True)
        with self.assertRaisesRegex(
            taskctl.ContractError,
            "without a shared mapping that survives until current snapshot",
        ):
            taskctl.command_verify(verify)

        mapping = {
            "source_task": source_task,
            "owner_task": owner_task,
            "requirement": f"REQ-{source_task}-001",
            "command": "make verify LIMIT=fixture",
            "category": "live",
            "source_revision": base,
        }
        self.add_shared_evidence_mapping(source_verification, **mapping)
        # A cure recorded only by the source task is not accepted.
        with self.assertRaisesRegex(
            taskctl.ContractError, "shared live mapping does not match owner record"
        ):
            taskctl.command_verify(verify)

        owner_verification = (
            self.root / "openspec/changes" / f"{owner_task.casefold()}-change" / "verification.md"
        )
        owner_document = taskctl.read_document(owner_verification)
        owner_values = dict(owner_document.values)
        owner_values["live"] = "blocked"
        owner_values["live_evidence"] = "Owned live acceptance is pending."
        owner_verification.write_text(
            taskctl.render_document(owner_values, owner_document.body, order=tuple(owner_values)),
            encoding="utf-8",
        )
        self.add_shared_evidence_mapping(owner_verification, **mapping)
        self.commit_all("cure the transfer with a complete mapping")
        taskctl.command_verify(verify)
        # Only a transfer already on the trusted base may be cured; a reviewed
        # range must map its own transfer.
        taskctl.validate_repository(self.root, base=transfer, upstreams=False)
        with self.assertRaisesRegex(
            taskctl.ContractError,
            "live evidence changed from blocked to not_applicable without a shared mapping",
        ):
            taskctl.validate_repository(self.root, base=base, upstreams=False)

        # The terminal-history path accepts the cure through closure and purge.
        change = f"{source_task.casefold()}-change"
        archive = self.root / "openspec/changes/archive" / f"2026-08-09-{change}"
        (self.root / "openspec/changes" / change).rename(archive)
        (archive / ".taskctl-archive.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": source_task,
                    "change": change,
                    "outcome": "review",
                    "commit_sha": base,
                    "archived_at": "2026-08-09T00:00:00Z",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query=source_task,
                outcome="done",
                reason="Live acceptance transferred.",
                evidence="Cured ownership mapping retained.",
            )
        )
        self.commit_all("record cured terminal closure")
        taskctl.command_close_purge(argparse.Namespace(root=self.root, query=source_task))
        self.commit_all("purge cured source")
        taskctl.validate_deleted_history(self.root, base)

    def test_partial_mapping_at_the_transfer_stays_refused_after_completion(self) -> None:
        source_task = "ANS-1786234567890101"
        owner_task = "OPS-1786234567890201"
        self.add_active_spec_task(
            status="review", done=True, task_id=source_task, slug="source"
        )
        self.add_active_spec_task(
            status="review", done=True, task_id=owner_task, slug="owner", related=[source_task]
        )
        active = self.root / "openspec/changes" / f"{source_task.casefold()}-change"
        second = f"REQ-{source_task}-002"
        spec = active / "specs/change/spec.md"
        spec.write_text(
            spec.read_text(encoding="utf-8") + f"\n### Requirement: {second} — Second fixture\n",
            encoding="utf-8",
        )
        tasks = active / "tasks.md"
        tasks.write_text(
            tasks.read_text(encoding="utf-8")
            + f"- [x] ANS-1786234567890103 Verify second fixture @item:{source_task}\n",
            encoding="utf-8",
        )
        source_verification = active / "verification.md"
        verification = taskctl.read_document(source_verification)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Source checks passed."
        values["live"] = "blocked"
        values["live_evidence"] = "Live acceptance is unavailable."
        body = (
            verification.body.replace("| Pending | required |", "| Source passed. | passed |").rstrip()
            + f"\n| {second} | ANS-1786234567890103 | Source passed. | passed |\n"
        )
        source_verification.write_text(
            taskctl.render_document(values, body, order=tuple(values)), encoding="utf-8"
        )
        owner_verification = (
            self.root / "openspec/changes" / f"{owner_task.casefold()}-change" / "verification.md"
        )
        owner_document = taskctl.read_document(owner_verification)
        owner_values = dict(owner_document.values)
        owner_values["live"] = "blocked"
        owner_values["live_evidence"] = "Owned live acceptance is pending."
        owner_verification.write_text(
            taskctl.render_document(owner_values, owner_document.body, order=tuple(owner_values)),
            encoding="utf-8",
        )
        self.write_board()
        base = self.commit_all("record blocked live evidence")

        values["commit_sha"] = base
        values["live"] = "not_applicable"
        values["live_evidence"] = f"Transferred to {owner_task}."
        source_verification.write_text(
            taskctl.render_document(values, body, order=tuple(values)), encoding="utf-8"
        )
        mapping = {
            "source_task": source_task,
            "owner_task": owner_task,
            "requirement": f"REQ-{source_task}-001",
            "command": "make verify LIMIT=fixture",
            "category": "live",
            "source_revision": base,
        }
        for path in (source_verification, owner_verification):
            self.add_shared_evidence_mapping(path, **mapping)
        self.commit_all("transfer live evidence with one of two requirements mapped")

        for path in (source_verification, owner_verification):
            self.add_shared_evidence_mapping(path, **dict(mapping, requirement=second))
        self.commit_all("complete the mapping later")

        openspec = self.root / "tools/tasking/node_modules/.bin/openspec"
        openspec.parent.mkdir(parents=True)
        openspec.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        openspec.chmod(0o755)
        # Only a transfer with no mapping row at all may be cured later.
        with self.assertRaisesRegex(
            taskctl.ContractError, "does not map every source requirement"
        ):
            taskctl.command_verify(
                argparse.Namespace(root=self.root, query=source_task, archive_ready=True)
            )

    def test_shared_mapping_must_survive_until_terminal_snapshot(self) -> None:
        source_task = "ANS-1786234567890101"
        owner_task = "OPS-1786234567890201"
        change = f"{source_task.casefold()}-change"
        source_issue = self.add_active_spec_task(
            status="review", done=True, task_id=source_task, slug="source"
        )
        owner_issue = self.add_active_spec_task(
            status="review",
            done=True,
            task_id=owner_task,
            slug="owner",
            related=[source_task],
        )
        source_verification = (
            self.root / "openspec/changes" / change / "verification.md"
        )
        source_document = taskctl.read_document(source_verification)
        source_values = dict(source_document.values)
        source_values["local"] = "passed"
        source_values["local_evidence"] = "Source checks passed."
        source_values["live"] = "blocked"
        source_values["live_evidence"] = "External acceptance is pending."
        source_verification.write_text(
            taskctl.render_document(
                source_values,
                source_document.body.replace(
                    "| Pending | required |", "| Source passed. | passed |"
                ),
                order=tuple(source_values),
            ),
            encoding="utf-8",
        )
        owner_verification = (
            self.root
            / "openspec/changes"
            / f"{owner_task.casefold()}-change"
            / "verification.md"
        )
        owner_document = taskctl.read_document(owner_verification)
        owner_values = dict(owner_document.values)
        owner_values["live"] = "blocked"
        owner_values["live_evidence"] = "Owned external acceptance is pending."
        owner_verification.write_text(
            taskctl.render_document(
                owner_values, owner_document.body, order=tuple(owner_values)
            ),
            encoding="utf-8",
        )
        self.write_board()
        source_revision = self.commit_all("record blocked source acceptance")

        archive = self.root / "openspec/changes/archive" / f"2026-08-09-{change}"
        source_verification.parent.rename(archive)
        source_verification = archive / "verification.md"
        source_document = taskctl.read_document(source_verification)
        source_values = dict(source_document.values)
        source_values["commit_sha"] = source_revision
        source_values["live"] = "not_applicable"
        source_values["live_evidence"] = f"Transferred to {owner_task}."
        source_verification.write_text(
            taskctl.render_document(
                source_values, source_document.body, order=tuple(source_values)
            ),
            encoding="utf-8",
        )
        mapping = {
            "source_task": source_task,
            "owner_task": owner_task,
            "requirement": f"REQ-{source_task}-001",
            "command": "make verify LIMIT=fixture",
            "category": "live",
            "source_revision": source_revision,
        }
        self.add_shared_evidence_mapping(source_verification, **mapping)
        self.add_shared_evidence_mapping(owner_verification, **mapping)
        (archive / ".taskctl-archive.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": source_task,
                    "change": change,
                    "outcome": "review",
                    "commit_sha": source_revision,
                    "archived_at": "2026-08-09T00:00:00Z",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        self.commit_all("record valid evidence transfer")

        for verification_path in (source_verification, owner_verification):
            document = taskctl.read_document(verification_path)
            body = document.body.split(
                "\n## Shared operational evidence ownership\n", 1
            )[0].rstrip() + "\n"
            verification_path.write_text(
                taskctl.render_document(
                    dict(document.values), body, order=tuple(document.values)
                ),
                encoding="utf-8",
            )
        owner = taskctl.read_document(owner_issue)
        owner_values = dict(owner.values)
        owner_values["related_tasks"] = []
        owner_issue.write_text(
            taskctl.render_document(owner_values, owner.body), encoding="utf-8"
        )
        with self.assertRaisesRegex(
            taskctl.ContractError,
            "without a shared mapping that survives until current snapshot",
        ):
            taskctl.command_close_prepare(
                argparse.Namespace(
                    root=self.root,
                    query=source_task,
                    outcome="done",
                    reason="Source acceptance transferred.",
                    evidence="Transfer was removed before closure.",
                )
            )
        self.assertEqual("review", taskctl.read_document(source_issue).values["status"])
        self.assertTrue(archive.is_dir())
        self.assertFalse((archive / ".taskctl-close.json").exists())

    def test_source_revision_must_be_a_reachable_commit(self) -> None:
        base = self.commit_all("record integration history")
        with self.assertRaisesRegex(
            taskctl.ContractError, "source revision is not a commit"
        ):
            taskctl.validate_source_revision(
                self.root,
                "a" * 40,
                base,
                context="fixture",
            )

        integration_branch = self.git("branch", "--show-current")
        self.git("switch", "-c", "unmerged-source")
        (self.root / "unmerged.txt").write_text("unmerged\n", encoding="utf-8")
        unreachable = self.commit_all("record unmerged source")
        self.git("switch", integration_branch)
        with self.assertRaisesRegex(
            taskctl.ContractError, "source revision is not reachable"
        ):
            taskctl.validate_source_revision(
                self.root,
                unreachable,
                base,
                context="fixture",
            )

    def test_shared_requirement_must_exist_at_recorded_source_revision(self) -> None:
        source_task = "ANS-1786234567890101"
        owner_task = "OPS-1786234567890201"
        source_change = f"{source_task.casefold()}-change"
        self.add_active_spec_task(
            status="review",
            done=True,
            task_id=source_task,
            slug="source",
        )
        self.add_active_spec_task(
            status="review",
            done=True,
            task_id=owner_task,
            slug="owner",
            related=[source_task],
        )
        source_verification = (
            self.root / "openspec/changes" / source_change / "verification.md"
        )
        verification = taskctl.read_document(source_verification)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Source checks passed."
        values["live"] = "blocked"
        values["live_evidence"] = "External acceptance is pending."
        source_verification.write_text(
            taskctl.render_document(
                values,
                verification.body.replace(
                    "| Pending | required |", "| Source passed. | passed |"
                ),
                order=tuple(values),
            ),
            encoding="utf-8",
        )
        owner_verification = (
            self.root
            / "openspec/changes"
            / f"{owner_task.casefold()}-change"
            / "verification.md"
        )
        owner_document = taskctl.read_document(owner_verification)
        owner_values = dict(owner_document.values)
        owner_values["live"] = "blocked"
        owner_values["live_evidence"] = "Owned external acceptance is pending."
        owner_verification.write_text(
            taskctl.render_document(
                owner_values,
                owner_document.body,
                order=tuple(owner_values),
            ),
            encoding="utf-8",
        )
        self.write_board()
        source_revision = self.commit_all("record source contract")

        source_document = taskctl.read_document(source_verification)
        source_values = dict(source_document.values)
        source_values["commit_sha"] = source_revision
        second_requirement = f"REQ-{source_task}-002"
        second_step = "ANS-1786234567890103"
        source_spec = (
            self.root
            / "openspec/changes"
            / source_change
            / "specs/change/spec.md"
        )
        source_spec.write_text(
            source_spec.read_text(encoding="utf-8")
            + f"\n### Requirement: {second_requirement} — Added later\n",
            encoding="utf-8",
        )
        source_tasks = self.root / "openspec/changes" / source_change / "tasks.md"
        source_tasks.write_text(
            source_tasks.read_text(encoding="utf-8")
            + f"- [x] {second_step} Verify later requirement @item:{source_task}\n",
            encoding="utf-8",
        )
        source_verification.write_text(
            taskctl.render_document(
                source_values,
                source_document.body.rstrip()
                + f"\n| {second_requirement} | {second_step} | Passed later. | passed |\n",
                order=tuple(source_values),
            ),
            encoding="utf-8",
        )
        for requirement in (f"REQ-{source_task}-001", second_requirement):
            mapping = {
                "source_task": source_task,
                "owner_task": owner_task,
                "requirement": requirement,
                "command": "make verify LIMIT=fixture",
                "category": "live",
                "source_revision": source_revision,
            }
            self.add_shared_evidence_mapping(source_verification, **mapping)
            self.add_shared_evidence_mapping(owner_verification, **mapping)

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "shared live mapping names unknown requirement at source revision",
        ):
            taskctl.load_state(self.root)

    def test_late_owner_mapping_cannot_retroactively_validate_transfer(self) -> None:
        source_task = "ANS-1786234567890101"
        owner_task = "OPS-1786234567890201"
        change = f"{source_task.casefold()}-change"
        source = self.add_active_spec_task(
            status="review",
            done=True,
            task_id=source_task,
            slug="source",
        )
        owner = self.add_active_spec_task(
            status="review",
            done=True,
            task_id=owner_task,
            slug="owner",
        )
        source_verification = (
            self.root / "openspec/changes" / change / "verification.md"
        )
        verification = taskctl.read_document(source_verification)
        values = dict(verification.values)
        values["local"] = "passed"
        values["local_evidence"] = "Source checks passed."
        values["live"] = "blocked"
        values["live_evidence"] = "External acceptance is unavailable."
        body = verification.body.replace(
            "| Pending | required |", "| Source passed. | passed |"
        )
        source_verification.write_text(
            taskctl.render_document(values, body, order=tuple(values)),
            encoding="utf-8",
        )
        self.write_board()
        base = self.commit_all("record blocked source evidence")

        active = self.root / "openspec/changes" / change
        archive = self.root / "openspec/changes/archive" / f"2026-08-09-{change}"
        active.rename(archive)
        source_verification = archive / "verification.md"
        verification = taskctl.read_document(source_verification)
        values = dict(verification.values)
        values["commit_sha"] = base
        values["live"] = "not_applicable"
        values["live_evidence"] = f"Transferred to {owner_task}."
        source_verification.write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        mapping = {
            "source_task": source_task,
            "owner_task": owner_task,
            "requirement": f"REQ-{source_task}-001",
            "command": "make verify LIMIT=fixture",
            "category": "live",
            "source_revision": base,
        }
        self.add_shared_evidence_mapping(source_verification, **mapping)
        self.commit_all("reclassify before owner accepts transfer")

        owner_document = taskctl.read_document(owner)
        owner_values = dict(owner_document.values)
        owner_values["related_tasks"] = [source_task]
        owner.write_text(
            taskctl.render_document(owner_values, owner_document.body),
            encoding="utf-8",
        )
        owner_verification = (
            self.root
            / "openspec/changes"
            / f"{owner_task.casefold()}-change"
            / "verification.md"
        )
        owner_document = taskctl.read_document(owner_verification)
        owner_values = dict(owner_document.values)
        owner_values["live"] = "blocked"
        owner_values["live_evidence"] = "Owned external acceptance is pending."
        owner_verification.write_text(
            taskctl.render_document(
                owner_values,
                owner_document.body,
                order=tuple(owner_values),
            ),
            encoding="utf-8",
        )
        self.add_shared_evidence_mapping(owner_verification, **mapping)
        (archive / ".taskctl-archive.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": source_task,
                    "change": change,
                    "outcome": "review",
                    "commit_sha": base,
                    "archived_at": "2026-08-09T00:00:00Z",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(
            taskctl.ContractError,
            "shared evidence owner lacks related task",
        ):
            taskctl.command_close_prepare(
                argparse.Namespace(
                    root=self.root,
                    query=source_task,
                    outcome="done",
                    reason="Late ownership mapping added.",
                    evidence="Source and owner records now match.",
                )
            )
        self.assertEqual("review", taskctl.read_document(source).values["status"])
        self.assertTrue(archive.is_dir())
        self.assertFalse((archive / ".taskctl-close.json").exists())

    def test_purge_preserves_incoming_related_task_as_historical_done(self) -> None:
        target = self.add_simple_task(status="review")
        self.add_simple_task(
            task_id="CIC-1786234567890003",
            related=["CIC-1786234567890001"],
        )
        self.write_board()
        base = self.commit_all("add related tasks")
        self.prepare_simple_terminal(target)
        self.commit_all("prepare terminal target")

        self.assertEqual(
            0,
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query="CIC-1786234567890001")
            ),
        )
        output = StringIO()
        with redirect_stdout(output):
            taskctl.command_graph(argparse.Namespace(root=self.root, json=True))
        precommit = json.loads(output.getvalue())
        historical = next(
            node for node in precommit["graph"] if node["id"] == "CIC-1786234567890001"
        )
        consumer = next(
            node for node in precommit["graph"] if node["id"] == "CIC-1786234567890003"
        )
        self.assertTrue(historical["historical"])
        self.assertEqual("done", historical["status"])
        self.assertEqual(["CIC-1786234567890001"], consumer["related_tasks"])

        self.write_board()
        deletion = self.commit_all("purge terminal target")
        taskctl.validate_repository(self.root, base=base, upstreams=False)
        output = StringIO()
        with redirect_stdout(output):
            taskctl.command_graph(argparse.Namespace(root=self.root, json=True))
        committed = json.loads(output.getvalue())
        historical = next(
            node for node in committed["graph"] if node["id"] == "CIC-1786234567890001"
        )
        self.assertEqual(deletion, historical["deletion_revision"])

    def test_related_purge_rejects_invalid_prospective_terminal_history(self) -> None:
        target = self.add_simple_task(status="doing")
        self.add_simple_task(
            task_id="CIC-1786234567890003",
            related=["CIC-1786234567890001"],
        )
        self.write_board()
        self.commit_all("add doing task with evidence owner")
        self.prepare_simple_terminal(target)
        self.write_board()
        self.commit_all("forge direct doing to done transition")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"

        with self.assertRaisesRegex(
            taskctl.ContractError, "invalid terminal transition doing -> done"
        ):
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query="CIC-1786234567890001")
            )
        self.assertTrue(target.is_file())
        self.assertTrue(work.is_file())
        self.assertTrue(work.with_suffix(".close.json").is_file())

    def test_purge_accepts_terminal_transition_before_review_policy_activation(self) -> None:
        self.write_project_config(committed_review_policy=0)
        target = self.add_simple_task(status="doing")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("add pre-policy doing task")
        self.prepare_simple_terminal(target)
        self.write_board()
        self.commit_all("publish pre-policy direct terminal state")
        self.write_project_config(committed_review_policy=1)
        trusted_base = self.commit_all("activate committed review policy")

        taskctl.command_close_purge(
            argparse.Namespace(
                root=self.root,
                query="CIC-1786234567890001",
                trusted_base=trusted_base,
            )
        )
        self.write_board()
        self.commit_all("purge pre-policy terminal task")

        taskctl.validate_deleted_history(self.root, trusted_base)

    def test_purge_rejects_invalid_done_source_before_review_policy_activation(self) -> None:
        self.write_project_config(committed_review_policy=0)
        target = self.add_simple_task(status="todo")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        base = self.commit_all("add pre-policy todo task")
        self.prepare_simple_terminal(target)
        self.write_board()
        self.commit_all("forge pre-policy todo to done transition")
        self.write_project_config(committed_review_policy=1)
        self.commit_all("activate committed review policy")

        with self.assertRaisesRegex(
            taskctl.ContractError, "invalid terminal transition todo -> done"
        ):
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query="CIC-1786234567890001")
            )

        self.purge_simple_task(target)
        self.write_board()
        self.commit_all("purge malformed pre-policy task")
        with self.assertRaisesRegex(
            taskctl.ContractError, "invalid terminal transition todo -> done"
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_purge_rejects_terminal_transition_after_review_policy_downgrade(self) -> None:
        target = self.add_simple_task(status="doing")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("add task after review policy activation")
        self.write_project_config(committed_review_policy=0)
        self.prepare_simple_terminal(target)
        self.write_board()
        self.commit_all("downgrade policy and bypass review")
        self.write_project_config(committed_review_policy=1)
        self.commit_all("restore review policy")

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "committed_review_policy cannot downgrade after activation",
        ):
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query="CIC-1786234567890001")
            )

    def test_deleted_history_rejects_policy_downgrade_without_terminal_candidates(
        self,
    ) -> None:
        self.add_simple_task()
        self.write_board()
        base = self.commit_all("add active task under review policy")
        self.write_project_config(committed_review_policy=0)
        self.commit_all("downgrade policy without terminal changes")

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "committed_review_policy cannot downgrade after activation",
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_purge_rejects_dirty_terminal_artifacts_with_rewritten_receipt(self) -> None:
        target = self.add_simple_task(status="review")
        self.write_board()
        self.commit_all("add reviewed task")
        self.prepare_simple_terminal(target)
        self.write_board()
        self.commit_all("commit terminal task")

        document = taskctl.read_document(target)
        target.write_text(
            target.read_text(encoding="utf-8") + "\nUncommitted issue change.\n",
            encoding="utf-8",
        )
        work = self.root / "docs/tasks/work" / f"{document.task_id}.md"
        work.write_text(
            work.read_text(encoding="utf-8") + "\nUncommitted execution change.\n",
            encoding="utf-8",
        )
        dirty_document = taskctl.read_document(target)
        taskctl.write_lifecycle_receipt(
            self.root,
            dirty_document,
            work,
            "close",
            {
                "schema": 1,
                "task_id": dirty_document.task_id,
                "change": None,
                "outcome": "done",
                "issue_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
            },
        )
        receipt = work.with_suffix(".close.json")

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "working terminal artifacts differ from HEAD",
        ):
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query=document.task_id)
            )

        self.assertTrue(target.is_file())
        self.assertTrue(work.is_file())
        self.assertTrue(receipt.is_file())

    def test_purge_rejects_dirty_archived_terminal_artifacts(self) -> None:
        target = self.add_archived_spec_task(receipt=True)
        self.write_board()
        self.commit_all("add archived reviewed task")
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query="ANS-1786234567890101",
                outcome="done",
                reason="All acceptance passed.",
                evidence="Archived fixture evidence passed.",
            )
        )
        self.write_board()
        self.commit_all("commit archived terminal task")

        document = taskctl.read_document(target)
        execution = taskctl.expected_execution_path(self.root, document)
        terminal_paths = (
            target,
            execution,
            execution.parent / ".taskctl-close.json",
            execution.parent / ".taskctl-archive.json",
            execution.parent / "verification.md",
        )
        for dirty_path in terminal_paths:
            with self.subTest(path=dirty_path.name):
                original = dirty_path.read_bytes()
                try:
                    dirty_path.write_bytes(original + b"\n")
                    with self.assertRaisesRegex(
                        taskctl.ContractError,
                        "close receipt content hashes do not match terminal state|"
                        "working terminal artifacts differ from HEAD",
                    ):
                        taskctl.command_close_purge(
                            argparse.Namespace(root=self.root, query=document.task_id)
                        )
                    self.assertTrue(all(path.is_file() for path in terminal_paths))
                finally:
                    dirty_path.write_bytes(original)

    def test_validate_command_accepts_symbolic_base_for_purged_spec_task(self) -> None:
        self.add_archived_spec_task(receipt=True)
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        base = self.commit_all("add archived reviewed task")
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query="ANS-1786234567890101",
                outcome="done",
                reason="All acceptance passed.",
                evidence="Archived fixture evidence passed.",
            )
        )
        self.write_board()
        self.commit_all("commit archived terminal task")
        taskctl.command_close_purge(
            argparse.Namespace(root=self.root, query="ANS-1786234567890101")
        )
        self.write_board()
        self.commit_all("purge archived terminal task")
        self.git("branch", "validation-base", base)

        output = StringIO()
        with redirect_stdout(output):
            result = taskctl.command_validate(
                argparse.Namespace(
                    root=self.root,
                    base="validation-base",
                    json=False,
                    skip_upstreams=True,
                )
            )

        self.assertEqual(0, result)
        self.assertIn("Task contracts valid", output.getvalue())

    def test_graph_reuses_one_terminal_history_index_for_multiple_related_tasks(
        self,
    ) -> None:
        first_id = "CIC-1786234567890001"
        second_id = "CIC-1786234567890010"
        first = self.add_simple_task(task_id=first_id, status="review")
        second = self.add_simple_task(task_id=second_id, status="review")
        self.add_simple_task(
            task_id="CIC-1786234567890020",
            related=[first_id, second_id],
        )
        self.write_board()
        self.commit_all("add two related source tasks")
        self.prepare_simple_terminal(first)
        self.prepare_simple_terminal(second)
        self.commit_all("prepare both terminal sources")
        taskctl.command_close_purge(argparse.Namespace(root=self.root, query=first_id))
        taskctl.command_close_purge(argparse.Namespace(root=self.root, query=second_id))
        self.write_board()
        self.commit_all("purge both terminal sources")

        original = taskctl.run_command
        history_walks = 0

        def tracked(command, *, root, capture=True):
            nonlocal history_walks
            if tuple(command[:5]) == (
                "git",
                "rev-list",
                "--first-parent",
                "--reverse",
                "--ancestry-path",
            ):
                history_walks += 1
            return original(command, root=root, capture=capture)

        with mock.patch.object(taskctl, "run_command", side_effect=tracked):
            taskctl.command_graph(argparse.Namespace(root=self.root, json=True))

        self.assertEqual(1, history_walks)

    def test_missing_local_related_task_fails_closed(self) -> None:
        self.add_simple_task()
        self.write_board()
        self.commit_all("add history anchor")
        self.add_simple_task(
            task_id="CIC-1786234567890003",
            related=["CIC-1786234567890999"],
        )

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "missing or incomplete related task.*CIC-1786234567890999",
        ):
            taskctl.load_state(self.root)

    def test_partial_manual_purge_cannot_resolve_related_task(self) -> None:
        target = self.add_simple_task(status="review")
        self.add_simple_task(
            task_id="CIC-1786234567890003",
            related=["CIC-1786234567890001"],
        )
        self.write_board()
        self.commit_all("add related tasks")
        self.prepare_simple_terminal(target)
        self.commit_all("prepare terminal target")
        target.unlink()
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "missing or incomplete related task.*CIC-1786234567890001",
        ):
            taskctl.load_state(self.root)
        self.assertTrue(work.is_file())
        self.assertTrue(work.with_suffix(".close.json").is_file())

    def test_dropped_target_with_incoming_related_task_cannot_be_purged(self) -> None:
        target = self.add_simple_task(status="review")
        self.add_simple_task(
            task_id="CIC-1786234567890003",
            related=["CIC-1786234567890001"],
        )
        self.write_board()
        self.commit_all("add related tasks")
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query="CIC-1786234567890001",
                outcome="dropped",
                reason="Capability cancelled.",
                evidence="Cancellation decision recorded.",
            )
        )
        self.commit_all("prepare dropped target")
        before = target.read_bytes()

        with self.assertRaisesRegex(taskctl.ContractError, "incoming reference"):
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query="CIC-1786234567890001")
            )
        self.assertEqual(before, target.read_bytes())

    def test_incoming_blocker_still_prevents_done_task_purge(self) -> None:
        target = self.add_simple_task(status="review")
        self.add_simple_task(
            task_id="CIC-1786234567890003",
            blockers=["CIC-1786234567890001"],
        )
        self.write_board()
        self.commit_all("add blocked task")
        self.prepare_simple_terminal(target)
        self.commit_all("prepare terminal blocker")

        with self.assertRaisesRegex(taskctl.ContractError, "incoming reference"):
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query="CIC-1786234567890001")
            )

    def test_incoming_parent_still_prevents_done_task_purge(self) -> None:
        self.add_archived_spec_task(
            receipt=True,
            task_id="EPC-1786234567890101",
            kind="epic",
            area="epic",
        )
        self.add_simple_task(
            task_id="CIC-1786234567890003",
            parent="EPC-1786234567890101",
        )
        self.write_board()
        self.commit_all("add parent and child")
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query="EPC-1786234567890101",
                outcome="done",
                reason="Verified.",
                evidence="Archived fixture evidence passed.",
            )
        )
        self.commit_all("prepare terminal parent")

        with self.assertRaisesRegex(taskctl.ContractError, "incoming reference"):
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query="EPC-1786234567890101")
            )

    def test_latest_reintroduced_incarnation_repairs_published_invalid_transition(self) -> None:
        path = self.add_simple_task(status="doing")
        self.write_board()
        base = self.commit_all("add doing task")
        self.prepare_simple_terminal(path)
        self.commit_all("publish invalid direct terminal state")
        self.purge_simple_task(path)
        self.commit_all("publish invalid purge")

        path = self.add_simple_task(status="review")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        work.write_text(work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"), encoding="utf-8")
        self.commit_all("reintroduce committed review state")
        self.prepare_simple_terminal(path)
        self.commit_all("record repaired terminal state")
        self.purge_simple_task(path)
        self.commit_all("purge repaired task")

        taskctl.validate_deleted_history(self.root, base)

    def test_deleted_history_validates_multiple_purged_tasks(self) -> None:
        first = self.add_simple_task(
            task_id="CIC-1786234567890001",
            status="review",
        )
        second = self.add_simple_task(
            task_id="CIC-1786234567890003",
            status="review",
        )
        self.add_simple_task(task_id="CIC-1786234567890005")
        self.write_board()
        base = self.commit_all("add two reviewed tasks")
        for task in (first, second):
            self.prepare_simple_terminal(task)
        self.write_board()
        self.commit_all("complete two reviewed tasks")
        for task in (first, second):
            self.purge_simple_task(task)
        self.write_board()
        self.commit_all("purge two completed tasks")

        taskctl.validate_deleted_history(self.root, base)

    def test_reintroduced_task_cannot_skip_committed_review_state(self) -> None:
        path = self.add_simple_task(status="doing")
        self.write_board()
        base = self.commit_all("add doing task")
        self.prepare_simple_terminal(path)
        self.commit_all("publish invalid direct terminal state")
        self.purge_simple_task(path)
        self.commit_all("publish invalid purge")

        path = self.add_simple_task(status="review")
        self.prepare_simple_terminal(path)
        self.commit_all("reintroduce task directly as done")
        self.purge_simple_task(path)
        self.commit_all("purge unrepaired task")

        with self.assertRaisesRegex(taskctl.ContractError, "invalid terminal transition missing -> done"):
            taskctl.validate_deleted_history(self.root, base)

    def test_federation_history_uses_latest_reintroduced_incarnation(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        self.commit_all("add first incarnation")
        self.prepare_simple_terminal(path)
        self.commit_all("complete first incarnation")
        self.purge_simple_task(path)
        self.commit_all("purge first incarnation")

        path = self.add_simple_task(status="review")
        self.commit_all("add second incarnation")
        document = taskctl.read_document(path)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Forged.",
                "evidence_summary": "Second incarnation stayed open.",
            }
        )
        path.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.root / "docs/tasks/work/CIC-1786234567890001.md"
        work.with_suffix(".close.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": "CIC-1786234567890001",
                    "change": None,
                    "outcome": "done",
                    "issue_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
                }
            )
            + "\n",
            encoding="utf-8",
        )
        self.commit_all("forge second terminal state")
        self.purge_simple_task(path)
        self.commit_all("purge second incarnation")

        with self.assertRaisesRegex(taskctl.ContractError, "terminal commit contains open execution steps"):
            taskctl.resolve_terminal_task(
                self.root,
                "CIC-1786234567890001",
                taskctl.load_project_config(self.root),
            )

    def test_terminal_history_ignores_stale_merged_side_branch_snapshot(self) -> None:
        path = self.add_simple_task(status="review")
        self.write_board()
        base = self.commit_all("add active task")
        integration_branch = self.git("branch", "--show-current")
        self.git("branch", "stale-side")

        self.prepare_simple_terminal(path)
        self.commit_all("complete task on integration branch")
        self.purge_simple_task(path)
        self.commit_all("purge task on integration branch")

        self.git("switch", "stale-side")
        (self.root / "side.txt").write_text("unrelated side work\n", encoding="utf-8")
        self.commit_all("finish stale side work")
        self.git("switch", integration_branch)
        self.git("merge", "--no-ff", "stale-side", "-m", "merge stale side work")

        resolved = taskctl.resolve_terminal_task(
            self.root,
            "CIC-1786234567890001",
            taskctl.load_project_config(self.root),
        )

        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual("done", resolved["status"])
        taskctl.validate_deleted_history(self.root, base)

    def test_terminal_history_resolves_lifecycle_completed_in_merged_lane(self) -> None:
        source_task = "CIC-1786234567890001"
        owner_task = "CIC-1786234567890003"
        owner = self.add_simple_task(task_id=owner_task)
        self.write_board()
        base = self.commit_all("bootstrap evidence owner")
        integration_branch = self.git("branch", "--show-current")

        self.git("switch", "-c", "completed-lifecycle")
        source = self.add_simple_task(task_id=source_task, status="review")
        owner_document = taskctl.read_document(owner)
        owner_values = dict(owner_document.values)
        owner_values["related_tasks"] = [source_task]
        owner.write_text(
            taskctl.render_document(owner_values, owner_document.body),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("add source with evidence owner")
        self.prepare_simple_terminal(source)
        self.write_board()
        terminal = self.commit_all("complete source in lane")
        taskctl.command_close_purge(
            argparse.Namespace(root=self.root, query=source_task)
        )
        self.write_board()
        deletion = self.commit_all("purge source in lane")

        self.git("switch", integration_branch)
        self.git(
            "merge",
            "--no-ff",
            "completed-lifecycle",
            "-m",
            "merge completed lifecycle",
        )

        taskctl.load_state(self.root)
        output = StringIO()
        with redirect_stdout(output):
            taskctl.command_graph(argparse.Namespace(root=self.root, json=True))
        graph = json.loads(output.getvalue())["graph"]
        historical = next(node for node in graph if node["id"] == source_task)
        self.assertEqual(terminal, historical["terminal_revision"])
        self.assertEqual(deletion, historical["deletion_revision"])
        taskctl.validate_deleted_history(self.root, base)

    def test_merge_lane_can_complete_task_active_on_first_parent(self) -> None:
        source_task = "CIC-1786234567890001"
        owner_task = "CIC-1786234567890003"
        source = self.add_simple_task(task_id=source_task, status="review")
        self.add_simple_task(task_id=owner_task, related=[source_task])
        self.write_board()
        base = self.commit_all("add active source and evidence owner")
        integration_branch = self.git("branch", "--show-current")

        self.git("switch", "-c", "complete-active-source")
        self.prepare_simple_terminal(source)
        self.write_board()
        terminal = self.commit_all("complete active source in lane")
        taskctl.command_close_purge(
            argparse.Namespace(root=self.root, query=source_task)
        )
        self.write_board()
        deletion = self.commit_all("purge active source in lane")

        self.git("switch", integration_branch)
        self.git(
            "merge",
            "--no-ff",
            "complete-active-source",
            "-m",
            "merge active source lifecycle",
        )

        taskctl.load_state(self.root)
        resolved = taskctl.resolve_terminal_task(
            self.root,
            source_task,
            taskctl.load_project_config(self.root),
        )
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(terminal, resolved["terminal_revision"])
        self.assertEqual(deletion, resolved["deletion_revision"])
        taskctl.validate_deleted_history(self.root, base)

    def test_deleted_history_after_base_is_merged_into_completed_branch(self) -> None:
        for valid in (True, False):
            with self.subTest(valid=valid):
                fixture = TaskctlHistoryTest()
                fixture.setUp()
                try:
                    source = fixture.add_simple_task(status="review" if valid else "doing")
                    fixture.add_simple_task(task_id="CIC-1786234567890003")
                    fixture.write_board()
                    fixture.commit_all("add active source")
                    integration = fixture.git("branch", "--show-current")
                    fixture.git("switch", "-c", "completed-lifecycle")
                    fixture.prepare_simple_terminal(source)
                    fixture.write_board()
                    terminal = fixture.commit_all("complete source")
                    fixture.purge_simple_task(source)
                    fixture.write_board()
                    deletion = fixture.commit_all("purge source")
                    fixture.git("switch", integration)
                    (fixture.root / "unrelated.txt").write_text("base advances\n")
                    base = fixture.commit_all("advance base")
                    fixture.git("switch", "completed-lifecycle")
                    fixture.git("merge", integration, "-m", "update branch from base")
                    if valid:
                        taskctl.validate_deleted_history(fixture.root, base)
                    else:
                        with self.assertRaisesRegex(
                            taskctl.ContractError, "invalid terminal transition doing -> done"
                        ):
                            taskctl.validate_deleted_history(fixture.root, base)
                    fixture.git("switch", integration)
                    fixture.git("merge", "--no-ff", "completed-lifecycle", "-m", "PR merge")
                    if valid:
                        taskctl.validate_deleted_history(fixture.root, base)
                        resolved = taskctl.resolve_terminal_task(
                            fixture.root, "CIC-1786234567890001",
                            taskctl.load_project_config(fixture.root),
                        )
                        self.assertIsNotNone(resolved)
                        self.assertEqual(terminal, resolved["terminal_revision"])
                        self.assertEqual(deletion, resolved["deletion_revision"])
                    else:
                        with self.assertRaisesRegex(
                            taskctl.ContractError, "invalid terminal transition doing -> done"
                        ):
                            taskctl.validate_deleted_history(fixture.root, base)
                finally:
                    fixture.tearDown()

    def test_base_purge_import_is_not_a_new_feature_deletion(self) -> None:
        source = self.add_simple_task(status="review")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("add source before divergence")
        integration = self.git("branch", "--show-current")
        self.git("branch", "feature")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete source in base")
        self.purge_simple_task(source)
        self.write_board()
        base = self.commit_all("purge source in base")
        self.git("switch", "feature")
        (self.root / "feature.txt").write_text("unrelated feature\n")
        self.commit_all("implement unrelated feature")
        self.git("merge", integration, "-m", "import base purge")
        taskctl.validate_deleted_history(self.root, base)
        self.git("switch", integration)
        self.git("merge", "--no-ff", "feature", "-m", "PR merge")
        taskctl.validate_deleted_history(self.root, base)

    def test_base_purge_import_after_earlier_task_creation_merge(self) -> None:
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("bootstrap owner before source exists")
        integration = self.git("branch", "--show-current")
        self.git("branch", "feature")
        source = self.add_simple_task(status="review")
        self.write_board()
        self.commit_all("introduce source on base")
        self.git("switch", "feature")
        (self.root / "feature.txt").write_text("unrelated feature\n")
        self.commit_all("implement unrelated feature")
        self.git("merge", integration, "-m", "import active source")
        self.git("switch", integration)
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete source in base")
        self.purge_simple_task(source)
        self.write_board()
        base = self.commit_all("purge source in base")
        self.git("switch", "feature")
        self.git("merge", integration, "-m", "import base purge")
        taskctl.validate_deleted_history(self.root, base)
        self.git("switch", integration)
        self.git("merge", "--no-ff", "feature", "-m", "PR merge")
        taskctl.validate_deleted_history(self.root, base)

    def test_base_lifecycle_import_through_feature_parent(self) -> None:
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("bootstrap owner before source exists")
        integration = self.git("branch", "--show-current")
        self.git("branch", "carrier")
        self.git("branch", "combined")
        source = self.add_simple_task(status="review")
        self.write_board()
        self.commit_all("introduce source on base")
        self.git("switch", "carrier")
        (self.root / "carrier.txt").write_text("unrelated carrier feature\n")
        self.commit_all("implement carrier feature")
        self.git("merge", integration, "-m", "import active source")
        self.git("switch", "combined")
        (self.root / "combined.txt").write_text("unrelated combined feature\n")
        self.commit_all("implement combined feature")
        self.git("merge", "carrier", "-m", "import active source indirectly")
        self.git("switch", integration)
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete source in base")
        self.purge_simple_task(source)
        self.write_board()
        base = self.commit_all("purge source in base")
        self.git("switch", "carrier")
        self.git("merge", integration, "-m", "import base purge")
        self.git("switch", "combined")
        self.git("merge", "carrier", "-m", "import purge indirectly")
        taskctl.validate_deleted_history(self.root, base)
        self.git("switch", integration)
        self.git("merge", "--no-ff", "combined", "-m", "PR merge")
        taskctl.validate_deleted_history(self.root, base)

    def test_indirect_purge_import_cannot_hide_carrier_lifecycle_edit(self) -> None:
        source = self.add_simple_task(status="review")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("add active source")
        integration = self.git("branch", "--show-current")
        self.git("branch", "carrier")
        self.git("branch", "combined")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete source in base")
        self.purge_simple_task(source)
        self.write_board()
        base = self.commit_all("purge source in base")
        self.git("switch", "carrier")
        source.write_text(source.read_text().replace("status: review", "status: doing"))
        self.write_board()
        self.commit_all("independent lifecycle edit")
        merge = subprocess.run(
            ["git", "merge", "--no-commit", integration], cwd=self.root,
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(1, merge.returncode, merge.stdout + merge.stderr)
        source.unlink()
        self.write_board()
        self.commit_all("resolve carrier to exact base purge")
        self.git("switch", "combined")
        self.git("merge", "--no-ff", "carrier", "-m", "import carrier purge")
        index = taskctl.build_terminal_history_index(
            self.root, taskctl.load_project_config(self.root),
        )
        self.assertTrue(taskctl.task_lifecycle_changed_outside_base(
            self.root, base, "CIC-1786234567890001", dict(index.by_revision),
        ))
        with self.assertRaises(taskctl.ContractError):
            taskctl.validate_deleted_history(self.root, base)

    def test_exact_stale_snapshot_import_after_base_purge_is_audited(self) -> None:
        source = self.add_simple_task(status="review")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        active = self.commit_all("add active source")
        relative = source.relative_to(self.root)
        execution = Path("docs/tasks/work/CIC-1786234567890001.md")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete source in base")
        self.purge_simple_task(source)
        self.write_board()
        base = self.commit_all("purge source in base")
        for path in (relative, execution):
            (self.root / path).write_bytes(subprocess.check_output(
                ["git", "show", f"{active}:{path.as_posix()}"], cwd=self.root,
            ))
        self.write_board()
        self.git("add", ".")
        tree = self.git("write-tree")
        merge = self.git(
            "commit-tree", tree, "-p", base, "-p", active,
            "-m", "restore exact stale source in synthetic merge",
        )
        self.git("update-ref", "HEAD", merge, base)
        index = taskctl.build_terminal_history_index(
            self.root, taskctl.load_project_config(self.root),
        )
        self.assertTrue(taskctl.task_lifecycle_changed_outside_base(
            self.root, base, "CIC-1786234567890001", dict(index.by_revision),
        ))
        source.unlink()
        (self.root / execution).unlink()
        self.write_board()
        self.commit_all("purge resurrected source without closing")
        with self.assertRaisesRegex(
            taskctl.ContractError, "without a preceding committed terminal",
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_base_purge_cannot_hide_a_new_invalid_incarnation(self) -> None:
        source = self.add_simple_task(status="review")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("add original source")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete original source")
        self.purge_simple_task(source)
        self.write_board()
        base = self.commit_all("purge original source")
        source = self.add_simple_task(status="doing")
        self.write_board()
        self.commit_all("reintroduce source without review")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("invalid direct completion")
        self.purge_simple_task(source)
        self.write_board()
        self.commit_all("purge invalid incarnation")
        with self.assertRaisesRegex(
            taskctl.ContractError, "invalid terminal transition doing -> done"
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_merge_only_resurrection_after_base_purge_is_audited(self) -> None:
        source = self.add_simple_task(status="review")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("add original source")
        integration = self.git("branch", "--show-current")
        self.git("branch", "stale-source")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete source in base")
        self.purge_simple_task(source)
        self.write_board()
        base = self.commit_all("purge source in base")
        self.git("switch", "stale-source")
        (self.root / "stale.txt").write_text("unrelated stale branch\n")
        self.commit_all("advance stale branch")
        self.git("switch", integration)
        self.git("merge", "--no-commit", "--no-ff", "stale-source")
        source = self.add_simple_task(status="doing")
        self.write_board()
        self.commit_all("reintroduce source only in merge resolution")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("invalid merge incarnation completion")
        self.purge_simple_task(source)
        self.write_board()
        self.commit_all("purge invalid merge incarnation")
        with self.assertRaisesRegex(
            taskctl.ContractError, "invalid terminal transition doing -> done"
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_merge_parent_that_never_owned_task_cannot_excuse_deletion(self) -> None:
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        base = self.commit_all("bootstrap owner")
        integration = self.git("branch", "--show-current")
        self.git("switch", "-c", "unrelated-side")
        (self.root / "unrelated.txt").write_text("unrelated change\n")
        self.commit_all("unrelated side work")
        self.git("switch", integration)
        source = self.add_simple_task(status="doing")
        self.write_board()
        self.commit_all("add new task")
        self.git("merge", "--no-ff", "--no-commit", "unrelated-side")
        source.unlink()
        (self.root / "docs/tasks/work/CIC-1786234567890001.md").unlink()
        self.write_board()
        self.commit_all("improperly delete task during merge")
        with self.assertRaisesRegex(
            taskctl.ContractError, "without a preceding committed terminal"
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_old_base_purge_cannot_excuse_deleting_reintroduced_task(self) -> None:
        source = self.add_simple_task(status="review")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        self.commit_all("add original source")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete original source")
        self.purge_simple_task(source)
        self.write_board()
        base = self.commit_all("purge original source")
        integration = self.git("branch", "--show-current")
        self.git("switch", "-c", "unrelated-side")
        (self.root / "unrelated.txt").write_text("unrelated change\n")
        self.commit_all("unrelated work after old purge")
        self.git("switch", integration)
        source = self.add_simple_task(status="doing")
        self.write_board()
        self.commit_all("reintroduce active source")
        self.git("merge", "--no-ff", "--no-commit", "unrelated-side")
        source.unlink()
        (self.root / "docs/tasks/work/CIC-1786234567890001.md").unlink()
        self.write_board()
        self.commit_all("improperly delete new incarnation during merge")
        with self.assertRaisesRegex(
            taskctl.ContractError, "without a preceding committed terminal"
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_terminal_history_rejects_ambiguous_completed_merged_lanes(self) -> None:
        source_task = "CIC-1786234567890001"
        owner_task = "CIC-1786234567890003"
        owner = self.add_simple_task(task_id=owner_task)
        self.write_board()
        self.commit_all("bootstrap evidence owner")
        integration_branch = self.git("branch", "--show-current")

        for branch in ("completed-one", "completed-two"):
            self.git("switch", "-c", branch, integration_branch)
            source = self.add_simple_task(task_id=source_task, status="review")
            self.write_board()
            self.commit_all(f"add source on {branch}")
            self.prepare_simple_terminal(source)
            self.write_board()
            self.commit_all(f"complete source on {branch}")
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query=source_task)
            )
            self.write_board()
            self.commit_all(f"purge source on {branch}")

        self.git("switch", integration_branch)
        for branch in ("completed-one", "completed-two"):
            self.git("merge", "--no-ff", branch, "-m", f"merge {branch}")
        owner_document = taskctl.read_document(owner)
        owner_values = dict(owner_document.values)
        owner_values["related_tasks"] = [source_task]
        owner.write_text(
            taskctl.render_document(owner_values, owner_document.body),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "ambiguous merged terminal history",
        ):
            taskctl.load_state(self.root)

    def test_valid_merged_lane_cannot_mask_invalid_first_parent_lifecycle(self) -> None:
        source_task = "CIC-1786234567890001"
        owner_task = "CIC-1786234567890003"
        owner = self.add_simple_task(task_id=owner_task)
        self.write_board()
        self.commit_all("bootstrap evidence owner")
        integration_branch = self.git("branch", "--show-current")

        self.git("switch", "-c", "valid-lifecycle")
        source = self.add_simple_task(task_id=source_task, status="review")
        owner_document = taskctl.read_document(owner)
        owner_values = dict(owner_document.values)
        owner_values["related_tasks"] = [source_task]
        owner.write_text(
            taskctl.render_document(owner_values, owner_document.body),
            encoding="utf-8",
        )
        self.write_board()
        self.commit_all("add source in valid lane")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete source in valid lane")
        taskctl.command_close_purge(
            argparse.Namespace(root=self.root, query=source_task)
        )
        self.write_board()
        self.commit_all("purge source in valid lane")

        self.git("switch", integration_branch)
        self.git("merge", "--no-ff", "valid-lifecycle", "-m", "merge valid lifecycle")
        source = self.add_simple_task(task_id=source_task, status="doing")
        self.write_board()
        self.commit_all("reintroduce source as doing")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("forge invalid first-parent terminal transition")
        self.purge_simple_task(source)
        self.commit_all("purge invalid first-parent lifecycle")

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "invalid terminal transition doing -> done",
        ):
            taskctl.load_state(self.root)

    def test_deleted_history_rejects_malformed_merged_lane(self) -> None:
        source_task = "CIC-1786234567890001"
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        base = self.commit_all("bootstrap portfolio")
        integration_branch = self.git("branch", "--show-current")

        self.git("switch", "-c", "malformed-lifecycle")
        source = self.add_simple_task(task_id=source_task, status="doing")
        self.write_board()
        self.commit_all("add doing source")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("forge direct doing to done transition")
        self.purge_simple_task(source)
        self.write_board()
        self.commit_all("purge malformed source")
        self.git("switch", integration_branch)
        self.git(
            "merge",
            "--no-ff",
            "malformed-lifecycle",
            "-m",
            "merge malformed lifecycle",
        )

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "invalid terminal transition doing -> done",
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_deleted_history_enforces_policy_for_stale_merged_lane(self) -> None:
        source_task = "CIC-1786234567890001"
        self.write_project_config(committed_review_policy=0)
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        base = self.commit_all("bootstrap pre-policy portfolio")
        integration_branch = self.git("branch", "--show-current")
        self.git("branch", "stale-pre-policy-lane")

        self.write_project_config(committed_review_policy=1)
        self.commit_all("activate review policy on integration branch")

        self.git("switch", "stale-pre-policy-lane")
        source = self.add_simple_task(task_id=source_task, status="doing")
        self.write_board()
        self.commit_all("add doing source on stale lane")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("forge direct terminal transition on stale lane")
        self.purge_simple_task(source)
        self.write_board()
        self.commit_all("purge malformed stale-lane source")

        self.git("switch", integration_branch)
        self.git(
            "merge",
            "--no-ff",
            "stale-pre-policy-lane",
            "-m",
            "merge stale pre-policy lane after activation",
        )

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "invalid terminal transition doing -> done",
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_deleted_history_rejects_branch_local_late_policy_activation(self) -> None:
        source_task = "CIC-1786234567890001"
        self.write_project_config(committed_review_policy=0)
        source = self.add_simple_task(task_id=source_task, status="doing")
        self.add_simple_task(task_id="CIC-1786234567890003")
        self.write_board()
        base = self.commit_all("bootstrap unversioned portfolio")

        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("forge direct terminal transition")
        self.write_project_config(committed_review_policy=1)
        self.commit_all("activate review policy after forged transition")
        with self.assertRaisesRegex(
            taskctl.ContractError,
            "invalid terminal transition doing -> done",
        ):
            taskctl.command_close_purge(
                argparse.Namespace(root=self.root, query=source_task)
            )
        self.purge_simple_task(source)
        self.write_board()
        self.commit_all("purge forged terminal history")

        with self.assertRaisesRegex(
            taskctl.ContractError,
            "invalid terminal transition doing -> done",
        ):
            taskctl.validate_deleted_history(self.root, base)

    def archived_drop_with_links(self):
        issue = self.add_active_spec_task(status="review", done=False)
        change = "ans-1786234567890101-change"
        document = taskctl.read_document(issue)
        body = (
            document.body
            + f"\n[Proposal](../../../openspec/changes/{change}/proposal.md)\n[Other](../work/retained.md)\n"
        )
        issue.write_text(
            taskctl.render_document(document.values, body), encoding="utf-8"
        )
        self.write_board()
        self.commit_all("add linked scope")
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query="ANS-1786234567890101",
                outcome="dropped",
                reason="Owner selected a local successor.",
                evidence="Local successor remains open.",
            )
        )
        source = self.commit_all("commit superseded scope and receipts")
        archive = self.root / "openspec/changes/archive" / ("2026-08-09-" + change)
        (self.root / "openspec/changes" / change).rename(archive)
        verification = taskctl.read_document(archive / "verification.md")
        values = dict(verification.values)
        values["commit_sha"] = source
        (archive / "verification.md").write_text(
            taskctl.render_document(values, verification.body, order=tuple(values)),
            encoding="utf-8",
        )
        (archive / ".taskctl-archive.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "task_id": "ANS-1786234567890101",
                    "change": change,
                    "outcome": "dropped",
                    "commit_sha": source,
                    "archived_at": "2026-08-09T00:00:00Z",
                }
            )
            + "\n"
        )
        return issue, archive, argparse.Namespace(root=self.root, change=change)

    def test_archive_links_refresh_owned_record_and_close_binding_idempotently(self):
        issue, archive, args = self.archived_drop_with_links()
        before = taskctl.read_document(issue).values
        receipt = json.loads((archive / ".taskctl-close.json").read_text())
        archive_receipt = (archive / ".taskctl-archive.json").read_bytes()
        self.assertEqual(0, taskctl.command_openspec_archive(args))
        self.assertIn(
            "../../../openspec/changes/archive/2026-08-09-"
            + args.change
            + "/proposal.md",
            issue.read_text(),
        )
        self.assertIn("[Other](../work/retained.md)", issue.read_text())
        self.assertEqual(before, taskctl.read_document(issue).values)
        documents, _ = taskctl.load_state(self.root)
        updated = taskctl.read_lifecycle_receipt(
            self.root, documents[0], archive / "tasks.md", "close"
        )
        self.assertEqual(receipt, updated)
        accepted = issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes()
        self.assertEqual(0, taskctl.command_openspec_archive(args))
        self.assertEqual(
            accepted,
            (issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes()),
        )
        self.assertEqual(
            archive_receipt, (archive / ".taskctl-archive.json").read_bytes()
        )

    def test_archive_links_refuse_unbound_terminal_edit(self):
        issue, archive, args = self.archived_drop_with_links()
        taskctl.command_openspec_archive(args)
        issue.write_text(issue.read_text() + "Unbound edit.\n")
        before = issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes()
        with self.assertRaisesRegex(taskctl.ContractError, "content hashes"):
            taskctl.command_openspec_archive(args)
        self.assertEqual(
            before, (issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes())
        )

    def test_archive_links_refuse_unbound_newline_conversion(self):
        issue, archive, args = self.archived_drop_with_links()
        taskctl.command_openspec_archive(args)
        issue.write_bytes(issue.read_bytes().replace(b"\n", b"\r\n"))
        with self.assertRaisesRegex(taskctl.ContractError, "content hashes"):
            taskctl.command_openspec_archive(args)

    def test_archive_links_refuse_unreachable_archive_source(self):
        issue, archive, args = self.archived_drop_with_links()
        p = archive / ".taskctl-archive.json"
        value = json.loads(p.read_text())
        value["commit_sha"] = "f" * 40
        p.write_text(json.dumps(value) + "\n")
        before = issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes()
        with self.assertRaisesRegex(taskctl.ContractError, "source revision"):
            taskctl.command_openspec_archive(args)
        self.assertEqual(
            before, (issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes())
        )

    def test_archive_links_refuse_reachable_source_from_before_terminal_state(self):
        issue, archive, args = self.archived_drop_with_links()
        path = archive / ".taskctl-archive.json"
        value = json.loads(path.read_text())
        value["commit_sha"] = self.git("rev-parse", "HEAD~1")
        path.write_text(json.dumps(value) + "\n")
        before = issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes()
        with self.assertRaisesRegex(taskctl.ContractError, "source does not match"):
            taskctl.command_openspec_archive(args)
        self.assertEqual(
            before, (issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes())
        )

    def test_archive_links_restore_record_if_document_write_fails(self):
        issue, archive, args = self.archived_drop_with_links()
        before = issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes()
        write = Path.write_text

        def fail_owned_write(path, value, *a, **kw):
            if path == issue:
                path.write_bytes(b"partial owned write")
                raise OSError("owned write fault")
            return write(path, value, *a, **kw)

        with mock.patch.object(Path, "write_text", fail_owned_write):
            with self.assertRaises(OSError):
                taskctl.command_openspec_archive(args)
        self.assertEqual(
            before, (issue.read_bytes(), (archive / ".taskctl-close.json").read_bytes())
        )

    def test_archive_links_preserve_valid_terminal_history_through_purge(self):
        issue, archive, args = self.archived_drop_with_links()
        base = self.git("rev-parse", "HEAD~1")
        self.add_simple_task()
        self.write_board()
        self.commit_all("retain independent task and archive before link projection")
        taskctl.command_openspec_archive(args)
        self.write_board()
        self.commit_all("commit archive and projected links")
        taskctl.command_close_purge(
            argparse.Namespace(
                root=self.root, query="ANS-1786234567890101", trusted_base=None
            )
        )
        self.write_board()
        self.commit_all("purge archived terminal record")
        taskctl.validate_deleted_history(self.root, base)

    def test_dropped_openspec_change_archives_without_syncing_normative_specs(
        self,
    ) -> None:
        issue = self.add_active_spec_task(status="review", done=False)
        document = taskctl.read_document(issue)
        issue.write_text(
            taskctl.render_document(
                document.values,
                document.body
                + "\n[Proposal](../../../openspec/changes/ans-1786234567890101-change/proposal.md)\n",
            )
        )
        openspec = self.root / "tools/tasking/node_modules/.bin/openspec"
        openspec.parent.mkdir(parents=True)
        openspec.write_text(
            """#!/usr/bin/env python3
import pathlib
import shutil
import sys

root = pathlib.Path.cwd()
if len(sys.argv) > 2 and sys.argv[1] == "archive":
    if "--skip-specs" not in sys.argv:
        raise SystemExit("dropped archive must use --skip-specs")
    change = sys.argv[2]
    source = root / "openspec/changes" / change
    target = root / "openspec/changes/archive" / f"2026-08-09-{change}"
    shutil.move(source, target)
print("{}")
""",
            encoding="utf-8",
        )
        openspec.chmod(0o755)
        self.write_board()
        base = self.commit_all("add active change")
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query="ANS-1786234567890101",
                outcome="dropped",
                reason="Owner cancelled the capability.",
                evidence="Cancellation decision recorded.",
            )
        )
        self.commit_all("prepare dropped state")

        result = taskctl.command_openspec_archive(
            argparse.Namespace(
                root=self.root,
                change="ans-1786234567890101-change",
            )
        )
        documents, steps = taskctl.load_state(self.root)
        archive = (
            self.root
            / "openspec/changes/archive/2026-08-09-ans-1786234567890101-change"
        )

        self.assertEqual(0, result)
        self.assertEqual("dropped", documents[0].values["status"])
        self.assertEqual([], steps)
        self.assertTrue((archive / ".taskctl-archive.json").is_file())
        self.assertFalse((self.root / "openspec/specs/change/spec.md").exists())
        self.assertIn(
            "../../../openspec/changes/archive/2026-08-09-ans-1786234567890101-change/proposal.md",
            issue.read_text(),
        )
        (archive / ".taskctl-archive.json").write_text("{}\n", encoding="utf-8")
        (self.root / "docs/tasks/issues/change-ansible.md").unlink()
        self.commit_all("forge archive and delete task")

        with self.assertRaisesRegex(
            taskctl.ContractError, "invalid OpenSpec archive receipt"
        ):
            taskctl.validate_deleted_history(self.root, base)

    def test_historical_openspec_requires_resolved_requirement_evidence(self) -> None:
        source_task = "ANS-1786234567890101"
        source = self.add_archived_spec_task(receipt=True, task_id=source_task)
        owner = self.add_simple_task(
            task_id="CIC-1786234567890201",
            related=[source_task],
        )
        self.write_board()
        base = self.commit_all("add archived source and evidence owner")
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query=source_task,
                outcome="done",
                reason="All acceptance passed.",
                evidence="Archived fixture evidence passed.",
            )
        )
        self.write_board()
        verification = next(
            (self.root / "openspec/changes/archive").glob(
                f"*-{source_task.casefold()}-change/verification.md"
            )
        )
        verification.write_text(
            "\n".join(
                line
                for line in verification.read_text(encoding="utf-8").splitlines()
                if not line.startswith(f"| REQ-{source_task}-001 |")
            )
            + "\n",
            encoding="utf-8",
        )
        self.commit_all("publish malformed terminal requirement evidence")
        source.unlink()
        owner_document = taskctl.read_document(owner)
        owner_steps = taskctl.read_steps(
            taskctl.expected_execution_path(self.root, owner_document)
        )
        (self.root / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.root, [owner_document], owner_steps),
            encoding="utf-8",
        )
        self.commit_all("purge malformed OpenSpec source")

        for action in (
            lambda: taskctl.load_state(self.root),
            lambda: taskctl.validate_deleted_history(self.root, base),
        ):
            with self.subTest(action=action):
                with self.assertRaisesRegex(
                    taskctl.ContractError,
                    "requirement evidence mismatch",
                ):
                    action()

    def test_later_malformed_merged_incarnation_supersedes_valid_purge(self) -> None:
        source_task = "CIC-1786234567890001"
        source = self.add_simple_task(task_id=source_task, status="review")
        owner = self.add_simple_task(
            task_id="CIC-1786234567890003",
            related=[source_task],
        )
        self.write_board()
        base = self.commit_all("add first source incarnation")
        integration_branch = self.git("branch", "--show-current")
        self.git("branch", "malformed-reincarnation")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("complete first source incarnation")
        self.purge_simple_task(source)
        self.write_board()
        self.commit_all("purge first source incarnation")

        self.git("switch", "malformed-reincarnation")
        source = self.add_simple_task(task_id=source_task, status="doing")
        self.write_board()
        self.commit_all("reintroduce source as doing in merged lane")
        self.prepare_simple_terminal(source)
        self.write_board()
        self.commit_all("forge direct terminal transition in merged lane")
        self.purge_simple_task(source)
        owner_document = taskctl.read_document(owner)
        owner_steps = taskctl.read_steps(
            taskctl.expected_execution_path(self.root, owner_document)
        )
        (self.root / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.root, [owner_document], owner_steps),
            encoding="utf-8",
        )
        self.commit_all("purge malformed merged reincarnation")

        self.git("switch", integration_branch)
        self.git(
            "merge",
            "--no-ff",
            "malformed-reincarnation",
            "-m",
            "merge malformed reincarnation",
        )

        for action in (
            lambda: taskctl.load_state(self.root),
            lambda: taskctl.validate_deleted_history(self.root, base),
        ):
            with self.subTest(action=action):
                with self.assertRaisesRegex(
                    taskctl.ContractError,
                    "invalid terminal transition doing -> done",
                ):
                    action()


class TaskctlFederationTest(TaskctlFixture):
    def setUp(self) -> None:
        super().setUp()
        self.peer_temp = tempfile.TemporaryDirectory(prefix="ripdpi-taskctl-peer-")
        self.peer = Path(self.peer_temp.name)
        for relative in ("docs/tasks/issues", "docs/tasks/work", "openspec/changes/archive", "tools/tasking"):
            (self.peer / relative).mkdir(parents=True, exist_ok=True)
        self.write_config(self.root, "po4yka/ripdpi-vpn-deploy", ["po4yka/RIPDPI"])
        self.write_config(self.peer, "po4yka/RIPDPI", ["po4yka/ripdpi-vpn-deploy"])
        self.write_federation_contract(self.peer)
        # Exercise the actual peer-owned CLI and its native history validator.
        (self.peer / "scripts/tasks").mkdir(parents=True)
        (self.peer / "scripts/tasks/taskctl.py").write_bytes(Path(taskctl.__file__).read_bytes())
        entrypoint = self.peer / "taskctl"
        entrypoint.write_text("#!/bin/sh\nexec python3 scripts/tasks/taskctl.py \"$@\"\n")
        entrypoint.chmod(0o755)
        self.init_git(self.root)
        self.init_git(self.peer)

    def tearDown(self) -> None:
        self.peer_temp.cleanup()
        super().tearDown()

    def write_config(self, root: Path, project: str, peers: list[str]) -> None:
        deploy = project == "po4yka/ripdpi-vpn-deploy"
        (root / "tools/tasking/project.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "federation_contract": 1,
                    "project": project,
                    "areas": DEPLOY_AREA_PREFIXES if deploy else taskctl.AREA_PREFIXES,
                    "evidence_categories": list(
                        DEPLOY_EVIDENCE_CATEGORIES if deploy else taskctl.EVIDENCE_CATEGORIES
                    ),
                    "committed_review_policy": 1,
                    "openspec_schema": "ripdpi-deploy-change" if deploy else "ripdpi-change",
                    "allowed_peers": peers,
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )

    def init_git(self, root: Path) -> None:
        subprocess.run(("git", "init", "-q"), cwd=root, check=True)
        subprocess.run(("git", "config", "user.name", "Taskctl Test"), cwd=root, check=True)
        subprocess.run(("git", "config", "user.email", "taskctl@example.invalid"), cwd=root, check=True)

    def commit(self, root: Path, message: str) -> str:
        subprocess.run(("git", "add", "."), cwd=root, check=True)
        subprocess.run(("git", "commit", "-q", "-m", message), cwd=root, check=True)
        return subprocess.run(
            ("git", "rev-parse", "HEAD"), cwd=root, check=True, text=True, stdout=subprocess.PIPE
        ).stdout.strip()

    def add_task(
        self,
        root: Path,
        task_id: str,
        *,
        status: str = "todo",
        blockers: list[str] | None = None,
        related: list[str] | None = None,
    ) -> Path:
        values = {
            "id": task_id,
            "title": f"Task {task_id}",
            "kind": "chore",
            "status": status,
            "area": "ci",
            "priority": "high",
            "risk": "standard",
            "owner": "test",
            "parent": None,
            "blocked_by": blockers or [],
            "related_tasks": related or [],
            "spec_mode": "not-required",
            "openspec_change": None,
            "created": "2026-08-09",
            "updated": "2026-08-09",
            "spec_reason": "tooling-only",
        }
        path = root / "docs/tasks/issues" / f"{task_id.casefold()}.md"
        path.write_text(taskctl.render_document(values, "## Goal\n\nFixture.\n"), encoding="utf-8")
        prefix, suffix = task_id.split("-", 1)
        step_id = f"{prefix}-{int(suffix) + 1:016d}"
        (root / "docs/tasks/work" / f"{task_id}.md").write_text(
            f"- [ ] {step_id} Execute fixture !high #chore @item:{task_id}\n",
            encoding="utf-8",
        )
        documents, steps = taskctl.load_state(root)
        (root / "docs/tasks/board.md").write_text(taskctl.render_board(root, documents, steps), encoding="utf-8")
        return path

    def complete_simple_task(self, root: Path, path: Path) -> None:
        document = taskctl.read_document(path)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Verified.",
                "evidence_summary": "Federation fixture passed.",
            }
        )
        path.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = root / f"docs/tasks/work/{document.task_id}.md"
        work.write_text(work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"), encoding="utf-8")
        terminal = taskctl.read_document(path)
        taskctl.write_lifecycle_receipt(
            root,
            terminal,
            work,
            "close",
            {
                "schema": 1,
                "task_id": terminal.task_id,
                "change": None,
                "outcome": "done",
                "issue_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
            },
        )

    def assert_peer_resolution_refuses(self, task_id: str, diagnostic: str) -> None:
        # Specific evidence failures belong to the owning CLI. Federation must
        # reject its nonzero result without exposing arbitrary peer output.
        result = subprocess.run(
            (str(self.peer / "taskctl"), "export", "--json", "--resolve-task", task_id),
            cwd=self.peer, text=True, capture_output=True, check=False,
        )
        self.assertNotEqual(0, result.returncode)
        self.assertRegex(result.stderr, diagnostic)
        with self.assertRaisesRegex(taskctl.ContractError, "peer task export failed"):
            taskctl.federation_payload(self.root, self.peer)

    def test_wire_rejects_malformed_or_substituted_peer_nodes(self) -> None:
        self.add_task(self.peer, "CIC-1786234567890001")
        self.commit(self.peer, "add peer task")
        config = taskctl.load_project_config(self.peer)
        revision = taskctl.git_revision(self.peer)
        original = taskctl.export_payload(self.peer)
        original["tasks"][0]["risk"] = None
        taskctl.validate_federation_export(original, self.peer, config, revision)
        mutations = (
            lambda p: p.update(project="po4yka/other"),
            lambda p: p.update(revision="0" * 40),
            lambda p: p.update(contract_version=True),
            lambda p: p.update(contract_sha256="0" * 64),
            lambda p: p.update(extra="unexpected"),
            lambda p: p["tasks"].append(dict(p["tasks"][0])),
            lambda p: p["tasks"][0].update(task_id="invalid"),
            lambda p: p["tasks"][0].update(id="po4yka/other#CIC-1786234567890001"),
            lambda p: p["tasks"][0].update(path="docs/tasks/issues/../private.md"),
            lambda p: p["tasks"][0].update(kind=[]),
            lambda p: p["tasks"][0].update(risk="invented"),
            lambda p: p["tasks"][0].update(status="invented"),
            lambda p: p["tasks"][0].update(progress={"done": True, "total": 1}),
            lambda p: p["tasks"][0].update(progress={"done": 2, "total": 1}),
            lambda p: p["tasks"][0].update(status="done"),
            lambda p: p["tasks"][0].update(historical=True),
            lambda p: p["tasks"][0].update(terminal_revision="0" * 40),
            lambda p: p["tasks"][0].update(parent="po4yka/unapproved#CIC-1786234567890001"),
            lambda p: p["tasks"][0].update(blocked_by=["CIC-1786234567890001"]),
            lambda p: p["tasks"][0].update(related_tasks=[[], []]),
            lambda p: p["tasks"][0].update(openspec_change="../private"),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                payload = json.loads(json.dumps(original))
                mutate(payload)
                with self.assertRaises(taskctl.ContractError):
                    taskctl.validate_federation_export(payload, self.peer, config, revision)
        with self.assertRaisesRegex(taskctl.ContractError, "resolution identity mismatch"):
            taskctl.validate_federation_export(
                original, self.peer, config, revision, task_id="CIC-1786234567890999"
            )

    def test_export_refuses_ignored_inputs_and_hidden_source_edits(self) -> None:
        self.add_task(self.peer, "CIC-1786234567890001")
        self.commit(self.peer, "add peer task")
        ignored = self.peer / "docs/tasks/issues/ignored.md"
        (self.peer / ".git/info/exclude").write_text("docs/tasks/issues/ignored.md\n")
        ignored.write_text("uncommitted native input\n")
        with self.assertRaisesRegex(taskctl.ContractError, "requires committed"):
            taskctl.export_payload(self.peer)
        ignored.unlink()
        source = self.peer / "taskctl"
        subprocess.run(("git", "update-index", "--assume-unchanged", "taskctl"), cwd=self.peer, check=True)
        source.write_text(source.read_text() + "# hidden edit\n")
        self.assertEqual("", subprocess.run(
            ("git", "status", "--porcelain"), cwd=self.peer,
            text=True, capture_output=True, check=True,
        ).stdout)
        with self.assertRaisesRegex(taskctl.ContractError, "matching committed HEAD"):
            taskctl.export_payload(self.peer)

    def test_export_refuses_nonregular_discovered_task_input(self) -> None:
        self.add_task(self.peer, "CIC-1786234567890001")
        self.commit(self.peer, "add peer task")
        path = self.peer / "docs/tasks/issues/ignored.md"
        (self.peer / ".git/info/exclude").write_text("docs/tasks/issues/ignored.md\n")
        for create, remove in ((path.mkdir, path.rmdir), (lambda: os.mkfifo(path), path.unlink)):
            create()
            with self.assertRaisesRegex(taskctl.ContractError, "regular committed inputs"):
                taskctl.export_payload(self.peer)
            remove()

    def test_export_is_deterministic_and_omits_body_and_evidence(self) -> None:
        self.add_task(self.root, "CIC-1786234567890001")
        self.commit(self.root, "add task")

        first = json.dumps(taskctl.export_payload(self.root), sort_keys=True)
        second = json.dumps(taskctl.export_payload(self.root), sort_keys=True)

        self.assertEqual(first, second)
        self.assertNotIn("Fixture", first)
        self.assertNotIn("evidence", first.casefold())

    def test_export_rejects_dirty_or_untracked_task_state(self) -> None:
        issue = self.add_task(self.root, "CIC-1786234567890001")
        self.commit(self.root, "add task")
        issue.write_text(issue.read_text(encoding="utf-8").replace("status: todo", "status: backlog"), encoding="utf-8")

        with self.assertRaisesRegex(taskctl.ContractError, "requires committed"):
            taskctl.export_payload(self.root)

    def test_equal_local_ids_remain_distinct_and_reverse_block_is_derived(self) -> None:
        task_id = "CIC-1786234567890001"
        self.add_task(self.root, task_id)
        self.add_task(self.peer, task_id, blockers=[f"po4yka/ripdpi-vpn-deploy#{task_id}"])
        self.commit(self.root, "add local task")
        self.commit(self.peer, "add peer task")

        payload = taskctl.federation_payload(self.root, self.peer)
        by_id = {node["id"]: node for node in payload["tasks"]}

        self.assertEqual(2, len(by_id))
        self.assertEqual(
            [f"po4yka/RIPDPI#{task_id}"],
            by_id[f"po4yka/ripdpi-vpn-deploy#{task_id}"]["blocks"],
        )
        self.assertNotIn(f"po4yka/RIPDPI#{task_id}", {node["id"] for node in payload["ready"]})

    def test_cross_repository_blocker_cycle_is_rejected(self) -> None:
        local_id = "CIC-1786234567890001"
        peer_id = "CIC-1786234567890003"
        self.add_task(self.root, local_id, blockers=[f"po4yka/RIPDPI#{peer_id}"])
        self.add_task(self.peer, peer_id, blockers=[f"po4yka/ripdpi-vpn-deploy#{local_id}"])
        self.commit(self.root, "add local cycle edge")
        self.commit(self.peer, "add peer cycle edge")

        with self.assertRaisesRegex(taskctl.ContractError, "federated blocker cycle"):
            taskctl.federation_payload(self.root, self.peer)

    def test_unknown_peer_and_missing_peer_task_fail_closed(self) -> None:
        with self.assertRaisesRegex(taskctl.ContractError, "unapproved project"):
            self.add_task(
                self.root,
                "CIC-1786234567890001",
                blockers=["someone/unknown#CIC-1786234567890003"],
            )
        (self.root / "docs/tasks/issues/cic-1786234567890001.md").unlink()
        (self.root / "docs/tasks/work/CIC-1786234567890001.md").unlink()
        self.add_task(
            self.root,
            "CIC-1786234567890001",
            blockers=["po4yka/RIPDPI#CIC-1786234567890999"],
        )
        self.add_task(self.peer, "CIC-1786234567890003")
        self.commit(self.root, "add missing peer reference")
        self.commit(self.peer, "add peer anchor")

        self.assert_peer_resolution_refuses("CIC-1786234567890999", "missing federated task")

    def test_incompatible_contract_is_rejected_before_graph_evaluation(self) -> None:
        self.add_task(self.root, "CIC-1786234567890001")
        self.add_task(self.peer, "CIC-1786234567890003")
        config_path = self.peer / "tools/tasking/project.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["federation_contract"] = 2
        config_path.write_text(json.dumps(config) + "\n", encoding="utf-8")
        self.commit(self.root, "add local task")
        self.commit(self.peer, "add incompatible peer")

        with self.assertRaisesRegex(taskctl.ContractError, "unsupported federation contract"):
            taskctl.federation_payload(self.root, self.peer)

    def test_contract_artifact_drift_is_rejected(self) -> None:
        self.add_task(self.root, "CIC-1786234567890001")
        self.add_task(self.peer, "CIC-1786234567890003")
        contract_path = self.peer / taskctl.FEDERATION_CONTRACT_PATH
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        contract["implementation_hint"] = "drift"
        contract_path.write_text(json.dumps(contract, sort_keys=True) + "\n", encoding="utf-8")
        self.commit(self.root, "add local task")
        self.commit(self.peer, "add drifted peer contract")

        with self.assertRaisesRegex(taskctl.ContractError, "contract artifacts differ"):
            taskctl.federation_payload(self.root, self.peer)

    def test_pairwise_federation_allows_additional_approved_peers(self) -> None:
        self.write_config(
            self.root,
            "po4yka/ripdpi-vpn-deploy",
            ["po4yka/RIPDPI", "po4yka/another-repository"],
        )
        self.write_config(
            self.peer,
            "po4yka/RIPDPI",
            ["po4yka/ripdpi-vpn-deploy", "po4yka/another-repository"],
        )
        self.add_task(self.root, "CIC-1786234567890001")
        self.add_task(self.peer, "CIC-1786234567890003")
        self.commit(self.root, "add local task")
        self.commit(self.peer, "add peer task")

        self.assertTrue(taskctl.federation_payload(self.root, self.peer)["valid"])

    def test_active_dropped_blocker_is_rejected(self) -> None:
        blocker_id = "CIC-1786234567890001"
        consumer_id = "CIC-1786234567890005"
        blocker = self.add_task(self.peer, blocker_id, status="review")
        self.add_task(self.root, consumer_id, blockers=[f"po4yka/RIPDPI#{blocker_id}"])
        document = taskctl.read_document(blocker)
        values = dict(document.values)
        values.update(
            {
                "status": "dropped",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Cancelled.",
                "evidence_summary": "Cancellation recorded.",
            }
        )
        blocker.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.peer / f"docs/tasks/work/{blocker_id}.md"
        step_id = taskctl.read_steps(work)[0].task_id
        work.write_text(
            work.read_text(encoding="utf-8").replace(
                f"- [ ] {step_id}", f"- {step_id} DROPPED:"
            ),
            encoding="utf-8",
        )
        terminal = taskctl.read_document(blocker)
        taskctl.write_lifecycle_receipt(
            self.peer,
            terminal,
            work,
            "drop",
            {
                "schema": 1,
                "task_id": blocker_id,
                "change": None,
                "outcome": "dropped",
                "dropped_step_ids": [step_id],
            },
        )
        taskctl.write_lifecycle_receipt(
            self.peer,
            terminal,
            work,
            "close",
            {
                "schema": 1,
                "task_id": blocker_id,
                "change": None,
                "outcome": "dropped",
                "issue_sha256": hashlib.sha256(blocker.read_bytes()).hexdigest(),
                "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
            },
        )
        peer_documents, peer_steps = taskctl.load_state(self.peer)
        (self.peer / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.peer, peer_documents, peer_steps), encoding="utf-8"
        )
        self.commit(self.root, "add consumer")
        self.commit(self.peer, "record dropped blocker")

        with self.assertRaisesRegex(taskctl.ContractError, "blocker .* was dropped"):
            taskctl.federation_payload(self.root, self.peer)

        # Cancelling the dependent keeps its historical dependency, without
        # treating the cancelled prerequisite as satisfied for any live task.
        taskctl.command_close_prepare(
            argparse.Namespace(
                root=self.root,
                query=consumer_id,
                outcome="dropped",
                reason="Owner cancelled the dependent scope.",
                evidence="No successful execution is claimed.",
            )
        )
        self.commit(self.root, "cancel dependent scope")
        payload = taskctl.federation_payload(self.root, self.peer)
        consumer = next(
            node for node in payload["tasks"] if node["task_id"] == consumer_id
        )
        self.assertEqual("dropped", consumer["status"])
        self.assertEqual([f"po4yka/RIPDPI#{blocker_id}"], consumer["blocked_by"])
        self.assertNotIn(consumer["id"], [node["id"] for node in payload["ready"]])

    def test_purged_done_blocker_resolves_from_terminal_history(self) -> None:
        blocker_id = "CIC-1786234567890001"
        consumer_id = "CIC-1786234567890005"
        self.add_task(self.peer, "CIC-1786234567890003")
        blocker = self.add_task(self.peer, blocker_id, status="review")
        self.commit(self.peer, "add peer tasks")
        document = taskctl.read_document(blocker)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Verified.",
                "evidence_summary": "Federation fixture passed.",
            }
        )
        blocker.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.peer / f"docs/tasks/work/{blocker_id}.md"
        work.write_text(work.read_text(encoding="utf-8").replace("- [ ]", "- [x]"), encoding="utf-8")
        terminal = taskctl.read_document(blocker)
        taskctl.write_lifecycle_receipt(
            self.peer,
            terminal,
            work,
            "close",
            {
                "schema": 1,
                "task_id": blocker_id,
                "change": None,
                "outcome": "done",
                "issue_sha256": hashlib.sha256(blocker.read_bytes()).hexdigest(),
                "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
            },
        )
        self.commit(self.peer, "prepare terminal blocker")
        blocker.unlink()
        work.unlink()
        work.with_suffix(".close.json").unlink()
        anchor_docs, anchor_steps = taskctl.load_state(self.peer)
        (self.peer / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.peer, anchor_docs, anchor_steps), encoding="utf-8"
        )
        self.commit(self.peer, "purge terminal blocker")
        self.add_task(self.root, consumer_id, blockers=[f"po4yka/RIPDPI#{blocker_id}"])
        self.commit(self.root, "add consumer")

        payload = taskctl.federation_payload(self.root, self.peer)
        ready_ids = {node["id"] for node in payload["ready"]}

        self.assertIn(f"po4yka/ripdpi-vpn-deploy#{consumer_id}", ready_ids)
        historical = next(node for node in payload["tasks"] if node["id"].endswith(f"#{blocker_id}"))
        self.assertTrue(historical["historical"])
        self.assertEqual("done", historical["status"])
        self.assertFalse(any(key.startswith("_") for key in historical))

    def test_unversioned_peer_rejects_direct_doing_to_done_history(self) -> None:
        blocker_id = "CIC-1786234567890001"
        consumer_id = "CIC-1786234567890005"
        config_path = self.peer / "tools/tasking/project.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        del config["committed_review_policy"]
        config_path.write_text(json.dumps(config, sort_keys=True) + "\n", encoding="utf-8")
        self.add_task(self.peer, "CIC-1786234567890003")
        blocker = self.add_task(self.peer, blocker_id, status="doing")
        self.commit(self.peer, "add unversioned peer tasks")
        self.complete_simple_task(self.peer, blocker)
        self.commit(self.peer, "forge direct peer terminal transition")
        blocker.unlink()
        work = self.peer / f"docs/tasks/work/{blocker_id}.md"
        work.unlink()
        work.with_suffix(".close.json").unlink()
        anchor_docs, anchor_steps = taskctl.load_state(self.peer)
        (self.peer / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.peer, anchor_docs, anchor_steps), encoding="utf-8"
        )
        self.commit(self.peer, "purge malformed peer blocker")
        self.add_task(self.root, consumer_id, blockers=[f"po4yka/RIPDPI#{blocker_id}"])
        self.commit(self.root, "add consumer")

        self.assert_peer_resolution_refuses(blocker_id, "invalid terminal transition doing -> done")

    def test_peer_late_policy_activation_cannot_grandfather_terminal_history(
        self,
    ) -> None:
        blocker_id = "CIC-1786234567890001"
        consumer_id = "CIC-1786234567890005"
        config_path = self.peer / "tools/tasking/project.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        del config["committed_review_policy"]
        config_path.write_text(json.dumps(config, sort_keys=True) + "\n", encoding="utf-8")
        self.add_task(self.peer, "CIC-1786234567890003")
        blocker = self.add_task(self.peer, blocker_id, status="doing")
        self.commit(self.peer, "add unversioned peer tasks")
        self.complete_simple_task(self.peer, blocker)
        self.commit(self.peer, "forge direct peer terminal transition")
        config["committed_review_policy"] = 1
        config_path.write_text(json.dumps(config, sort_keys=True) + "\n", encoding="utf-8")
        self.commit(self.peer, "activate policy after forged transition")
        blocker.unlink()
        work = self.peer / f"docs/tasks/work/{blocker_id}.md"
        work.unlink()
        work.with_suffix(".close.json").unlink()
        anchor_docs, anchor_steps = taskctl.load_state(self.peer)
        (self.peer / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.peer, anchor_docs, anchor_steps), encoding="utf-8"
        )
        self.commit(self.peer, "purge forged peer terminal history")
        self.add_task(self.root, consumer_id, blockers=[f"po4yka/RIPDPI#{blocker_id}"])
        self.commit(self.root, "add consumer")

        self.assert_peer_resolution_refuses(blocker_id, "invalid terminal transition doing -> done")

    def test_renamed_done_blocker_resolves_by_id_history(self) -> None:
        blocker_id = "CIC-1786234567890001"
        consumer_id = "CIC-1786234567890005"
        self.add_task(self.peer, "CIC-1786234567890003")
        blocker = self.add_task(self.peer, blocker_id, status="review")
        self.commit(self.peer, "add peer tasks")
        renamed = blocker.with_name("renamed-blocker.md")
        blocker.rename(renamed)
        self.commit(self.peer, "rename blocker without changing identity")
        self.complete_simple_task(self.peer, renamed)
        self.commit(self.peer, "complete renamed blocker")
        renamed.unlink()
        work = self.peer / f"docs/tasks/work/{blocker_id}.md"
        work.unlink()
        work.with_suffix(".close.json").unlink()
        documents, steps = taskctl.load_state(self.peer)
        (self.peer / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.peer, documents, steps), encoding="utf-8"
        )
        self.commit(self.peer, "purge renamed blocker")
        self.add_task(self.root, consumer_id, blockers=[f"po4yka/RIPDPI#{blocker_id}"])
        self.commit(self.root, "add consumer")

        payload = taskctl.federation_payload(self.root, self.peer)

        self.assertIn(
            f"po4yka/ripdpi-vpn-deploy#{consumer_id}",
            {node["id"] for node in payload["ready"]},
        )

    def test_replacement_id_cannot_hide_unterminated_federated_blocker(self) -> None:
        blocker_id = "CIC-1786234567890001"
        replacement_id = "CIC-1786234567890007"
        consumer_id = "CIC-1786234567890005"
        self.add_task(self.peer, "CIC-1786234567890003")
        blocker = self.add_task(self.peer, blocker_id, status="review")
        self.commit(self.peer, "add peer tasks")
        replacement = self.add_task(self.peer, replacement_id)
        blocker.write_text(replacement.read_text(encoding="utf-8"), encoding="utf-8")
        replacement.unlink()
        (self.peer / f"docs/tasks/work/{blocker_id}.md").unlink()
        documents, steps = taskctl.load_state(self.peer)
        (self.peer / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.peer, documents, steps), encoding="utf-8"
        )
        self.commit(self.peer, "replace blocker identity in place")
        self.add_task(self.root, consumer_id, blockers=[f"po4yka/RIPDPI#{blocker_id}"])
        self.commit(self.root, "add consumer")

        self.assert_peer_resolution_refuses(blocker_id, "deletion lacks a terminal state")

    def test_reopened_terminal_blocker_cannot_release_federated_consumer(self) -> None:
        blocker_id = "CIC-1786234567890001"
        self.add_task(self.peer, "CIC-1786234567890003")
        blocker = self.add_task(self.peer, blocker_id, status="review")
        self.commit(self.peer, "add peer tasks")
        self.complete_simple_task(self.peer, blocker)
        self.commit(self.peer, "complete blocker first time")
        document = taskctl.read_document(blocker)
        values = dict(document.values)
        values["status"] = "review"
        for field in ("closed_at", "closed_reason", "evidence_summary"):
            values.pop(field)
        blocker.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.peer / f"docs/tasks/work/{blocker_id}.md"
        work.write_text(work.read_text(encoding="utf-8").replace("- [x]", "- [ ]"), encoding="utf-8")
        work.with_suffix(".close.json").unlink()
        self.commit(self.peer, "reopen terminal blocker")
        self.complete_simple_task(self.peer, blocker)
        self.commit(self.peer, "complete blocker second time")
        blocker.unlink()
        work.unlink()
        work.with_suffix(".close.json").unlink()
        documents, steps = taskctl.load_state(self.peer)
        (self.peer / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.peer, documents, steps), encoding="utf-8"
        )
        self.commit(self.peer, "purge reopened blocker")

        with self.assertRaisesRegex(taskctl.ContractError, "transitioned out of terminal"):
            taskctl.resolve_terminal_task(
                self.peer,
                blocker_id,
                taskctl.load_project_config(self.peer),
            )

    def test_forged_empty_terminal_history_cannot_release_consumer(self) -> None:
        blocker_id = "CIC-1786234567890001"
        consumer_id = "CIC-1786234567890005"
        self.add_task(self.peer, "CIC-1786234567890003")
        blocker = self.add_task(self.peer, blocker_id, status="review")
        self.commit(self.peer, "add peer tasks")
        document = taskctl.read_document(blocker)
        values = dict(document.values)
        values.update(
            {
                "status": "done",
                "closed_at": "2026-08-09T00:00:00Z",
                "closed_reason": "Forged.",
                "evidence_summary": "Forged.",
            }
        )
        blocker.write_text(taskctl.render_document(values, document.body), encoding="utf-8")
        work = self.peer / f"docs/tasks/work/{blocker_id}.md"
        work.write_text("# Empty execution\n", encoding="utf-8")
        receipt = {
            "schema": 1,
            "task_id": blocker_id,
            "change": None,
            "outcome": "done",
            "issue_sha256": hashlib.sha256(blocker.read_bytes()).hexdigest(),
            "execution_sha256": hashlib.sha256(work.read_bytes()).hexdigest(),
        }
        work.with_suffix(".close.json").write_text(json.dumps(receipt) + "\n", encoding="utf-8")
        self.commit(self.peer, "forge terminal blocker")
        blocker.unlink()
        work.unlink()
        work.with_suffix(".close.json").unlink()
        anchor_documents, anchor_steps = taskctl.load_state(self.peer)
        (self.peer / "docs/tasks/board.md").write_text(
            taskctl.render_board(self.peer, anchor_documents, anchor_steps), encoding="utf-8"
        )
        self.commit(self.peer, "purge forged blocker")
        self.add_task(self.root, consumer_id, blockers=[f"po4yka/RIPDPI#{blocker_id}"])
        self.commit(self.root, "add consumer")

        self.assert_peer_resolution_refuses(blocker_id, "completed task has no execution steps")


class TaskctlConcurrencyTest(TaskctlFixture):
    def git(self, root: Path, *args: str) -> str:
        result = subprocess.run(
            ("git", *args),
            cwd=root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
        )
        return result.stdout.strip()

    def new_args(self, root: Path, title: str) -> argparse.Namespace:
        return argparse.Namespace(
            root=root,
            title=title,
            kind="chore",
            area="ci",
            priority="medium",
            risk="standard",
            owner="test",
            parent=None,
            slug=None,
            spec_mode="not-required",
            spec_reason="tooling-only",
            openspec_change=None,
        )

    def test_independent_worktrees_merge_with_globally_unique_ids(self) -> None:
        self.add_simple_task()
        self.write_board()
        self.git(self.root, "init", "-q", "-b", "main")
        self.git(self.root, "config", "user.name", "Taskctl Test")
        self.git(self.root, "config", "user.email", "taskctl@example.invalid")
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "-q", "-m", "fixture")
        lanes = self.root / ".test-worktrees"
        lanes.mkdir()
        lane_one = lanes / "lane-one"
        lane_two = lanes / "lane-two"
        self.git(self.root, "worktree", "add", "-q", "-b", "lane-one", str(lane_one))
        self.git(self.root, "worktree", "add", "-q", "-b", "lane-two", str(lane_two))

        with mock.patch.object(taskctl.time, "time", return_value=1786234567.890):
            with mock.patch.object(taskctl.random, "SystemRandom") as random_one:
                random_one.return_value.randrange.side_effect = [101, 102]
                self.assertEqual(0, taskctl.command_new(self.new_args(lane_one, "Lane one task")))
            with mock.patch.object(taskctl.random, "SystemRandom") as random_two:
                random_two.return_value.randrange.side_effect = [101, 201, 102, 202]
                self.assertEqual(0, taskctl.command_new(self.new_args(lane_two, "Lane two task")))

        for lane, branch in ((lane_one, "lane-one"), (lane_two, "lane-two")):
            self.git(lane, "add", ".")
            self.git(lane, "commit", "-q", "-m", f"add {branch} task")
            self.git(self.root, "merge", "-q", "--ff-only" if branch == "lane-one" else "--no-edit", branch)

        self.write_board()
        documents, steps = taskctl.validate_repository(self.root, base=None, upstreams=False)
        suffixes = [taskctl.ID_RE.fullmatch(document.task_id).group(2) for document in documents]
        suffixes.extend(taskctl.ID_RE.fullmatch(step.task_id).group(2) for step in steps)
        self.assertEqual(3, len(documents))
        self.assertEqual(3, len(steps))
        self.assertEqual(len(suffixes), len(set(suffixes)))


if __name__ == "__main__":
    main()
