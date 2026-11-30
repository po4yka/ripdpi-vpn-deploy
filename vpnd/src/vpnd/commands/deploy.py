"""Deploy delegates the canonical ordered Make pipeline."""

import asyncio
import sys
from ..runner.make import goal, target, target_with
from . import StopSignals, confirm_async, render_summary, require_deploy_inputs, require_review

# The operator reviews the saved plan between these two groups.
PLAN_TARGETS = ("check-prereqs", "validate", "decrypt", "init", "plan")
DECRYPT_STEP = PLAN_TARGETS.index("decrypt")
APPLY_TARGETS = ("apply", "inventory", "wait")
# The Makefile refuses any command-line variable for these goals.
BARE_GOALS = {"check-prereqs"}


def plan_steps(ctx, args):
    steps = [
        goal(ctx, name) if name in BARE_GOALS else target(ctx, name)
        for name in PLAN_TARGETS + APPLY_TARGETS
    ]
    steps.append(
        target_with(ctx, "deploy", [("SKIP_PRECHECK", "1")])
        if args.skip_precheck
        else target(ctx, "deploy")
    )
    steps += [target(ctx, "verify"), target(ctx, "smoke-test")]
    # Last: it refuses until every node has a receipt, which must not skip smoke-test.
    if args.tag_on_success:
        steps.append(target(ctx, "tag-known-good"))
    return steps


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
    # Before `make apply` can create a server that `make deploy` then refuses.
    require_deploy_inputs(ctx)
    print(
        "Deploy wizard for an enrolled node\nBundles: validate → decrypt → plan → apply → inventory → wait → preflight → site → verify.",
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
            for index, cmd in enumerate(steps):
                stop.check()
                if index == len(PLAN_TARGETS):
                    await require_review(ctx, "Review the Terraform plan above. Apply it?", stop)
                    stop.check()
                await cmd.run(ctx.explain)
                if index == DECRYPT_STEP:
                    ctx.secure_secrets_file()
            stop.check()
        except (Exception, asyncio.CancelledError) as outcome:
            error = stop.outcome(outcome)
        await stop.cleanup(ctx, error)
    if not ctx.explain:
        print(
            f"\nDeploy complete.\n\n  active profiles:  P0 REALITY, P1 nginx-xhttp, P2 hysteria + amneziawg (per group_vars)\n  env:              {ctx.env}\n  provider:         {ctx.provider}\n\n  next:\n    share a client: vpnd share <name> --qr\n    diagnose: vpnd doctor\n    re-deploy: vpnd reconverge\n\n  runbooks: docs/how-to/deploy.md, docs/how-to/rollback.md, docs/how-to/incident.md"
        )
