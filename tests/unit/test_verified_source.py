"""A commit without complete CI on main must not reach a permanent node unnoticed."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts/check-verified-source.py"
NOTIFIER = ROOT / "scripts/notify-main-ci.cjs"
HARNESS = """
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const calls = [];
const issues = {listForRepo: 'issues'};
for (const method of ['create', 'createComment', 'update']) {
  issues[method] = async args => {calls.push({method, ...args});};
}
const repos = {getBranch: async () => ({data: {commit: {sha: input.tip}}})};
const actions = {listWorkflowRuns: async args => ({data: {workflow_runs:
  args.workflow_id === 'vpnd-macos.yml' && args.branch === 'main' && args.status === 'completed' ? input.finished : []}})};
const github = {rest: {actions, issues, repos}, paginate: async () => input.issues};
const context = {repo: {owner: 'maintainer', repo: 'example'}, sha: 'abc', runId: 7,
                 serverUrl: 'https://example.test'};
const core = {info: () => {}, warning: () => {}};
require(process.argv[1])({github, context, core, result: input.result, lane: input.lane})
  .then(() => console.log(JSON.stringify(calls)))
  .catch(error => {console.error(error.message); process.exitCode = 1;});
"""


@pytest.fixture
def checkout(tmp_path):
    repo, binary = tmp_path / "repo", tmp_path / "bin"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy(GATE, repo / "scripts")
    binary.mkdir()
    for command in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                     "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "source"]):
        subprocess.run(["git", *command], cwd=repo, check=True, capture_output=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True,
                          text=True).stdout.strip()

    def gate(response=None, environment="prod", **values):
        gh = binary / "gh"
        gh.write_text("#!/bin/sh\nexit 1\n" if response is None
                      else "#!/bin/sh\ncat <<'EOF'\n" + response + "\nEOF\n")
        gh.chmod(0o700)
        env = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "DEPLOY_"))}
        return subprocess.run([sys.executable, str(repo / "scripts" / GATE.name)], cwd=tmp_path, capture_output=True, text=True, timeout=30,
                              env={**env, "PATH": f"{binary}{os.pathsep}{os.environ['PATH']}",
                                   "VERIFIED_SOURCE_ENV": environment, **values})

    return head, gate


def runs(head, **changes):
    return json.dumps({"workflow_runs": [{"head_sha": head, "event": "push", "head_branch": "main",
                                          "conclusion": "success", **changes}]})


def test_verified_commit_is_admitted(checkout):
    head, gate = checkout
    assert gate(runs(head)).returncode == 0
    assert gate(runs(head, event="workflow_dispatch")).returncode == 0


@pytest.mark.parametrize("changes", [
    {"head_sha": "f" * 40}, {"event": "pull_request"}, {"head_branch": "topic"}, {"conclusion": "failure"},
])
@pytest.mark.parametrize("environment", ["prod", "canary", "green", "", "prod-staging", "stagingx", "prod staging-two"])
def test_unverified_commit_is_refused(checkout, changes, environment):
    head, gate = checkout
    result = gate(runs(head, **changes), environment)
    assert result.returncode == 1 and "refused" in result.stderr


@pytest.mark.parametrize("response", [None, "not json", "[]", "{}", '{"workflow_runs": null}'])
def test_unreadable_evidence_is_refused(checkout, response):
    assert checkout[1](response).returncode == 1


def test_only_the_exact_commit_overrides_the_gate(checkout):
    head, gate = checkout
    result = gate(DEPLOY_UNVERIFIED_SOURCE=head)
    assert result.returncode == 0 and "WARNING" in result.stderr
    for value in ("1", "yes", head[:12], "f" * 40):
        assert gate(DEPLOY_UNVERIFIED_SOURCE=value).returncode == 1


@pytest.mark.parametrize("environment", ["staging", "staging-two", "ci-p0", "staging ci-p0"])
def test_disposable_environments_accept_unmerged_sources(checkout, environment):
    assert checkout[1](environment=environment).returncode == 0


def test_deploy_and_blue_green_check_the_source_before_they_act():
    deploy = (ROOT / "Makefile").read_text().split("\ndeploy:\n", 1)[1].split("\n\n", 1)[0].splitlines()
    assert deploy == ["\t@python3 scripts/check-verified-source.py", "\t@python3 scripts/deploy-controller.py deploy"]
    script = (ROOT / "scripts/blue-green.sh").read_text()
    gate = script.index("scripts/check-verified-source.py")
    assert gate < script.index('sops --decrypt "$SOPS_FILE"') and gate < script.index("provision_green() {")


def test_monitoring_deploy_and_fleet_rotation_check_the_source():
    recipe = (ROOT / "Makefile").read_text().split("\nobservability-deploy:\n", 1)[1]
    assert recipe.startswith("\t@python3 scripts/check-verified-source.py\n")
    rotation = (ROOT / "scripts/fleet_rotation.py").read_text()
    preflight = rotation.split("def preflight_rotation(", 1)[1].split("\n\n\n", 1)[0]
    assert "require_verified_source(entry, root)" in preflight


def notify(result, issues=(), tip="abc", **lane):
    done = subprocess.run(["node", "-e", HARNESS, str(NOTIFIER)], text=True, capture_output=True, timeout=15,
                          input=json.dumps({"result": result, "issues": list(issues), "tip": tip, **lane}))
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


ISSUE = {"number": 5, "title": "Main failed its checks after merge", "body": "<!-- main-ci-red -->"}


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", ""])
def test_red_main_keeps_one_owner_issue(result):
    created, = notify(result)
    assert created["method"] == "create" and created["assignees"] == ["maintainer"]
    updated, = notify(result, [ISSUE])
    assert updated["method"] == "update" and updated["issue_number"] == 5 and "state" not in updated


def test_green_main_closes_only_its_own_issue():
    assert [call["method"] for call in notify("success", [ISSUE])] == ["createComment", "update"]
    assert notify("success", [ISSUE])[1]["state"] == "closed"
    assert notify("success", [{**ISSUE, "title": "Other"}, {**ISSUE, "pull_request": {}}]) == []


def test_run_of_an_old_commit_leaves_the_alert_alone():
    assert notify("success", [ISSUE], tip="newer") == notify("failure", tip="newer") == []


def test_macos_lane_keeps_its_own_issue_and_follows_its_newest_run():
    lane = {"lane": "vpnd-macos", "finished": [], "tip": "newer"}
    created, = notify("failure", [ISSUE], **lane)
    assert created["method"] == "create" and created["title"] != ISSUE["title"]
    own = {"number": 6, "title": created["title"], "body": created["body"]}
    updated, = notify("cancelled", [ISSUE, own], **lane)
    assert updated["issue_number"] == 6 and "state" not in updated
    assert [call["issue_number"] for call in notify("success", [ISSUE, own], **lane)] == [6, 6]
    assert notify("success", [own]) == []
    lane["finished"] = [{"id": 8, "conclusion": "cancelled"}, {"id": 6, "conclusion": "success"}]
    assert len(notify("failure", [own], **lane)) == 1
    lane["finished"] = [{"id": 8, "conclusion": "success"}]
    assert notify("failure", [own], **lane) == []


def test_ops_repository_deploy_can_read_the_evidence():
    template = yaml.safe_load((ROOT / "templates/ops-repo/.github/workflows/merge-execute.yml").read_text())
    step, = [step for job in template["jobs"].values() for step in job.get("steps", [])
             if "ops-ci-host.sh deploy" in step.get("run", "")]
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"


def test_alert_runs_on_main_after_every_outcome():
    job = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]["main-alert"]
    assert job["needs"] == ["required"]
    assert job["if"] == ("${{ always() && github.event_name != 'pull_request' && "
                         "github.ref == 'refs/heads/main' }}")
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert job["steps"][-1]["env"] == {"REQUIRED_RESULT": "${{ needs.required.result }}"}
