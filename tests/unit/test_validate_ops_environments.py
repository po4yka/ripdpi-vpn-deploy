"""The ops environment validator keeps CI secrets in their environments and defers untrusted PR input."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/validate-ops-environments.py"
TFVARS = 'server_name = "p0"\nssh_port = 22\nenable_hysteria = false\nenable_backups = false\n'


def git(repository: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repository), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()


def commit(repository: Path, files: dict[str, str | None], message: str = "change") -> str:
    for name, text in files.items():
        path = repository / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    git(repository, "add", "-A")
    git(repository, "commit", "-q", "--allow-empty", "-m", message)
    return git(repository, "rev-parse", "HEAD")


@pytest.fixture
def ops(tmp_path: Path) -> Path:
    repository = tmp_path / "ops"
    repository.mkdir()
    git(repository, "init", "-q", "-b", "main")
    commit(repository, {"config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS, "config/known_hosts": "host key\n",
                        "config/inventories/current.ini": "[vpn]\np0 ansible_host=192.0.2.1\n",
                        "catalog.json": json.dumps({"credentials": []})}, "base")
    return repository


def run(ops: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["python3", str(SCRIPT), "--root", str(ops), *args], capture_output=True, text=True,
                          timeout=60, check=False)


def workflow(ops: Path, text: str, catalog: list[dict] | None = None) -> None:
    (ops / ".github/workflows").mkdir(parents=True, exist_ok=True)
    (ops / ".github/workflows/ci.yml").write_text(text)
    if catalog is not None:
        (ops / "catalog.json").write_text(json.dumps({"credentials": catalog}))


def entry(environment: str, secret: str) -> dict:
    return {"authority": "gh-environment", "environment": environment, "secret": secret,
            "scope": "fleet project", "expires_at": "2027-05-01", "revoke_procedure": "delete the token"}


APPLY = """
on:
  push:
    branches: [main]
jobs:
  apply:
    runs-on: ubuntu-24.04
    environment: tofu-apply
    steps:
      - run: make apply
        env:
          VULTR_API_KEY: ${{ secrets.VULTR_API_KEY }}
          TF_VAR_state_passphrase: ${{ secrets.STATE_PASSPHRASE }}
"""

PREVIEW = """
on:
  pull_request_target:
    branches: [main]
jobs:
  plan:
    runs-on: ubuntu-24.04
    environment: tofu-plan
    steps:
      - uses: actions/checkout@0000000000000000000000000000000000000000
      - uses: actions/checkout@0000000000000000000000000000000000000000
        with:
          ref: ${{ github.event.pull_request.head.sha }}
          path: pr
      - run: python3 scripts/validate-ops-environments.py --root pr --pr "$BASE" "$HEAD"
      - run: make plan
        env:
          VULTR_API_KEY: ${{ secrets.VULTR_API_KEY }}
"""


@pytest.mark.parametrize(("environment", "secret"), [
    ("tofu-apply", "VULTR_API_KEY"),
    ("tofu-apply", "TS_AUTHKEY"), ("deploy", "TS_AUTHKEY"),
])
def test_matrix_accepts_secrets_in_their_own_environments(ops, environment, secret):
    text = APPLY.replace("tofu-apply", environment).replace("secrets.VULTR_API_KEY", f"secrets.{secret}")
    secrets = [secret, "STATE_PASSPHRASE"] if environment.startswith("tofu") else [secret]
    if not environment.startswith("tofu"):
        text = text.replace("make apply", "make deploy").replace("TF_VAR_state_passphrase: ${{ secrets.STATE_PASSPHRASE }}", "CI: true")
    workflow(ops, text, [entry(environment, name) for name in secrets])
    result = run(ops)
    assert result.returncode == 0, result.stderr
    assert f"{len(secrets)} environment secret references" in result.stdout


JOIN = """
on:
  push:
    branches: [main]
