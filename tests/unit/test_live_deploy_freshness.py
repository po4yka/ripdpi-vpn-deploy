"""A live deploy lane without recent evidence must turn red and keep one owner issue."""

import json
from pathlib import Path
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
CHECK = ROOT / "scripts/check-live-deploy-freshness.cjs"
STEP = "Bootstrap, deploy, prove and destroy one owned node"
HARNESS = """
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const calls = [];
const issues = {listForRepo: 'issues'};
for (const method of ['create', 'createComment', 'update']) {
  issues[method] = async args => {calls.push({method, ...args});};
}
const github = {
  rest: {issues, actions: {listWorkflowRuns: 'runs', listJobsForWorkflowRun: 'jobs'}},
  paginate: async (endpoint, args) => {
    if (endpoint === 'issues') return input.issues;
    if (endpoint === 'jobs') return input.jobs[args.run_id];
    calls.push({method: 'query', status: args.status, created: args.created, branch: args.branch});
    return input.runs.filter(run => run.status === args.status);
  },
};
const context = {repo: {owner: 'maintainer', repo: 'example'},
                 payload: {repository: {default_branch: 'main'}}};
const core = {info: () => {}, setFailed: message => calls.push({method: 'failed', message})};
require(process.argv[1])({github, context, core, now: Date.parse('2026-12-22T08:00:00Z')})
  .then(() => console.log(JSON.stringify(calls)))
  .catch(error => {console.error(error.message); process.exitCode = 1;});
"""


def run(number, *, status="success", event="schedule", branch="main"):
    return {"id": number, "status": status, "event": event, "head_branch": branch,
            "created_at": "2026-12-07T17:51:46Z", "html_url": f"https://example.test/runs/{number}"}


def deploy_job(completed, *, step="success", conclusion="success", distro="debian13"):
    return {"name": f"deploy ({distro}) / deploy", "conclusion": conclusion, "completed_at": completed,
            "steps": [{"name": STEP, "conclusion": step}]}


def execute(runs=(), jobs=None, issues=()):
    return subprocess.run(
        ["node", "-e", HARNESS, str(CHECK)], text=True, capture_output=True, check=False, timeout=15,
        input=json.dumps({"runs": list(runs), "jobs": jobs or {}, "issues": list(issues)}),
    )


def check(*args, **kwargs):
    result = execute(*args, **kwargs)
    assert result.returncode == 0, result.stderr
    calls = json.loads(result.stdout)
    assert all(call["created"] == ">=2026-11-07" and call["branch"] == "main"
               for call in calls if call["method"] == "query")
    return [call for call in calls if call["method"] != "query"]


@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
def test_recent_completed_deploy_is_fresh(event):
    assert check([run(1, event=event)], {1: [deploy_job("2026-12-12T08:00:00Z")]}) == []


@pytest.mark.parametrize("candidate,job", [
    (run(1), deploy_job("2026-12-12T07:59:59Z")),
    (run(1), deploy_job("2026-12-21T08:00:00Z", step="skipped")),
    (run(1), deploy_job("2026-12-21T08:00:00Z", conclusion="failure")),
    (run(1), deploy_job("2026-12-21T08:00:00Z", distro="ubuntu2404")),
    (run(1, event="pull_request"), deploy_job("2026-12-21T08:00:00Z")),
    (run(1, branch="topic"), deploy_job("2026-12-21T08:00:00Z")),
], ids=["old", "skipped-step", "failed-job", "optional-distro", "pull-request", "other-branch"])
def test_missing_or_old_evidence_is_red_and_opens_one_issue(candidate, job):
    created, failed = check([candidate], {1: [job]})
    assert created["method"] == "create" and created["assignees"] == ["maintainer"]
    assert failed["method"] == "failed"


def test_late_approval_counts_from_the_deploy_and_not_from_the_run_creation():
    assert check([run(1), run(2)], {1: [deploy_job("2026-12-21T08:00:00Z")],
                                    2: [deploy_job("2026-11-20T08:00:00Z")]}) == []


def test_unreadable_completion_time_fails_without_an_issue_write():
    result = execute([run(1)], {1: [deploy_job(None)]})
    assert result.returncode == 1 and "no valid completion time" in result.stderr


def test_repeated_stale_state_is_quiet_and_recovery_closes_the_issue():
    waiting = run(9, status="waiting")
    created, _ = check([waiting])
    assert "Waiting for approval since 2026-12-07T17:51:46Z" in created["body"]
    issue = {"number": 7, "title": created["title"], "body": created["body"]}
    assert [call["method"] for call in check([waiting], issues=[issue])] == ["failed"]
    assert [call["method"] for call in check([], issues=[issue])] == ["update", "failed"]
    comment, closed = check([run(1)], {1: [deploy_job("2026-12-21T08:00:00Z")]}, [issue])
    assert comment["method"] == "createComment"
    assert closed["method"] == "update" and closed["state"] == "closed" and closed["issue_number"] == 7


def test_check_reads_the_names_the_deploy_workflow_uses():
    shared = yaml.safe_load((WORKFLOWS / "ci-disposable-deploy.yml").read_text())["jobs"]
    assert list(shared) == ["deploy"] and "name" not in shared["deploy"]
    assert STEP in [step.get("name") for step in shared["deploy"]["steps"]]
    caller = yaml.safe_load((WORKFLOWS / "real-vps-deploy.yml").read_text())["jobs"]
    assert "name" not in caller["deploy"]
    source = CHECK.read_text()
    assert f"'{STEP}'" in source and "'deploy (debian13) / deploy'" in source


def test_check_needs_no_credentials_or_environment():
    text = (WORKFLOWS / "real-vps-deploy-freshness.yml").read_text()
    document = yaml.safe_load(text)
    assert "secrets." not in text
    assert set(document[True]) == {"schedule", "workflow_dispatch"}
    assert document["permissions"] == {}
    [job] = document["jobs"].values()
    assert "environment" not in job
    assert job["permissions"] == {"contents": "read", "actions": "read", "issues": "write"}
