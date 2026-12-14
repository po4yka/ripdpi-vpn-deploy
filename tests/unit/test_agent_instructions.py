"""Agent instruction files keep one canonical copy of each fact.

Root: AGENTS.md is canonical and CLAUDE.md imports it. Below the root each
CLAUDE.md is canonical and AGENTS.md is a symlink to it. Skills live in
.agents/skills (the path Codex scans) and reach Claude Code through
.claude/skills symlinks. Paths the instructions cite must exist.
"""

import posixpath
import json
import re
import subprocess
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[2]
CANONICAL_SKILLS = ROOT / ".agents/skills"
CLAUDE_SKILLS = ROOT / ".claude/skills"
PORTABLE_FRONTMATTER = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
BACKTICK = re.compile(r"`([^`\s]+)`")
FILE_NAME = re.compile(r"/[^/]*\.[a-z][a-z0-9]*$")
RELATIVE = re.compile(r"`(\.\.?/[^`\s]+)")
MAX_ROOT_BYTES = 12_000


def _tracked(*patterns: str) -> list[str]:
    return subprocess.run(
        ["git", "ls-files", "--", *patterns], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()


def _skill_dirs() -> list[Path]:
    return sorted(path for path in CANONICAL_SKILLS.iterdir() if not path.name.startswith("."))


def test_root_claude_md_imports_the_canonical_agents_md() -> None:
    assert (ROOT / "CLAUDE.md").read_text().splitlines()[0] == "@AGENTS.md"
    assert not (ROOT / "AGENTS.md").is_symlink()


def test_agent_instructions_exist_only_at_the_root() -> None:
    nested = _tracked("*/CLAUDE.md", "*/AGENTS.md", "*DESIGN-NOTES.md")
    assert not nested, f"put a decision in docs/decisions/ and a rule in a test or lint, not in a folder note: {nested}"


def test_root_instructions_stay_within_the_always_loaded_budget() -> None:
    size = sum(len((ROOT / name).read_bytes()) for name in ("AGENTS.md", "CLAUDE.md"))
    assert size <= MAX_ROOT_BYTES, f"root instructions are {size} bytes (limit {MAX_ROOT_BYTES}); enforce a rule with a check instead"


def test_retired_skills_stay_out_of_the_tree() -> None:
    retired = {
        "mdtask", "mdtask-create", "mdtask-next", "openspec-apply-change", "openspec-archive-change",
        "openspec-explore", "openspec-propose", "openspec-sync-specs", "openspec-update-change",
        "repo-task-board", "sdd", "vpn-deploy", "vpn-bootstrap", "security-review", "ansible-role",
    }
    tracked = _tracked(".agents/skills", ".claude/skills", ".github/skills", "tools/tasking/generated-assets.lock.json")
    found = sorted(
        path for path in tracked
        if set(PurePosixPath(path).parts[2:3]) & retired
        or path.endswith((".openspec-target", "generated-assets.lock.json"))
    )
    assert not found, f"retired skills: use docs/specs/, docs/backlog.md and the runbooks in docs/ instead: {found}"


def test_skills_have_portable_frontmatter() -> None:
    for skill in _skill_dirs():
        text = (skill / "SKILL.md").read_text()
        assert text.startswith("---\n"), skill.name
        frontmatter = yaml.safe_load(text.split("---", 2)[1])
        assert frontmatter["name"] == skill.name and SKILL_NAME.fullmatch(skill.name), skill.name
        assert len(skill.name) <= 64, skill.name
        assert 0 < len(frontmatter["description"]) <= 1024, skill.name
        assert set(frontmatter) <= PORTABLE_FRONTMATTER, f"{skill.name}: {set(frontmatter) - PORTABLE_FRONTMATTER}"


def test_claude_skills_are_symlinks_to_canonical_skills() -> None:
    canonical = {skill.name for skill in _skill_dirs()}
    aliases = {}
    for alias in CLAUDE_SKILLS.iterdir():
        assert alias.is_symlink(), f"{alias.name}: author skills under .agents/skills, not .claude/skills"
        aliases[alias.name] = alias.readlink()
    assert aliases == {name: Path("../../.agents/skills") / name for name in canonical}


def _ignored(path: str) -> bool:
    return subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT).returncode == 0


