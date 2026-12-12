from pathlib import Path
import re

from ..runner.make import goal


async def run(ctx, args):
    target = {"device": "device-request", "operation": "device-lifecycle", "recovery": "recovery"}
    command = goal(ctx, target[args.command]).env("ACTION", args.action)
    prefix = "RECOVERY" if args.command == "recovery" else "DEVICE"
    manifest = str(args.manifest.absolute())
    command.env(prefix + "_MANIFEST", manifest).sensitive(manifest)
    approval = getattr(args, "approve", None)
    if approval is not None and not re.fullmatch("[0-9a-f]{64}", approval):
        raise ValueError("expected the full lowercase approval digest")
    command.env(prefix + "_APPROVAL", approval or "").sensitive(approval)
    if args.command == "device":
        for key, value in (
            ("NAME", args.device),
            ("FLEET", args.fleet),
            ("OUTPUT", getattr(args, "out", None)),
            ("EXPIRES", getattr(args, "expires", None)),
        ):
            literal = str(value.absolute() if isinstance(value, Path) else value or "")
            command.env("DEVICE_" + key, literal).sensitive(literal)
    await command.run(ctx.explain)
