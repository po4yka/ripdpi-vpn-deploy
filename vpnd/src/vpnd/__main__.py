"""CLI dispatch; parse errors happen before context or external invocation."""

import asyncio
from contextlib import suppress
import importlib
import signal
import selectors
import sys
from .cli import parse_args
from .config import Context


async def execute(args):
    name = "operations" if args.command in {"device", "operation", "recovery"} else args.command.replace("-", "_")
    module = importlib.import_module(".commands." + name, package="vpnd")
    if args.command == "completions":
        result = module.run(args)
        if hasattr(result, "__await__"):
            return await result
        return None
    if args.command == "update" and args.explain:
        print(
            "# vpnd update would query:\n  GET https://api.github.com/repos/po4yka/ripdpi-vpn-deploy/releases/latest"
        )
        return None
    ctx = Context.discover(args)
    await module.run(ctx, args)
    return None


async def dispatch(args):
    if args.command != "doctor":
        await execute(args)
        return 0
    loop = asyncio.get_running_loop()
    interrupted = loop.create_future()

    def signal_seen(sig: int) -> None:
        if not interrupted.done():
            interrupted.set_result(128 + sig)

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, signal_seen, sig)
    task = asyncio.create_task(execute(args))
    try:
        done, _ = await asyncio.wait((task, interrupted), return_when=asyncio.FIRST_COMPLETED)
        if interrupted in done:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            return interrupted.result()
        result = await task
        return 0 if result is None else result
    finally:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)
        if not interrupted.done():
            interrupted.cancel()


def _terminal_loop():
    loop = asyncio.SelectorEventLoop(selectors.PollSelector())
    asyncio.set_event_loop(loop)
    return loop


def main(argv=None):
    args = parse_args(argv)
    previous = {}
    if args.command not in {"doctor", "probe-matrix"}:
        for sig in (signal.SIGINT, signal.SIGTERM):
            if args.command in {"deploy", "reconverge", "node"} and signal.getsignal(sig) == signal.SIG_IGN:
                continue
            previous[sig] = signal.signal(sig, signal.SIG_DFL)
    factory = _terminal_loop if sys.platform == "darwin" and args.command in {"deploy", "reconverge", "node"} else None
    try:
        return asyncio.run(dispatch(args), loop_factory=factory)
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        code = getattr(error, "exit_code", None)
        return code() if callable(code) else code if isinstance(code, int) else 1
    finally:
        if factory is not None:
            asyncio.set_event_loop(None)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    raise SystemExit(main())
