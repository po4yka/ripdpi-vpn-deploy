"""Deploy delegates the canonical ordered Make pipeline."""

import asyncio
from contextlib import nullcontext
from pathlib import Path
import re
import sys
import tempfile
from ..protected_file import open_private
from ..runner.make import goal, target, target_with
from . import StopSignals, confirm_async, render_summary, require_deploy_inputs, require_review

PLAN_TARGETS = ("check-prereqs", "validate", "decrypt", "init", "plan")
APPLY_TARGETS = ("apply", "inventory", "wait")
BARE_GOALS = {"check-prereqs"}
INVENTORY = "ANSIBLE_INVENTORY=ansible/inventory/generated.ini"


def plan_steps(ctx, args):
    steps = [
        goal(ctx, name) if name in BARE_GOALS else target(ctx, name)
        for name in PLAN_TARGETS + APPLY_TARGETS
    ]
    for command in steps:
        if command.argv[0] == "inventory":
            command.args([INVENTORY, "HOSTS="])
    steps += runtime_steps(ctx, skip_precheck=args.skip_precheck)
    steps.append(target(ctx, "smoke-test").args([INVENTORY, "ANSIBLE_LIMIT="]))
    if args.tag_on_success:
        steps.append(target(ctx, "tag-known-good"))
    return steps


def runtime_steps(ctx, *, skip_precheck=False, limit="", expected_ip=None, dry_run=False):
    steps = []
    for name in ("dry-run",) if dry_run else ("dry-run", "deploy", "verify"):
        command = (
            target_with(ctx, name, [("SKIP_PRECHECK", "1")])
            if skip_precheck and name != "verify"
            else target(ctx, name)
        )
        command.args([INVENTORY, f"ANSIBLE_LIMIT={limit}"])
        if expected_ip is not None and name != "verify":
            command.env("DEPLOY_EXPECTED_ADDRESS", expected_ip).sensitive(expected_ip)
        steps.append(command)
    return steps


def read_approval(path, prefix=""):
    with open_private(path) as stream:
        value = stream.read(256).decode("ascii")
    if not re.fullmatch(re.escape(prefix) + r"[0-9a-f]{64}\n", value):
        raise ValueError("invalid review record")
    return value.rstrip()


async def run_reviewed(ctx, steps, stop):
    goals = {cmd.argv[0] for cmd in steps}
    with nullcontext(None) if ctx.explain else tempfile.TemporaryDirectory(prefix="vpnd-") as tmp:
        directory = Path(tmp).resolve() if tmp else None
        for cmd in steps:
            stop.check()
            name = cmd.argv[0]
            if directory and name in {"plan", "apply"}:
                cmd.arg(f"TF_PLAN_FILE={directory / 'plan.tfplan'}")
                if name == "plan":
                    cmd.arg(f"TF_PLAN_APPROVAL_FILE={directory / 'plan.approval'}")
                else:
                    approval = read_approval(directory / "plan.approval", f"{ctx.provider}/{ctx.env}:")
                    cmd.arg(f"TF_PLAN_APPROVAL={approval}")
                    await require_review(ctx, "Review the Terraform plan above. Apply it?", stop)
            if directory and name == "dry-run" and "deploy" in goals:
                cmd.arg(f"DEPLOY_REVIEW_FILE={directory / 'runtime.approval'}")
            if directory and name == "deploy":
                approval = read_approval(directory / "runtime.approval")
                cmd.arg(f"DEPLOY_REVIEW_SHA256={approval}").sensitive(approval)
                await require_review(ctx, "Review the dry-run above. Deploy it?", stop)
            stop.check()
            await cmd.run(ctx.explain)
            stop.check()
            if name == "decrypt":
                ctx.secure_secrets_file()


def build_plan_summary(ctx, args):
    return [
        ("env", ctx.env),
        ("provider", ctx.provider),
        ("repo", "<checkout root>"),
        ("sops file", "(sops-managed store)"),
        ("secrets file", "(runtime plaintext — never logged)"),
        ("skip precheck", "yes" if args.skip_precheck else "no"),
        ("tag on success", "yes" if args.tag_on_success else "no"),
    ]


async def run(ctx, args):
    require_deploy_inputs(ctx)
    print(
        "Deploy wizard for an enrolled node\nValidate → decrypt → plan → apply → inventory → wait → dry-run → deploy → verify → smoke test.",
        file=sys.stderr,
    )
    render_summary("Deploy plan", build_plan_summary(ctx, args))
    if not ctx.yes and not ctx.explain and not await confirm_async("Proceed with these settings?"):
        print("aborted by user", file=sys.stderr)
        return
    steps = plan_steps(ctx, args)
    error = None
    with StopSignals() as stop:
        try:
            await run_reviewed(ctx, steps, stop)
        except (Exception, asyncio.CancelledError) as outcome:
            error = stop.outcome(outcome)
        await stop.cleanup(ctx, error)
    if not ctx.explain:
        print(
            f"\nDeploy complete. Verification and smoke tests passed for {ctx.provider}/{ctx.env}.\n"
            "To share a client, use vpnd share <name> --qr --token-file <private-file>.\n"
            "For diagnostics, run vpnd doctor."
        )