jobs:
  deploy:
    runs-on: ubuntu-24.04
    environment: deploy
    steps:
      - uses: tailscale/github-action@0000000000000000000000000000000000000000
        with:
          authkey: ${{ secrets.TS_AUTHKEY }}
          tags: TAGS
"""


@pytest.mark.parametrize(("tags", "args", "accepted"), [
    ("tag:ci-deploy", None, True), ("tag:ci-deploy", "--accept-dns=false", True), ("tag:ci-tofu", None, True),
    ("tag:ci-deploy", "--accept-routes", False), ("tag:ci-deploy", "--accept-dns=false --accept-routes", False),
    ("tag:ci-deploy", "--accept-routes=false", False), ("tag:ci-tofu", "--accept-routes", False),
])
def test_runner_tailnet_join_leaves_accept_routes_to_the_action(ops, tags, args, accepted):
    text = JOIN.replace("TAGS", tags) + (f"          args: {args}\n" if args else "")
    workflow(ops, text, [entry("deploy", "TS_AUTHKEY")])
    result = run(ops)
    assert (result.returncode == 0) is accepted, result.stdout + result.stderr
    if not accepted:
        assert "must not pass --accept-routes; tailscale/github-action already does" in result.stdout + result.stderr


@pytest.mark.parametrize(("environment", "command", "secret"), [
    ("deploy", "make deploy", "VULTR_API_KEY"),
    ("tofu-apply", "make apply", "TS_CI_TOFU_OAUTH_SECRET"),
    ("ops-secrets", "make plan", "TS_AUTHKEY"),
])
def test_matrix_rejects_a_secret_outside_its_environment(ops, environment, command, secret):
    workflow(ops, APPLY.replace("tofu-apply", environment).replace("make apply", command).replace(
        "secrets.VULTR_API_KEY", f"secrets.{secret}"),
             [entry(environment, secret), entry(environment, "STATE_PASSPHRASE")])
    result = run(ops)
    assert result.returncode == 1
    assert f".github/workflows/ci.yml job apply: secret {secret} does not belong to environment {environment}" in result.stderr


@pytest.mark.parametrize(("change", "message"), [
    (lambda text: text.replace("    environment: tofu-apply\n", ""), "uses secret VULTR_API_KEY without an environment"),
    (lambda text: text.replace("environment: tofu-apply", "environment: ${{ inputs.target }}"), "is not in the environment matrix"),
    (lambda text: text.replace("${{ secrets.VULTR_API_KEY }}", "${{ toJSON(secrets) }}"), "passes the whole secrets context"),
    (lambda text: text.replace("branches: [main]", "branches: [main, release]"), "push trigger must name only branch main"),
], ids=["no-environment", "dynamic-environment", "whole-context", "extra-branch"])
def test_matrix_rejects_unverifiable_secret_use(ops, change, message):
    workflow(ops, change(APPLY), [entry("tofu-apply", "VULTR_API_KEY"), entry("tofu-apply", "STATE_PASSPHRASE")])
    result = run(ops)
    assert result.returncode == 1 and message in result.stderr


@pytest.mark.parametrize(("secret", "environment", "event", "message"), [
    ("CI_BOOTSTRAP_TOKEN", "ci-bootstrap", "push", None),
    ("CI_BOOTSTRAP_TOKEN", "deploy", "push", "secret CI_BOOTSTRAP_TOKEN does not belong to environment deploy"),
    ("CI_BOOTSTRAP_TOKEN", "ci-bootstrap", "pull_request_target",
     "mutating environment ci-bootstrap must not run on pull_request_target"),
    ("OPS_RECEIPTS_DEPLOY_KEY", "ops-receipts", "push", None),
    ("OPS_RECEIPTS_DEPLOY_KEY", "deploy-check", "push", "secret OPS_RECEIPTS_DEPLOY_KEY does not belong to environment deploy-check"),
    ("OPS_RECEIPTS_DEPLOY_KEY", "ops-receipts", "pull_request_target",
     "mutating environment ops-receipts must not run on pull_request_target"),
    ("OPS_RECEIPTS_DEPLOY_KEY", "ops-receipts", "schedule", None),
    ("CI_BOOTSTRAP_TOKEN", "ci-bootstrap", "schedule", "mutating environment ci-bootstrap must not run on schedule"),
], ids=["own-environment", "other-environment", "pull-request",
        "receipts-own-environment", "receipts-preview-environment", "receipts-pull-request",
        "receipts-schedule", "schedule"])
def test_single_purpose_credentials_stay_in_their_mutating_environment(ops, secret, environment, event, message):
    text = APPLY.replace("tofu-apply", environment).replace("push:", f"{event}:").replace("make apply", "gh secret set")
    text = text.replace("VULTR_API_KEY: ${{ secrets.VULTR_API_KEY }}", f"GH_TOKEN: ${{{{ secrets.{secret} }}}}")
    text = text.replace("          TF_VAR_state_passphrase: ${{ secrets.STATE_PASSPHRASE }}\n", "")
    workflow(ops, text, [entry(environment, secret)])
    result = run(ops)
    if message is None:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode == 1 and message in result.stderr


@pytest.mark.parametrize("command", ["make apply", 'public/scripts/ops-ci-tofu.sh apply "$T" plan.age "$D"',
                                     'public/scripts/ops-ci-tofu.sh destroy "$T" plan.age "$D"',
                                     'public/scripts/ops-ci-host.sh deploy "$T"'])
def test_trigger_rejects_apply_in_a_preview_environment(ops, command):
    workflow(ops, PREVIEW.replace("make plan", command), [entry("tofu-plan", "VULTR_API_KEY")])
    result = run(ops)
    assert result.returncode == 1
    assert "step 4 runs a mutating command in preview environment tofu-plan" in result.stderr


@pytest.mark.parametrize("command", ['public/scripts/ops-ci-tofu.sh destroy-plan "$T" plan.age',
                                     'public/scripts/ops-ci-tofu.sh plan "$T" plan.age'])
def test_trigger_accepts_a_saved_plan_preview(ops, command):
    workflow(ops, PREVIEW.replace("make plan", command), [entry("tofu-plan", "VULTR_API_KEY")])
    assert "mutating command" not in run(ops).stderr


def test_trigger_rejects_a_mutating_environment_on_pull_request_target(ops):
    text = PREVIEW.replace("tofu-plan", "deploy").replace("VULTR_API_KEY", "CI_SSH_PRIVATE_KEY")
    workflow(ops, text, [entry("deploy", "CI_SSH_PRIVATE_KEY")])
    result = run(ops)
    assert result.returncode == 1
    assert "mutating environment deploy must not run on pull_request_target" in result.stderr


def test_trigger_rejects_secrets_on_plain_pull_request(ops):
    workflow(ops, PREVIEW.replace("pull_request_target", "pull_request"), [entry("tofu-plan", "VULTR_API_KEY")])
    result = run(ops)
    assert result.returncode == 1 and "must not run on pull_request" in result.stderr


def test_preview_accepts_validated_pull_request_target(ops):
    workflow(ops, PREVIEW, [entry("tofu-plan", "VULTR_API_KEY")])
    result = run(ops)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(("change", "message"), [
    (lambda text: text.replace("      - run: python3 scripts/validate-ops-environments.py --root pr --pr \"$BASE\" \"$HEAD\"\n", ""),
     "step 3 uses a secret before validate-ops-environments.py --pr"),
    (lambda text: text.replace("          path: pr\n", ""), "step 2 checks out the pull request head over the trusted tree"),
], ids=["no-validation", "head-over-trusted-tree"])
def test_preview_rejects_unvalidated_pull_request_input(ops, change, message):
    workflow(ops, change(PREVIEW), [entry("tofu-plan", "VULTR_API_KEY")])
    result = run(ops)
    assert result.returncode == 1 and message in result.stderr


def test_catalog_gap_is_reported(ops):
    incomplete = entry("tofu-apply", "STATE_PASSPHRASE")
    del incomplete["expires_at"]
    workflow(ops, APPLY, [incomplete])
    result = run(ops)
    assert result.returncode == 1
    assert "catalog.json: no gh-environment entry for VULTR_API_KEY in tofu-apply" in result.stderr
    assert "catalog.json: STATE_PASSPHRASE in tofu-apply has no expires_at" in result.stderr


def classify(ops: Path, base: str, head: str) -> tuple[int, dict]:
    result = run(ops, "--pr", base, head)
    return result.returncode, json.loads(result.stdout)


def test_untrusted_input_previews_a_boolean_toggle(ops):
    base = git(ops, "rev-parse", "HEAD")
    head = commit(ops, {"config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS.replace("enable_hysteria = false", "enable_hysteria = true")})
    code, verdict = classify(ops, base, head)
    assert code == 0 and verdict["verdict"] == "preview"
    assert verdict["toggles"] == [{"path": "config/tfvars/upcloud/p0-upcloud.tfvars", "field": "enable_hysteria",
                                   "from": "false", "to": "true"}]


REQUEST = "schema_version: 1\nrequest_id: plan-p0\noperation: plan\ntargets: [upcloud/p0-upcloud]\n"


@pytest.mark.parametrize(("files", "toggles"), [
    ({"requests/plan-p0.yaml": REQUEST}, []),
    ({"requests/plan-p0.yaml": REQUEST,
      "config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS.replace("enable_hysteria = false", "enable_hysteria = true")},
     [{"path": "config/tfvars/upcloud/p0-upcloud.tfvars", "field": "enable_hysteria", "from": "false", "to": "true"}]),
], ids=["request-only", "request-and-toggle"])
def test_untrusted_input_previews_a_new_request(ops, files, toggles):
    base = git(ops, "rev-parse", "HEAD")
    head = commit(ops, files)
    code, verdict = classify(ops, base, head)
    assert code == 0 and verdict["verdict"] == "preview", verdict["reasons"]
    assert verdict["requests"] == ["requests/plan-p0.yaml"] and verdict["toggles"] == toggles


def test_untrusted_input_defers_a_changed_or_symlinked_request(ops):
    commit(ops, {"requests/plan-p0.yaml": REQUEST})
    base = git(ops, "rev-parse", "HEAD")
    edited = commit(ops, {"requests/plan-p0.yaml": REQUEST + "reason: edited\n"})
    code, verdict = classify(ops, base, edited)
    assert code == 1 and any("requests/plan-p0.yaml" in reason for reason in verdict["reasons"])
    (ops / "requests/linked-one.yaml").symlink_to("/etc/passwd")
    linked = commit(ops, {})
    code, verdict = classify(ops, edited, linked)
    assert code == 1 and verdict["requests"] == []


@pytest.mark.parametrize(("files", "reason"), [
    ({"config/inventories/current.ini": "[vpn]\np0 ansible_host=\"{{ lookup('pipe', 'id') }}\"\n"},
     "config/inventories/current.ini: changes outside cohort group membership need the operator's merge"),
    ({"config/inventories/current.ini": "[vpn]\np0 ansible_host=192.0.2.9\n", "config/known_hosts": "other key\n"},
     "config/known_hosts: changes to this path need the operator's merge"),
    ({"config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS.replace("ssh_port = 22", "ssh_port = 2222")},
     "field ssh_port needs the operator's merge"),
    ({"config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS.replace("enable_hysteria = false", 'enable_hysteria = "${file("x")}"')},
     "enable_hysteria must stay a plain boolean"),
    ({"config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS + "enable_backups = true\n"}, "lines were added or removed"),
    ({"config/tfvars/upcloud/new-node.tfvars": TFVARS}, "A change needs the operator's merge"),
    ({"config/tfvars/upcloud/p0-upcloud.tfvars": None}, "D change needs the operator's merge"),
    ({".sops.yaml": "creation_rules: []\n"}, ".sops.yaml: A change needs the operator's merge"),
    ({"config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS.replace("enable_hysteria = false", "enable_hysteria = true\rssh_port = 2222")},
     "control or non-ASCII bytes need the operator's merge"),
    ({"config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS.replace("enable_hysteria = false", "enable_hysteria = true\u2028ssh_port = 2222")},
     "control or non-ASCII bytes need the operator's merge"),
], ids=["jinja-inventory", "target-and-pin", "other-field", "non-boolean", "new-line", "new-target", "deletion", "recipients",
        "carriage-return", "unicode-separator"])
def test_untrusted_input_defers_everything_else(ops, files, reason):
    base = git(ops, "rev-parse", "HEAD")
    head = commit(ops, files)
    code, verdict = classify(ops, base, head)
    assert code == 1 and verdict["verdict"] == "defer" and verdict["toggles"] == []
    assert any(reason in line for line in verdict["reasons"]), verdict["reasons"]


COHORTS = "[vpn]\np0 ansible_host=192.0.2.1\np1 ansible_host=192.0.2.2\n\n[vpn-p0]\np0\n\n[vpn-p2-udp]\np1\n"


def test_untrusted_input_previews_a_cohort_move(ops):
    base = commit(ops, {"config/inventories/current.ini": COHORTS})
    head = commit(ops, {"config/inventories/current.ini": COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p1-web]\np0\n")})
    code, verdict = classify(ops, base, head)
    assert code == 0 and verdict["verdict"] == "preview", verdict["reasons"]
    assert verdict["cohorts"] == [{"path": "config/inventories/current.ini", "host": "p0", "from": "p0", "to": "p1-web"}]


@pytest.mark.parametrize(("inventory", "reason"), [
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-unprofiled]\np0\n"), "changes outside cohort group membership"),
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-../group_vars/vpn-p0]\np0\n"), "changes outside cohort group membership"),
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p0]\np0\n\n[vpn-p1-web]\np0\n"), "p0 must move from exactly one cohort"),
    (COHORTS.replace("[vpn-p2-udp]\np1\n", "[vpn-p2-udp]\np1\np9\n"), "p9 must move from exactly one cohort"),
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p1-web]\np0 ansible_host=192.0.2.9\n"), "changes outside cohort group membership"),
    (COHORTS.replace("p1 ansible_host=192.0.2.2", "p1 ansible_host=192.0.2.9"), "changes outside cohort group membership"),
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p1-web]\np0\n").replace("[vpn-p2-udp]\np1\n", "[vpn-p0]\np1\n"),
     "may move exactly one host"),
    (COHORTS + "\n[vpn-lab]\n", "may move exactly one host"),
    (COHORTS.replace("[vpn-p0]\n", "[vpn-p0] # c\n"), "a section header other than [name]"),
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p0]\np[0:1]\n"), "changes outside cohort group membership"),
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p0:vars]\np0\n"), "changes outside cohort group membership"),
], ids=["unprofiled-group", "path-traversal", "two-cohorts", "unknown-host", "host-variables-in-cohort", "host-variables",
        "swap", "empty-header", "commented-header", "range", "vars-section"])
def test_untrusted_input_defers_other_inventory_changes(ops, inventory, reason):
    base = commit(ops, {"config/inventories/current.ini": COHORTS})
    head = commit(ops, {"config/inventories/current.ini": inventory})
    code, verdict = classify(ops, base, head)
    assert code == 1 and verdict["verdict"] == "defer" and verdict["cohorts"] == []
    assert any(reason in line for line in verdict["reasons"]), verdict["reasons"]


@pytest.mark.parametrize(("inventory", "expected"), [
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p0]\n").replace("p1\n", "p1\np0\n"),
     COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p0]\n").replace("[vpn-p2-udp]\np1\n", "[vpn-p2-udp]\np0\np1\n")),
    (COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p0]\n") + "\n[vpn-p1-web]\np0\n",
     COHORTS.replace("[vpn-p0]\np0\n", "[vpn-p0]\n") + "\n[vpn-p1-web]\np0\n"),
], ids=["existing-group", "new-group"])
def test_preview_rebuilds_the_base_inventory_with_only_the_move(ops, tmp_path, inventory, expected):
    base = commit(ops, {"config/inventories/current.ini": COHORTS})
    head = commit(ops, {"config/inventories/current.ini": inventory})
    written = tmp_path / "current.ini"
    result = run(ops, "--pr", base, head, "--write-inventory", str(written))
    assert result.returncode == 0, result.stdout + result.stderr
    assert written.read_text() == expected


def test_preview_writes_the_base_inventory_for_a_request_only_change(ops, tmp_path):
    base = git(ops, "rev-parse", "HEAD")
    head = commit(ops, {"requests/plan-p0.yaml": REQUEST})
    written = tmp_path / "current.ini"
    assert run(ops, "--pr", base, head, "--write-inventory", str(written)).returncode == 0
    assert written.read_text() == "[vpn]\np0 ansible_host=192.0.2.1\n"


def test_untrusted_input_defers_a_symlinked_toggle_file_and_rename(ops):
    base = git(ops, "rev-parse", "HEAD")
    (ops / "config/tfvars/upcloud/p0-upcloud.tfvars").unlink()
    (ops / "config/tfvars/upcloud/p0-upcloud.tfvars").symlink_to("/etc/passwd")
    head = commit(ops, {})
    code, verdict = classify(ops, base, head)
    assert code == 1 and any("T change" in reason or "symlink" in reason for reason in verdict["reasons"])
    moved = commit(ops, {"config/tfvars/upcloud/p0-upcloud.tfvars": None, "config/tfvars/upcloud/renamed.tfvars": TFVARS})
    code, verdict = classify(ops, base, moved)
    assert code == 1 and verdict["verdict"] == "defer"


def test_untrusted_input_defers_a_head_that_does_not_descend_from_base(ops):
    base = git(ops, "rev-parse", "HEAD")
    git(ops, "checkout", "-q", "--orphan", "other")
    head = commit(ops, {"config/tfvars/upcloud/p0-upcloud.tfvars": TFVARS.replace("false", "true", 1)})
    code, verdict = classify(ops, base, head)
    assert code == 1 and "head does not descend from the trusted base" in verdict["reasons"]


def test_pin_must_be_reachable_from_public_main(ops, tmp_path):
    public = tmp_path / "public"
    public.mkdir()
    git(public, "init", "-q", "-b", "main")
    published = commit(public, {"README": "a\n"})
    git(public, "checkout", "-q", "-b", "fork")
    forked = commit(public, {"README": "b\n"})
    git(public, "checkout", "-q", "main")
    for revision, code in ((published, 0), (forked, 1)):
        (ops / "upstream.lock").write_text(f"repository=https://example.invalid/public\nrevision={revision}\n")
        result = run(ops, "--public-repo", str(public), "--public-ref", "main")
        assert result.returncode == code, result.stderr
    assert "upstream.lock: revision is not reachable from main of the public repository" in result.stderr
    base = git(ops, "rev-parse", "HEAD")
    head = commit(ops, {"upstream.lock": f"repository=https://example.invalid/public\nrevision={forked}\n"})
    result = run(ops, "--pr", base, head, "--public-repo", str(public), "--public-ref", "main")
    assert result.returncode == 1 and "not reachable" in json.loads(result.stdout)["reasons"][0]


PREVIEW_TEMPLATE = (ROOT / "templates/ops-repo/.github/workflows/pr-preview.yml").read_text()
PLAN_SECRETS = ["STATE_PASSPHRASE", "STATE_ACCESS_KEY_ID", "STATE_SECRET_ACCESS_KEY", "HCLOUD_TOKEN", "UPCLOUD_TOKEN",
                "VULTR_API_KEY", "SCW_ACCESS_KEY", "SCW_SECRET_KEY", "PORKBUN_API_KEY", "PORKBUN_SECRET_API_KEY", "TS_AUTHKEY"]


DRY_RUN_SECRETS = ["SOPS_AGE_KEY_PQ", "CI_SSH_PRIVATE_KEY", "TS_AUTHKEY"]
MERGE_TEMPLATE = (ROOT / "templates/ops-repo/.github/workflows/merge-execute.yml").read_text()


def test_merge_template_keeps_the_receipts_key_in_its_own_environment(ops):
    catalog = ([entry("deploy-check", name) for name in DRY_RUN_SECRETS] + [entry("ops-receipts", "OPS_RECEIPTS_DEPLOY_KEY")]
               + [entry("ops-secrets", "SOPS_AGE_KEY_PQ")]
               + [entry("tofu-plan", name) for name in PLAN_SECRETS]
               + [entry("tofu-apply", name) for name in PLAN_SECRETS + ["PLAN_AGE_KEY"]]
               + [entry("deploy", name) for name in DRY_RUN_SECRETS + ["STATE_PASSPHRASE", "STATE_ACCESS_KEY_ID",
                                                                       "STATE_SECRET_ACCESS_KEY"]])
    workflow(ops, MERGE_TEMPLATE, catalog)
    result = run(ops)
    assert result.returncode == 0, result.stderr
    leaked = MERGE_TEMPLATE.replace("          TARGET: ${{ matrix.item.target }}\n",
                                    "          TARGET: ${{ matrix.item.target }}\n"
                                    "          KEY: ${{ secrets.OPS_RECEIPTS_DEPLOY_KEY }}\n")
    workflow(ops, leaked, catalog)
    result = run(ops)
    assert result.returncode == 1
    assert "secret OPS_RECEIPTS_DEPLOY_KEY does not belong to environment deploy-check" in result.stderr
    ssh = MERGE_TEMPLATE.replace("          REQUEST: ${{ matrix.item.request }}\n        run: |\n          set -euo pipefail\n          \"$RUNNER",
                                 "          REQUEST: ${{ matrix.item.request }}\n          KEY: ${{ secrets.CI_SSH_PRIVATE_KEY }}\n"
                                 "        run: |\n          set -euo pipefail\n          \"$RUNNER")
    assert ssh != MERGE_TEMPLATE
    workflow(ops, ssh, catalog)
    result = run(ops)
    assert result.returncode == 1
    assert "secret CI_SSH_PRIVATE_KEY does not belong to environment ops-secrets" in result.stderr


def test_preview_template_keeps_plan_secrets_behind_classification(ops):
    workflow(ops, PREVIEW_TEMPLATE, [entry("tofu-plan", name) for name in PLAN_SECRETS]
             + [entry("deploy-check", name) for name in DRY_RUN_SECRETS])
    result = run(ops)
    assert result.returncode == 0, result.stderr
    stripped = PREVIEW_TEMPLATE.replace("validate-ops-environments.py --root ops --pr", "true --root ops --pr")
    workflow(ops, stripped)
    result = run(ops)
    assert result.returncode == 1
    assert "uses a secret before validate-ops-environments.py --pr" in result.stderr


SCHEDULED_TEMPLATE = (ROOT / "templates/ops-repo/.github/workflows/scheduled.yml").read_text()


def test_scheduled_template_runs_only_preview_checks_and_the_receipt(ops):
    catalog = ([entry("tofu-plan", name) for name in PLAN_SECRETS] + [entry("deploy-check", name) for name in DRY_RUN_SECRETS]
               + [entry("ops-receipts", "OPS_RECEIPTS_DEPLOY_KEY")])
    workflow(ops, SCHEDULED_TEMPLATE, catalog)
    result = run(ops)
    assert result.returncode == 0, result.stderr
    workflow(ops, SCHEDULED_TEMPLATE.replace("ops-ci-host.sh verify", "ops-ci-host.sh deploy"), catalog)
    result = run(ops)
    assert result.returncode == 1 and "runs a mutating command in preview environment deploy-check" in result.stderr
