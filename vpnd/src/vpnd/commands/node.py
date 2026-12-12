import re
import sys

from ..runner.make import target, validate_kv
from . import StopSignals
from .deploy import run_reviewed


async def run(ctx, args):
    if args.action == "provision":
        steps = [target(ctx, name) for name in ("init", "plan", "apply", "inventory")]
        with StopSignals() as stop:
            await run_reviewed(ctx, steps, stop)
        if not ctx.explain:
            print("Inventory rendered. Authenticate the host key and enroll the node before deployment.")
        return
    if args.action == "retire":
        if not ctx.explain and not sys.stdin.isatty():
            raise ValueError("retirement requires interactive confirmation")
        command = target(ctx, "destroy").arg("DESTROY_ARGS=")
    else:
        if not (ctx.explain or args.dry_run) and not (sys.stdin.isatty() and sys.stderr.isatty()):
            raise ValueError("replacement requires interactive confirmation")
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", args.green_env)
                or args.green_env in {ctx.env, "default"}):
            raise ValueError("select a distinct replacement environment")
        command = target(ctx, "blue-green").args([
            f"GREEN_ENV={args.green_env}", f"BLUE_ENV={ctx.env}",
            f"DRY_RUN={int(args.dry_run)}", "DEVICE_MIGRATION_APPROVAL=",
        ])
        for name, path in (("GREEN_SOPS_FILE", args.green_sops), ("DEVICE_MIGRATION_PLAN", args.migration)):
            value = str(path.absolute())
            validate_kv("SECRETS_FILE", value)
            command.arg(f"{name}={value}").sensitive(value)
    await command.run(ctx.explain)