def test_agent_instructions_reference_existing_paths() -> None:
    tracked = set(_tracked())
    tracked_dirs = {str(parent) for path in tracked for parent in PurePosixPath(path).parents if str(parent) != "."}
    top_level = {path.split("/")[0] for path in tracked if "/" in path}
    documents = _tracked("AGENTS.md", "CLAUDE.md", ".agents/skills/**/*.md")
    stale = []
    for document in documents:
        folder = PurePosixPath(document).parent
        text = (ROOT / document).read_text()
        for raw in {*BACKTICK.findall(text), *RELATIVE.findall(text)}:
            reference = re.sub(r":\d+(?:-\d+)?$|::\w+$", "", raw.rstrip(".,:;)"))
            if "/" not in reference or reference.startswith(("/", "http")):
                continue
            if re.search(r"[<>*{}$\[\]|~=@%]|\.\.\.|…", reference):
                continue
            reference = reference.rstrip("/")
            if reference.startswith(("./", "../")):
                candidates = [posixpath.normpath(str(base / reference)) for base in (folder, PurePosixPath("."))]
                if not any(c in tracked or c in tracked_dirs or _ignored(c) for c in candidates):
                    stale.append(f"{document}: {reference}")
                continue
            first = reference.split("/")[0]
            candidates = [reference] if first in top_level else []
            if str(folder / first) in tracked_dirs:
                candidates.append(str(folder / reference))
            if not candidates and FILE_NAME.search(reference):
                candidates = [str(base / reference) for base in (folder, *folder.parents, folder / "src")]
            if candidates and not any(
                candidate in tracked or candidate in tracked_dirs or _ignored(candidate) for candidate in candidates
            ):
                stale.append(f"{document}: {reference}")
    assert not stale, "stale path references:\n" + "\n".join(stale)


def test_skill_evaluation_cases_are_usable_and_reference_available_skills() -> None:
    """Dataset integrity only; independent evaluation observes actual decisions."""
    cases = json.loads((ROOT / "tests/fixtures/skill-evaluation-cases.json").read_text())
    names = {skill.name for skill in _skill_dirs()}
    identifiers = [case["id"] for case in cases]
    assert len(identifiers) == len(set(identifiers)) and identifiers
    for case in cases:
        assert set(case) == {"id", "skills", "request", "facts", "assessment"}
        assert case["request"].strip()
        assert set(case["skills"]) <= names
        for field in ("facts", "assessment"):
            assert case[field] and all(isinstance(item, str) and item.strip() for item in case[field])


def _agent_settings_violations(settings: dict) -> list[str]:
    """The tracked agent settings run with the operator's permissions: allow file rules only."""
    found = [f"key {key}" for key in settings if key not in {"$schema", "attribution", "permissions"}]
    permissions = settings.get("permissions", {})
    found += [f"permissions.{key}" for key in permissions if key not in {"allow", "deny"}]
    found += [
        f"allow {entry}"
        for entry in permissions.get("allow", [])
        if not re.fullmatch(r"(Edit|Read|Write)\(.+\)", entry)
    ]
    return found


def test_tracked_agent_settings_have_no_hooks_or_shell_allow_entries() -> None:
    settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    assert _agent_settings_violations(settings) == []

    base = {"attribution": {"commit": ""}, "permissions": {"allow": ["Edit(/README.md)"], "deny": ["Read(.env)"]}}
    assert _agent_settings_violations(base) == []
    hook = {"PreToolUse": [{"hooks": [{"type": "command", "command": "true"}]}]}
    assert _agent_settings_violations({**base, "hooks": hook}) == ["key hooks"]
    assert _agent_settings_violations({**base, "statusLine": {"type": "command", "command": "true"}}) == ["key statusLine"]
    for entry in ("Bash(git push:*)", "Bash", "PowerShell(*)", "mcp__terminal__run_in_terminal"):
        shell = {**base, "permissions": {"allow": ["Edit(/README.md)", entry]}}
        assert _agent_settings_violations(shell) == [f"allow {entry}"]
    bypass = {**base, "permissions": {"defaultMode": "bypassPermissions"}}
    assert _agent_settings_violations(bypass) == ["permissions.defaultMode"]
