"""Changed-file dependencies must never turn missing coverage into green CI."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml
from script_loader import load_script

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ci_selection", ROOT / "scripts/select-ci-checks.py"
)
selection = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selection)
FULL = selection.ALL_CHECKS - {"image-scan"}
JOBS = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]


def test_selected_engine_checks_run_through_the_required_reusable_workflow():
    workflow = yaml.load((ROOT / '.github/workflows/engine-interop.yml').read_text(), Loader=yaml.BaseLoader)
    assert 'workflow_call' in workflow['on']
    assert set(workflow['jobs']) == {'supported-client', 'release-archives'}
    assert JOBS['engine-interop']['uses'] == './.github/workflows/engine-interop.yml'
    assert JOBS['engine-interop']['needs'] == 'selection'
    assert JOBS['engine-interop']['if'] == "${{ fromJSON(needs.selection.outputs.checks)['engine-interop'] }}"
    assert 'engine-interop' in JOBS['required']['needs']


@pytest.mark.parametrize(
    "path,selected,unselected",
    [
        (
            "docs/backlog.md",
            {"vpnd-test", "vpnd-lint", "vpnd-install"},
            {"molecule", "tf-test", "go-helper"},
        ),
        (
            "vpnd/src/vpnd/__main__.py",
            {"vpnd-test", "vpnd-dependency", "vpnd-install"},
            {"ansible", "tf-policy"},
        ),
        (
            "ansible/roles/xray/tasks/enable.yml",
            {
                "ansible",
                "molecule",
                "molecule-full-stack",
                "molecule-failure-scenarios",
                "native-runtime",
                "transport-runtime-acceptance",
            },
            {"vpnd-test", "tf-test", "image-scan"},
        ),
        (
            "terraform/shared/cloud-init.yaml.tftpl",
            {"terraform", "tf-test", "tf-policy", "cloud-init", "native-runtime", "transport-runtime-acceptance"},
            {"molecule", "vpnd-test"},
        ),
        (
            "tools/probe-matrix-mtproto/main.go",
            {"go-helper"},
            {"molecule", "vpnd-test", "terraform"},
        ),
        (
            "contract/bundle-schema.json",
            {"contract-sync", "molecule", "vpnd-test", "engine-interop"},
            {"terraform"},
        ),
        (
            "secrets/prod.secrets.example.yaml",
            {"reproducible-build", "molecule", "native-runtime", "transport-runtime-acceptance", "vpnd-test", "engine-interop"},
            {"go-helper"},
        ),
        (
            "tests/unit/test_example.py",
            {"native-runtime", "transport-runtime-acceptance"},
            {"molecule", "vpnd-test", "tf-test"},
        ),
        ("tests/bats/example.bats", {"bats-test"}, {"molecule", "vpnd-test"}),
        ('tools/engine-interop.json', {'engine-interop'}, {'contract-sync', 'molecule', 'tf-test'}),
        (
            "ansible/roles/observability_control_plane/molecule/enabled/tasks/fixture-contract.yml",
            {"engine-interop", "molecule"},
            {"contract-sync", "tf-test"},
        ),
        (
            "images/debian13/Dockerfile",
            {"molecule", "image-scan"},
            {"vpnd-test", "terraform"},
        ),
        ("README.md", set(), {"molecule", "vpnd-test", "terraform", "go-helper"}),
        *(
            (path, set(), {"molecule", "native-runtime", "transport-native-acceptance", "vpnd-test", "terraform"})
            for path in (
                ".agents/skills/ponytail/SKILL.md",
                ".claude/skills/ponytail",
                "tests/CLAUDE.md",
                "ansible/roles/xray/CLAUDE.md",
                "terraform/AGENTS.md",
            )
        ),
        ("docs/measurements/CLAUDE.md", {"vpnd-test"}, {"molecule", "native-runtime"}),
    ],
)
def test_transitive_consumers_are_selected(path, selected, unselected):
    checks = selection.plan([path])["checks"]
    assert all(checks[name] for name in selected)
    assert all(not checks[name] for name in unselected)
    assert all(checks[name] for name in selection.ALWAYS)


@pytest.mark.parametrize(
    "path",
    [
        "scripts/decrypt-secrets.sh",
        "tests/fixtures/secrets-sample.yml",
        ".github/workflows/ci.yml",
        ".github/actions/setup-ci-python/action.yml",
        "Makefile",
        "requirements.txt",
        "requirements.yml",
        "mise.toml",
        "new-unmapped-component/source.py",
    ],
)
def test_shared_and_unknown_paths_force_every_check_except_the_image_scan(path):
    assert selected(selection.plan([path])) == FULL


@pytest.mark.parametrize("path", [
    "images/observability-kuma/package-lock.json",
    "images/molecule-debian13/Dockerfile",
    "ansible/roles/xray/molecule/default/molecule.yml",
    "ansible/molecule/full-stack/molecule.yml",
    "ansible/roles/observability_kuma/defaults/main.yml",
    ".github/workflows/image-scan.yml",
    "scripts/list-container-images.py",
    ".trivyignore",
])
def test_image_inputs_select_the_blocking_scan_in_every_plan_mode(path):
    graph = {"scripts/list-container-images.py": (set(), set())}.get
    for paths in ([path], ["README.md", path], [path, "new-unmapped-component/source.py"]):
        for consumers in (None, graph):
            needs = needs_for(paths, consumers)
            assert json.loads(needs["selection"]["outputs"]["checks"])["image-scan"]
            assert run_gate(needs).returncode == 0
            needs["image-scan"]["result"] = "failure"
            assert run_gate(needs).returncode != 0


@pytest.mark.parametrize("path", [
    "ansible/roles/xray/tasks/main.yml",
    "ansible/roles/xray/defaults/main.yml",
    "contract/bundle-schema.json",
    "secrets/prod.secrets.example.yaml",
    "requirements.txt",
    ".gitignore",
    ".github/workflows/ci.yml",
    "docs/images/diagram.md",
])
def test_other_changes_never_select_the_image_scan(path):
    assert "image-scan" not in selected(selection.plan([path]))


def test_a_script_graph_edge_alone_does_not_select_the_image_scan():
    graph = {"scripts/setup.sh": (set(), {"image-scan", "bats-test"})}.get
    assert selected(selection.plan(["scripts/setup.sh"], script_consumers=graph)) == selection.ALWAYS | {"bats-test"}


def test_every_inventory_source_is_an_image_input(monkeypatch):
    module = load_script("scripts/list-container-images.py")
    read, original = [], Path.read_text

    def recording(path, *args, **kwargs):
        read.append(path.relative_to(ROOT).as_posix())
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", recording)
        assert module.image_references(ROOT)
    assert read and all(map(selection.image_input, read))


@pytest.fixture(autouse=True)
def isolated_git_configuration(monkeypatch):
    for name in tuple(os.environ):
        if name.startswith("GIT_CONFIG_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def test_portable_unit_test_changes_skip_native_lanes_only_when_unreachable(tmp_path):
    units = tmp_path / "tests/unit"
    units.mkdir(parents=True)
    (tmp_path / "tests/native").mkdir()
    (tmp_path / "tests/native/runner.py").write_text("import test_runner_helper\n")
    (tmp_path / "Makefile").write_text("probe:\n\tpytest tests/unit/test_named_by_make.py\n")
    files = {
        "test_portable.py": "def test_ok():\n    pass\n",
        "test_marked.py": "import pytest\n@pytest.mark.native_runtime\ndef test_x():\n    pass\n",
        "test_lab_native.py": "from test_shared_helper import value\n",
        "test_shared_helper.py": "from test_transitive_helper import value\n",
        "test_transitive_helper.py": "value = 1\n",
        "test_runner_helper.py": "value = 2\n",
        "test_named_by_make.py": "def test_ok():\n    pass\n",
        "helper.py": "value = 3\n",
    }
    for name, text in files.items():
        (units / name).write_text(text)
    portable = selection.portable_unit_tests(tmp_path)
    assert portable == {"tests/unit/test_portable.py"}
    assert not selection.plan(["tests/unit/test_portable.py"], portable)["checks"]["native-runtime"]
    for name in [*files, "test_deleted.py", "fixtures/data.json"]:
        checks = selection.plan([f"tests/unit/{name}"], portable)["checks"]
        if name != "test_portable.py":
            assert checks["native-runtime"] and checks["transport-runtime-acceptance"], name
        assert checks["unit-tests"]
    live = selection.portable_unit_tests(ROOT)
    assert len(live) >= 100
    assert all("native_runtime" not in (ROOT / path).read_text() for path in live)
    assert "tests/unit/test_ci_dependency_selection.py" not in live
    assert "tests/unit/test_watchdog_templates.py" not in live
    assert "tests/unit/test_awg_device_binding.py" not in live


def test_pr_selection_skips_native_lanes_for_a_portable_test_edit(repo):
    (repo / "tests/unit").mkdir(parents=True)
    (repo / "tests/native").mkdir()
    (repo / "Makefile").write_text("all:\n")
    (repo / "tests/unit/test_portable.py").write_text("def test_ok():\n    pass\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "portable test")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "tests/unit/test_portable.py").write_text("def test_ok():\n    assert True\n")
    git(repo, "commit", "-qam", "edit portable test")
    result = selection.plan_from_git(repo, "pull_request", base)
    assert result["mode"] == "selected" and result["checks"]["unit-tests"]
    assert not planned(result) & NATIVE


def test_an_unknown_path_after_300_files_cannot_be_truncated_away():
    paths = [f"docs/page-{i}.md" for i in range(350)] + ["unknown/input"]
    assert selected(selection.plan(paths)) == FULL


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def selected(result):
    return {name for name, on in result["checks"].items() if on}


def planned(result):
    """Checks that a PR runs or leaves to the main run after its merge; they never overlap."""
    deferred = set(result.get("deferred", ()))
    assert deferred <= selection.AFTER_MERGE and not selected(result) & deferred
    return selected(result) | deferred


NATIVE = {"native-runtime", "transport-runtime-acceptance", "transport-native-acceptance"}


def test_pull_request_defers_all_affected_slow_checks(repo):
    base = git(repo, "rev-parse", "HEAD")
    (repo / "ansible/input.yml").write_text("changed\n")
    git(repo, "commit", "-qam", "role change")
    assert selection.plan(["ansible/input.yml"])["checks"]["native-runtime"]
    result = selection.plan_from_git(repo, "pull_request", base)
    assert result["checks"]["ansible"] and not selected(result) & selection.AFTER_MERGE
    assert set(result["deferred"]) == selection.AFTER_MERGE


def script_repo(repo):
    """A synthetic tree with one consumer of each kind."""
    files = {
        "Makefile": "TOOL := ./scripts/variable.sh\n# scripts/unused.sh is prose here\n"
                    "lint: build gen tsv inline alias\n\t$(TOOL)\nbuild:\n\tscripts/made.sh\n"
                    "audit:\n\tscripts/audited.sh\ngen: scripts/prereq.sh\n\tsh $<\n"
                    "tsv: LOCAL := scripts/tsv.sh\ntsv:\n\t$(LOCAL)\ninline: ; scripts/inline.sh\n"
                    "alias:\n\tscripts/alias.sh\nother alias:\n\ttrue\n"
                    "FILES := \\\n\tscripts/continued.sh\n"
                    "ifeq ($(shell scripts/global.sh),1)\nendif\n",
        ".github/workflows/ci.yml": "name: ci\njobs:\n  bats-test:\n    steps:\n      - run: make lint\n"
                                    "  selection:\n    steps:\n      - run: python3 scripts/gate.py\n"
                                    "  tf-test:\n    steps:\n      - uses: ./.github/actions/setup\n",
        ".github/actions/setup/action.yml": "runs:\n  steps:\n    - run: scripts/action.sh\n",
        "ansible/roles/x/tasks/main.yml": "- script: '{{ role_path }}/../../../scripts/{{ item }}'\n  loop: [role.sh]\n",
        "scripts/library.py": "value = 1\n",
        "scripts/tool.py": "import library\n",
        "terraform/main.tf": "# runs scripts/tool.py scripts/user.py scripts/rel/main.py\n",
        "scripts/pkg/__init__.py": "value = 1\n",
        "scripts/user.py": "import pkg\n",
        "scripts/rel/mod.py": "value = 1\n",
        "scripts/rel/main.py": "from .mod import value\n",
        "tests/unit/test_portable.py": "SCRIPT = 'scripts/tested.sh'\n",
        "tests/unit/test_engine_native.py": "SCRIPT = 'scripts/engine.sh'\nRUN = ['make', 'audit']\n",
        "scripts/tests/test_own.py": "SCRIPT = 'scripts/tested.sh'\n",
        "docs/page.md": "Run scripts/unused.sh.\n",
        "mise.toml": "# scripts/unused.sh\n",
        "other/consumer.txt": "scripts/unknown.sh\n",
    }
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    git(repo, "add", ".")
    return selection.script_graph(repo)


@pytest.mark.parametrize("script,expected", [
    ("unused.sh", (set(), set())),
    ("tested.sh", (set(), set())),
    ("role.sh", ({"ansible"}, set())),
    ("library.py", ({"terraform"}, set())),
    ("engine.sh", ({"native"}, set())),
    ("made.sh", ({"python-vpnd"}, {"bats-test"})),
    ("variable.sh", ({"python-vpnd"}, {"bats-test"})),
    ("prereq.sh", ({"python-vpnd"}, {"bats-test"})),
    ("tsv.sh", ({"python-vpnd"}, {"bats-test"})),
    ("inline.sh", ({"python-vpnd"}, {"bats-test"})),
    ("alias.sh", ({"python-vpnd"}, {"bats-test"})),
    ("continued.sh", None),
    ("pkg/__init__.py", ({"terraform"}, set())),
    ("rel/mod.py", ({"terraform"}, set())),
    ("audited.sh", ({"python-vpnd", "native"}, set())),
    ("action.sh", (set(), {"tf-test"})),
    ("gate.py", None),
    ("global.sh", None),
    ("unknown.sh", None),
    ("deleted.sh", (set(), set())),
])
def test_script_graph_follows_each_kind_of_consumer(repo, script, expected):
    assert script_repo(repo)(f"scripts/{script}") == expected


def test_changed_script_selects_its_consumers_or_full_ci():
    graph = {"scripts/a.sh": ({"terraform"}, {"bats-test"}), "scripts/b.sh": None}.get
    result = selection.plan(["scripts/a.sh", "scripts/tests/test_a.py"], script_consumers=graph)
    assert selected(result) == selection.ALWAYS | selection.CHECKS["terraform"] | NATIVE | {"bats-test"}
    assert selected(selection.plan(["scripts/a.sh", "scripts/b.sh"], script_consumers=graph)) == FULL
    assert selected(selection.plan(["scripts/a.sh"])) == FULL


def test_pull_request_uses_the_script_graph_and_main_does_not(repo):
    script_repo(repo)
    git(repo, "commit", "-qm", "tree")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "scripts/role.sh").write_text("true\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "script")
    result = selection.plan_from_git(repo, "pull_request", base)
    assert result["mode"] == "selected" and "molecule" in result["deferred"] and not result["checks"]["tf-test"]
    assert selected(selection.plan_from_git(repo, "push", base)) == FULL


def test_live_gate_scripts_keep_full_ci_and_a_role_script_selects_ansible():
    consumers = selection.script_graph(ROOT)
    assert consumers("scripts/select-ci-checks.py") is None
    assert consumers("scripts/check-ci-results.py") is None
    assert "ansible" in consumers("scripts/template_render.py")[0]


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "user.name", "CI test")
    (tmp_path / "ansible").mkdir()
    (tmp_path / "ansible/input.yml").write_text("original\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "initial")
    return tmp_path


def test_git_range_covers_all_commits_renames_and_deleted_paths(repo):
    base = git(repo, "rev-parse", "HEAD")
    (repo / "vpnd").mkdir()
    git(repo, "mv", "ansible/input.yml", "vpnd/renamed file\nwith newline")
    git(repo, "commit", "-qm", "move between consumers")
    (repo / "README.md").write_text("second commit\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "docs")
    result = selection.plan_from_git(repo, "pull_request", base)
    assert result["changed_files"] == 3
    assert {"molecule", "vpnd-test"} <= planned(result)
    assert "go-helper" not in planned(result)


@pytest.mark.parametrize(
    "event,base",
    [
        ("push", "HEAD"),
        ("workflow_dispatch", "HEAD"),
        ("pull_request", ""),
        ("pull_request", "0" * 40),
        ("pull_request", "f" * 40),
        ("pull_request", "--help"),
    ],
)
def test_full_run_when_event_or_history_cannot_authorize_selection(repo, event, base):
    unknown_change = event == "pull_request"
    assert planned(selection.plan_from_git(repo, event, base)) == (selection.ALL_CHECKS if unknown_change else FULL)


def test_empty_diff_and_nonancestor_base_force_full_run(repo):
    base = git(repo, "rev-parse", "HEAD")
    assert planned(selection.plan_from_git(repo, "pull_request", base)) == FULL
    (repo / "README.md").write_text("other branch\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "other branch")
    unrelated = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "--detach", base)
    assert planned(selection.plan_from_git(repo, "pull_request", unrelated)) == selection.ALL_CHECKS


def test_merge_checkout_compares_with_advanced_base_without_losing_pr_changes(repo):
    initial = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "base")
    (repo / "terraform").mkdir()
    (repo / "terraform/base.tf").write_text("# base-only change\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "advance base")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "pr", initial)
    (repo / "docs").mkdir()
    (repo / "docs/guide.md").write_text("PR documentation\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "PR change")
    git(repo, "checkout", "base")
    git(repo, "merge", "--no-ff", "-qm", "test PR merge", "pr")
    result = selection.plan_from_git(repo, "pull_request", base)
    assert result["changed_files"] == 1
    assert result["checks"]["vpnd-test"]
    assert not result["checks"]["terraform"]


def needs_for(paths, script_consumers=None):
    checks = selection.plan(paths, script_consumers=script_consumers)["checks"]
    return {
        "selection": {"result": "success", "outputs": {"checks": json.dumps(checks)}},
        **{
            name: {"result": "success" if selected else "skipped"}
            for name, selected in checks.items()
        },
    }


def run_gate(needs):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/check-ci-results.py")],
        env={**os.environ, "NEEDS": json.dumps(needs)},
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.parametrize(
    "paths",
    [
        [".github/workflows/ci.yml"],
        ["docs/example.md"],
        ["ansible/roles/xray/tasks/enable.yml"],
    ],
)
def test_gate_accepts_success_and_only_planned_skips(paths):
    result = run_gate(needs_for(paths))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("outcome", ["failure", "cancelled", "skipped"])
def test_any_selected_failure_cancellation_or_unexpected_skip_blocks_merge(outcome):
    for name in JOBS["required"]["needs"]:
        needs = needs_for([".github/workflows/ci.yml", ".trivyignore"])
        needs[name]["result"] = outcome
        assert run_gate(needs).returncode != 0, name


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-selector",
        "failed-selector",
        "invalid-json",
        "missing-plan-job",
        "extra-plan-job",
        "non-boolean",
        "missing-result",
        "unselected-failure",
        "unexpected-success",
    ],
)
def test_malformed_or_inconsistent_plan_never_passes(mutation):
    needs = needs_for(["docs/example.md"])
    checks = json.loads(needs["selection"]["outputs"]["checks"])
    if mutation == "missing-selector":
        del needs["selection"]
    elif mutation == "failed-selector":
        needs["selection"]["result"] = "failure"
    elif mutation == "invalid-json":
        needs["selection"]["outputs"]["checks"] = "{}garbage"
    elif mutation == "missing-plan-job":
        del checks["molecule"]
    elif mutation == "extra-plan-job":
        checks["ghost"] = False
    elif mutation == "non-boolean":
        checks["molecule"] = "false"
    elif mutation == "missing-result":
        del needs["molecule"]
    elif mutation == "unselected-failure":
        needs["molecule"]["result"] = "failure"
    elif mutation == "unexpected-success":
        needs["molecule"]["result"] = "success"
    if mutation in {"missing-plan-job", "extra-plan-job", "non-boolean"}:
        needs["selection"]["outputs"]["checks"] = json.dumps(checks)
    assert run_gate(needs).returncode != 0


def test_workflow_and_planner_cover_the_same_complete_graph():
    checks = selection.plan([".github/workflows/ci.yml"])["checks"]
    assert set(checks) == set(JOBS) - {"required", "selection", "main-alert"}
    assert set(JOBS["required"]["needs"]) == set(JOBS) - {"required", "main-alert"}
    for name in set(checks) - set(selection.ALWAYS):
        assert JOBS[name]["needs"] == "selection"
        assert (
            JOBS[name]["if"]
            == "${{ fromJSON(needs.selection.outputs.checks)['" + name + "'] }}"
        )
        assert "continue-on-error" not in JOBS[name]
    assert JOBS["required"]["if"] == "always()"
    gate = JOBS["required"]["steps"][-1]
    assert gate["env"]["NEEDS"] == "${{ toJSON(needs) }}"
    assert gate["run"] == "python3 scripts/check-ci-results.py"


def test_selector_cli_writes_machine_outputs_and_explains_the_plan(repo, tmp_path):
    output = tmp_path / "github-output"
    summary = tmp_path / "github-summary"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/select-ci-checks.py")],
        cwd=repo,
        env={
            **os.environ,
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": str(summary),
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    checks = json.loads(output.read_text().split("checks=", 1)[1])
    assert {name for name, on in checks.items() if on} == FULL
    assert "Full CI" in summary.read_text()
    assert "| `image-scan` | Not affected |" in summary.read_text()


def merged_history(repo, shape="same", path="pr.txt"):
    """Create a PR head and the commit main received for it; return (pushed, head)."""
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "pr")
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text("pull request change\n")
    git(repo, "add", path)
    git(repo, "commit", "-qm", "PR change")
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "--detach", base)
    parent = base
    if shape == "stale":
        (repo / "main.txt").write_text("later main change\n")
        git(repo, "add", "main.txt")
        git(repo, "commit", "-qm", "advance main")
        parent = git(repo, "rev-parse", "HEAD")
    tree = git(repo, "rev-parse", f"{head}^{{tree}}")
    if shape == "tree":
        (repo / "pr.txt").write_text("different content\n")
        git(repo, "add", "pr.txt")
        tree = git(repo, "write-tree")
    pushed = git(repo, "commit-tree", tree, "-p", parent, "-m", "squash merge")
    PARENTS[pushed] = parent
    return pushed, head


PARENTS = {}
MAIN_TIP = "parent of the pushed commit"


def main_run(commit, **changes):
    return {"head_sha": commit, "event": "push", "head_branch": "main", "status": "completed",
            "conclusion": "success", **changes}


def fake_api(sha, head, pulls=None, pages=None, conclusion="success", verified=None):
    """Answer the GitHub REST reads with one merged PR and one full run by default."""
    merged = {"number": 5, "merged_at": "2026-10-24T00:00:00Z", "merge_commit_sha": sha,
              "base": {"ref": "main"}, "head": {"sha": head}}
    responses = {
        f"commits/{head}/pulls": [merged], "issues/5/events?per_page=100": [{"event": "merged"}],
        f"commits/{sha}/pulls": pulls if pulls is not None else [merged],
        f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={head}&status=success&per_page=20":
            {"workflow_runs": [{"id": 7, "head_sha": head, "conclusion": conclusion}]},
        "actions/workflows/ci.yml/runs?branch=main&per_page=100":
            {"workflow_runs": [main_run(verified or MAIN_TIP)]},
    }
    for page, body in (pages or {1: selective_jobs(*selection.JOB_NAMES)}).items():
        responses[f"actions/runs/7/jobs?filter=latest&per_page=100&page={page}"] = body
    def answer(path):
        body = json.loads(json.dumps(responses[path]))
        for run in body.get("workflow_runs", []) if isinstance(body, dict) else ():
            if run["head_sha"] == MAIN_TIP:
                run["head_sha"] = PARENTS[sha]
        return body
    return answer


def full_page(count, total):
    return {"total_count": total, "jobs": [{"name": f"job-{n}", "conclusion": "success"} for n in range(count)]}


@pytest.mark.parametrize("pages", ["one", "two"])
def test_main_push_reuses_a_full_successful_run_of_the_identical_tree(repo, pages):
    jobs = selective_jobs(*selection.JOB_NAMES)["jobs"]
    total = 100 + len(jobs)
    pages = None if pages == "one" else {1: full_page(100, total), 2: {"total_count": total, "jobs": jobs}}
    sha, head = merged_history(repo)
    result = selection.plan_from_git(repo, "push", "", sha=sha, api=fake_api(sha, head, pages=pages))
    assert result["mode"] == "reused"
    assert {name for name, selected in result["checks"].items() if selected} == selection.ALWAYS
    assert run_gate({"selection": {"result": "success", "outputs": {"checks": json.dumps(result["checks"])}},
                     **{name: {"result": "success" if selected else "skipped"}
                        for name, selected in result["checks"].items()}}).returncode == 0


def selective_jobs(*ran):
    """Jobs of a selective run: the given checks ran, every other selectable one was skipped."""
    return {"total_count": len(selection.JOB_NAMES) + 1, "jobs": [{"name": "gitleaks", "conclusion": "success"}] + [
        {"name": prefix + "x)", "conclusion": "success" if name in ran else "skipped"}
        for name, prefix in selection.JOB_NAMES.items()]}


VPND = ("vpnd-test", "vpnd-lint", "vpnd-install", "vpnd-dependency")


@pytest.mark.parametrize("path,ran,repeated", [
    ("docs/page.md", VPND, set()),
    ("docs/page.md", VPND[:-1], {"vpnd-dependency"}),
    ("ansible/role.yml", ("ansible",), selection.AFTER_MERGE),
    ("scripts/tool.sh", VPND, FULL - selection.ALWAYS - set(VPND)),
    ("scripts/tool.sh", FULL, set()),
    ("ansible/role.yml", ("ansible", "molecule", "molecule-full-stack", "molecule-failure-scenarios"), NATIVE),
    ("images/x/Dockerfile", FULL | {"image-scan"}, set()),
    ("images/x/Dockerfile", FULL, {"image-scan"}),
])
def test_main_push_repeats_only_what_the_selective_run_did_not_cover(repo, path, ran, repeated):
    sha, head = merged_history(repo, path=path)
    result = selection.plan_from_git(repo, "push", "", sha=sha,
                                     api=fake_api(sha, head, pages={1: selective_jobs(*ran)}))
    assert result["mode"] == "reused"
    assert selected(result) == selection.ALWAYS | repeated


def test_reuse_job_names_match_the_workflow():
    for name, prefix in selection.JOB_NAMES.items():
        job = JOBS[name]
        expected = job.get("name", name)
        expected = (expected.split("${{")[0] if "${{" in expected else
                    expected + (" / " if "uses" in job else " (" if "strategy" in job else ""))
        assert prefix == expected, name
    assert set(selection.JOB_NAMES) == selection.ALL_CHECKS - selection.ALWAYS


AFFECTED_BY_ROLE = {name for name, on in selection.plan(["ansible/role.yml"])["checks"].items() if on}


@pytest.mark.parametrize("case", ["tree", "stale", "no-pr", "two-prs", "unmerged", "other-base",
                                  "skipped-job", "failed-job", "partial-jobs", "no-run", "api-error", "retargeted", "other-base-run",
                                  "http-error", "unknown-head", "bad-sha", "dispatch"])
def test_main_push_repeats_every_affected_check_when_reuse_is_uncertain(repo, case):
    import http.client
    shape = case if case in {"tree", "stale"} else "same"
    sha, head = merged_history(repo, shape, "ansible/role.yml")
    merged = {"number": 5, "merged_at": "2026-10-24T00:00:00Z", "merge_commit_sha": sha,
              "base": {"ref": "main"}, "head": {"sha": head}}
    event, api = "push", fake_api(sha, head)
    if case == "no-pr":
        api = fake_api(sha, head, pulls=[])
    elif case == "two-prs":
        api = fake_api(sha, head, pulls=[merged, merged])
    elif case == "unmerged":
        api = fake_api(sha, head, pulls=[{**merged, "merged_at": None}])
    elif case == "other-base":
        api = fake_api(sha, head, pulls=[{**merged, "base": {"ref": "release"}}])
    elif case in {"skipped-job", "failed-job"}:
        outcome = "skipped" if case == "skipped-job" else "failure"
        api = fake_api(sha, head, pages={1: {"total_count": 2, "jobs": [
            {"name": "a", "conclusion": "success"}, {"name": "b", "conclusion": outcome}]}})
    elif case == "partial-jobs":
        api = fake_api(sha, head, pages={1: full_page(1, 120), 2: full_page(0, 120)})
    elif case in {"retargeted", "other-base-run"}:
        answer = api
        changed = {"issues/5/events?per_page=100": [{"event": "base_ref_changed"}]} if case == "retargeted" else {
            f"commits/{head}/pulls": [merged, {**merged, "base": {"ref": "topic"}}]}

        def api(path):
            return changed.get(path) or answer(path)
    elif case == "no-run":
        api = fake_api(sha, head, conclusion="failure")
    elif case in {"api-error", "http-error"}:
        error = OSError("network unavailable") if case == "api-error" else http.client.IncompleteRead(b"")

        def api(path):
            raise error
    elif case == "unknown-head":
        api = fake_api(sha, "f" * 40, pulls=[{**merged, "head": {"sha": "f" * 40}}])
    elif case == "bad-sha":
        sha = "HEAD"
    elif case == "dispatch":
        event = "workflow_dispatch"
    result = selection.plan_from_git(repo, event, "", sha=sha, api=api)
    if case in {"api-error", "http-error", "bad-sha", "dispatch", "tree", "stale"}:
        assert selected(result) == FULL
        assert result["mode"] == ("unverified" if case in {"tree", "stale"} else "full")
    elif case == "skipped-job":
        assert result["mode"] == "reused" and selected(result) == AFFECTED_BY_ROLE
    else:
        assert result["mode"] == "unverified" and selected(result) == AFFECTED_BY_ROLE


def test_changes_that_pass_alone_are_tested_together_on_main(repo):
    base = git(repo, "rev-parse", "HEAD")
    first = add_commit(repo, base, "ansible/role.yml", "first PR\n")
    git(repo, "checkout", "-q", "-B", "base")
    sha, head = merged_history(repo, "stale", "docs/page.md")
    result = selection.plan_from_git(repo, "push", "", sha=sha, api=fake_api(sha, head, verified=base))
    assert first != sha and result["mode"] == "unverified"
    assert AFFECTED_BY_ROLE | set(VPND) <= selected(result)


def test_main_push_without_a_reusable_run_leaves_the_image_scan_to_its_pull_request(repo):
    sha, head = merged_history(repo, path="images/x/Dockerfile")
    result = selection.plan_from_git(repo, "push", "", sha=sha, api=fake_api(sha, head, conclusion="failure"))
    assert result["mode"] == "unverified" and "image-scan" not in selected(result)


def test_unknown_pr_path_cannot_suppress_native_checks(repo):
    base = git(repo, "rev-parse", "HEAD")
    (repo / "unclassified").write_text("changed\n")
    git(repo, "add", "unclassified")
    git(repo, "commit", "-qm", "unknown path")
    assert planned(selection.plan_from_git(repo, "pull_request", base)) == FULL


def test_slow_checks_are_the_native_and_molecule_lanes():
    assert selection.AFTER_MERGE == NATIVE | {
        "molecule", "molecule-full-stack", "molecule-failure-scenarios"}
    assert not selection.AFTER_MERGE & selection.ALWAYS
    reusable = yaml.load((ROOT / ".github/workflows/_python-vpnd.yml").read_text(), Loader=yaml.BaseLoader)
    macos, linux = reusable["jobs"]["python"]["strategy"]["matrix"].split("||", 1)
    assert "inputs.macos && " in macos and "macos-15" in macos and "ubuntu" not in macos
    assert "macos" not in linux
    assert not [name for name, job in JOBS.items() if "macos" in name or job.get("with", {}).get("macos")]


def test_macos_lane_runs_outside_the_main_gate_and_reports_its_result():
    workflow = yaml.safe_load((ROOT / ".github/workflows/vpnd-macos.yml").read_text())
    triggers = workflow[True]
    assert set(triggers) == {"push", "schedule", "workflow_dispatch"} and triggers["push"]["branches"] == ["main"]
    for pattern in triggers["push"]["paths"]:
        assert (ROOT / pattern.removesuffix("/**")).exists(), pattern
    assert workflow["concurrency"]["cancel-in-progress"] is False
    lane, alert = workflow["jobs"]["vpnd"], workflow["jobs"]["alert"]
    assert lane["strategy"] == {"fail-fast": False, "matrix": {"command": ["test", "install"]}}
    assert lane["with"] == {"command": "${{ matrix.command }}", "macos": True}
    assert alert["needs"] == ["vpnd"] and alert["if"] == "${{ always() && github.ref == 'refs/heads/main' }}"
    assert alert["permissions"] == {"actions": "read", "contents": "read", "issues": "write"}
    assert alert["steps"][-1]["env"] == {"VPND_RESULT": "${{ needs.vpnd.result }}"}
    assert "lane: 'vpnd-macos'" in alert["steps"][-1]["with"]["script"]
    components, checks = selection.script_graph(ROOT)("scripts/install-vpnd.sh")
    assert "python-vpnd" in components and "terraform" not in components and not checks & {"tf-test", "contract-sync"}


def test_slow_linux_matrices_leave_runner_slots_for_pull_requests():
    slots = 0
    for name in selection.AFTER_MERGE - {"vpnd-macos"}:
        strategy = JOBS[name]["strategy"]
        (rows,) = strategy["matrix"].values()
        slots += min(len(rows), int(strategy.get("max-parallel", len(rows))))
    assert slots <= 14


def add_commit(repo, parent, path, content):
    """Commit one file on parent without a branch, as a merge to main does."""
    git(repo, "checkout", "-q", "--detach", parent)
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(content)
    git(repo, "add", path)
    git(repo, "commit", "-qm", path)
    return git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize("outcome", ["failure", "cancelled"])
def test_an_unverified_merge_hands_its_slow_checks_to_the_next_push(repo, outcome):
    verified = git(repo, "rev-parse", "HEAD")
    add_commit(repo, verified, "ansible/broken.yml", outcome)
    git(repo, "checkout", "-q", "-B", "base")
    sha, head = merged_history(repo, path="docs/page.md")
    pages = {1: selective_jobs(*VPND)}
    later = selection.plan_from_git(repo, "push", "", sha=sha, api=fake_api(sha, head, pages=pages, verified=verified))
    assert later["mode"] == "reused" and selection.AFTER_MERGE <= selected(later)
    alone = selection.plan_from_git(repo, "push", "", sha=sha, api=fake_api(sha, head, pages=pages))
    assert selected(alone) == selection.ALWAYS


@pytest.mark.parametrize("changes", [
    {"event": "pull_request"}, {"event": "schedule"}, {"head_branch": "topic"}, {"conclusion": "failure"},
    {"head_sha": "f" * 40}, {"head_sha": None}, {"head_sha": "self"},
])
def test_only_an_earlier_successful_main_run_verifies_history(repo, changes):
    sha, head = merged_history(repo)
    answer = fake_api(sha, head)
    run = main_run(PARENTS[sha], id=9, **changes)
    run["head_sha"] = sha if run["head_sha"] == "self" else run["head_sha"]

    def api(path):
        if "branch=main" in path:
            return {"workflow_runs": [run]}
        return {"total_count": 0, "jobs": []} if "/runs/9/" in path else answer(path)

    assert selection.last_verified_main(repo, sha, api)[0] is None
    assert selected(selection.plan_from_git(repo, "push", "", sha=sha, api=api)) == FULL


@pytest.mark.parametrize("outcome", ["failure", "cancelled", None])
def test_a_check_that_failed_outside_the_diff_repeats_until_it_passes(repo, outcome):
    sha, head = merged_history(repo, path="docs/page.md")
    answer = fake_api(sha, head, pages={1: selective_jobs(*VPND)})
    jobs = [{"name": selection.JOB_NAMES["molecule"] + "x)", "conclusion": outcome},
            {"name": selection.JOB_NAMES["go-helper"] + "x)", "conclusion": "success"}]

    def planned_with(runs, total=len(jobs)):
        def api(path):
            if "branch=main" in path:
                return {"workflow_runs": runs}
            return {"total_count": total, "jobs": jobs} if "/runs/9/" in path else answer(path)
        return selected(selection.plan_from_git(repo, "push", "", sha=sha, api=api))

    failed, verified = main_run("e" * 40, id=9, conclusion="failure"), main_run(PARENTS[sha])
    assert planned_with([failed, verified]) == selection.ALWAYS | {"molecule"}
    assert planned_with([verified, failed]) == selection.ALWAYS
    assert planned_with([failed, verified], total=3) == FULL
    jobs[0]["name"] = "contract-sync"
    assert "contract-sync" in planned_with([failed, verified])


def test_failed_main_runs_are_read_with_all_their_attempts():
    requested = []

    def api(path):
        requested.append(path)
        return {"workflow_runs": [main_run("e" * 40, id=9, conclusion="failure")], "total_count": 0, "jobs": []}

    selection.last_verified_main(ROOT, "f" * 40, api)
    assert "filter=all" in requested[1]


@pytest.mark.parametrize("attempt,reads", [("1", True), ("2", False)])
def test_a_repeated_main_run_gets_full_ci(monkeypatch, attempt, reads):
    seen = []
    monkeypatch.setattr(selection, "plan_from_git", lambda *args: seen.append(args[-1]) or selection.full_plan("x"))
    for name, value in {"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ATTEMPT": attempt}.items():
        monkeypatch.setenv(name, value)
    for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(name, raising=False)
    selection.main()
    assert (seen[0] is not None) is reads


def test_summary_names_the_checks_that_run_after_merge(repo, tmp_path):
    base = git(repo, "rev-parse", "HEAD")
    add_commit(repo, base, "ansible/role.yml", "changed\n")
    summary = tmp_path / "summary"
    subprocess.run([sys.executable, str(ROOT / "scripts/select-ci-checks.py")], cwd=repo, check=True,
                   capture_output=True, timeout=30,
                   env={**os.environ, "GITHUB_EVENT_NAME": "pull_request", "PR_BASE_SHA": base,
                        "GITHUB_OUTPUT": str(tmp_path / "output"), "GITHUB_STEP_SUMMARY": str(summary)})
    assert "| `molecule` | After merge |" in summary.read_text()
    assert "| `ansible` | Run |" in summary.read_text()
    assert "| `tf-test` | Not affected |" in summary.read_text()
