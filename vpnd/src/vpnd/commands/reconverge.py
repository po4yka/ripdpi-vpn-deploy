import asyncio
import sys
from ..runner import ansible
from ..runner.make import target
from ..state import Registry, ipv4_limit
from ..state.version import warn_on_skew
from . import (
    DEPLOY_INPUTS,
    DRY_RUN_INPUTS,
    StopSignals,
    confirm_async,
    render_summary,
    require_deploy_inputs,
)
from .deploy import run_reviewed, runtime_steps


async def run(ctx, args):
    require_deploy_inputs(ctx, DRY_RUN_INPUTS if args.dry_run else DEPLOY_INPUTS)
    print(
        "Reconverge\nDecrypt → plan → dry-run → deploy after review → verify.",
        file=sys.stderr,
    )
    host = None
    if args.host is not None:
        record = Registry.load().resolve_for(args.host, ctx.env, ctx.provider)
        warn_on_skew(args.host, record)
        host = (args.host, record)
    limit = await ansible.scoped_limit(ctx, host)
    render_summary(
        "Reconverge plan",
        [
            ("env", ctx.env),
            ("provider", ctx.provider),
            ("host", args.host or "(all in env)"),
            ("mode", "dry-run only" if args.dry_run else "deploy after review"),
        ],
    )
    if not ctx.yes and not ctx.explain and not await confirm_async("Proceed?"):
        print("aborted by user", file=sys.stderr)
        return
    error = None
    with StopSignals() as stop:
        try:
            steps = [target(ctx, name) for name in ("decrypt", "init", "plan")]
            steps += runtime_steps(
                ctx, limit=limit, expected_ip=ipv4_limit(*host) if host else None, dry_run=args.dry_run
            )
            await run_reviewed(ctx, steps, stop)
            if args.dry_run:
                print("dry-run only — stopping before deploy", file=sys.stderr)
        except (Exception, asyncio.CancelledError) as outcome:
            error = stop.outcome(outcome)
        await stop.cleanup(ctx, error)
    if not ctx.explain:
        print("\nReconverge complete.")
