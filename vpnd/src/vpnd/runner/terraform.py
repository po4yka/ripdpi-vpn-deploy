from .process import Cmd


def base(ctx):
    return (
        Cmd.new(ctx.root / "scripts/terraform-env.sh")
        .env("PROVIDER", ctx.provider)
        .env("ENV", ctx.env)
    )


def init(ctx):
    return base(ctx).arg("init").describe(f"tofu init for {ctx.provider}/{ctx.env}")


def output(ctx):
    return base(ctx).args(["output", "-json"]).describe("tofu output -json")
