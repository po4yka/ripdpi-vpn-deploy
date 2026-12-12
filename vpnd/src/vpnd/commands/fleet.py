import os
import re
import stat

from ..runner.make import target, target_with, validate_kv


def rotation_target(ctx, plan, resume, dry_run):
    plan = plan.resolve(strict=True)
    kvs = [("PLAN", str(plan))]
    if resume:
        kvs.append(("RESUME", "1"))
    if dry_run:
        kvs.append(("DRY_RUN", "1"))
    return target_with(ctx, "fleet-rotate", kvs)


async def run(ctx, args):
    if args.action in {"plan", "apply"}:
        path = args.plan.absolute()
        validate_kv("SECRETS_FILE", path)
        if not ctx.explain:
            parent = path.parent.lstat()
            if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid()
                    or stat.S_IMODE(parent.st_mode) != 0o700):
                raise ValueError("use a private 0700 plan directory")
            if args.action == "plan" and (path.exists() or path.is_symlink()):
                raise ValueError("use a new plan path")
        command = target(ctx, args.action).arg(f"TF_PLAN_FILE={path}").sensitive(path)
        if args.action == "plan":
            command.arg("TF_PLAN_APPROVAL_FILE=")
            await target(ctx, "init").run(ctx.explain)
        else:
            if not re.fullmatch(re.escape(f"{ctx.provider}/{ctx.env}:") + "[0-9a-f]{64}", args.approve):
                raise ValueError("approval must match the selected provider and environment")
            command.arg(f"TF_PLAN_APPROVAL={args.approve}").sensitive(args.approve)
        await command.run(ctx.explain)
        return
    command = (
        rotation_target(ctx, args.plan, args.resume, args.dry_run)
        if args.action == "rotate"
        else target(ctx, "fleet-status" if args.action == "status" else "drift-since-tag")
    )
    await command.run(ctx.explain)
