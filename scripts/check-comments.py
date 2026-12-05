#!/usr/bin/env python3
"""Comment ratchet: refuse new source comments and record removals.

Comments are banned in tracked source. Decisions belong in docs/decisions/,
known shortcuts in docs/tasks/issues/. Existing comments are grandfathered by
a per-file line count in tests/comment-baseline.json that may only shrink.
Machine-read directives (noqa, shellcheck, yamllint, Rego METADATA, ...) are
not comments for this rule.

  python3 scripts/check-comments.py            # check against the baseline
  python3 scripts/check-comments.py --update   # lower the baseline after removals
  python3 scripts/check-comments.py --list [PATH...]  # print comments as JSON lines
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tokenize
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE = REPO_ROOT / "tests" / "comment-baseline.json"

EXCLUDED = re.compile(
    r"""(
      \.(md|json|snap|svg|png|gz|key|log|sum|lock|txt|gitkeep)$
    | (^|/)LICENSE$
    | (^|/)\.terraform\.lock\.hcl$
    | (^|/)requirements[^/]*\.in$
    | ^tests/snapshot/golden/
    | ^tests/fixtures/
    | (^|/)fixtures?/ | -fixture/ | \.fixture$
    | ^contract/
    | ^openspec/changes/archive/
    | ^docs/
    | ^\.agents/skills/ponytail[^/]*/
    | ^tests/bats/test_helper/
    | \.proptest-regressions$
    | (^|/)\.(git|docker|lychee|gitleaks|trivy)ignore$
    | ^ansible/roles/baseline/files/(sshd_bundle|sshd_migrate|sshd_ownership|sshd_transaction|baseline_sysctl)\.py$
    | ^ansible/roles/baseline/files/(module-policy-check\.py|unused-kernel-modules\.conf)$
    )""",
    re.X,
)

DIRECTIVE = re.compile(
    r"""^\s*(
      !                                   # shebang
    | -\*-.*-\*-                          # coding
    | (noqa|nosec|type:\s*ignore|pragma:|pylint:|mypy:|pyright:|isort:|fmt:\s*(on|off|skip))
    | shellcheck\s+(disable|enable|source|shell)=
    | yamllint\s+(disable|enable)
    | (gitleaks:allow|trivy:ignore|checkov:skip|tfsec:ignore|tflint-ignore|hadolint\s+ignore|zizmor:\s*ignore|codespell:ignore)
    | nolint | go: | (syntax|escape|check)=
    | renovate:
    | v?\d+(\.\d+)*[\w.+-]*$                # version a pin updater keeps beside a digest
    | jinja2:
    | vim?:
    | SPDX-License-Identifier
    | METADATA$
    )""",
    re.X,
)
ANSIBLE_MANAGED = re.compile(r"ansible_managed")

HASH_SUFFIXES = {
    "py", "sh", "bash", "bats", "yml", "yaml", "example", "tf", "hcl", "tftpl", "rego",
    "toml", "conf", "cfg", "ini", "service", "timer", "slice", "socket", "target",
    "nft", "env", "mk", "local", "upstream", "sources", "ansible-lint", "mdtaskrc",
    "proptest-regressions", "openspec-target",
}
SLASH_SUFFIXES = {"go", "js", "cjs", "mjs", "css", "xml"}


def tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO_ROOT, check=True, capture_output=True
    ).stdout
    return [p for p in out.decode().split("\0") if p]


def language(path: str, text: str) -> str | None:
    name = path.rsplit("/", 1)[-1]
    if name.endswith(".j2"):
        inner = language(path[:-3], "")
        return f"jinja+{inner or 'none'}"
    if name == "Makefile" or name.endswith(".mk"):
        return "make"
    if name.startswith("Dockerfile"):
        return "hash"
    if "." in name:
        suffix = name.rsplit(".", 1)[-1]
        if suffix == "py":
            return "python"
        if suffix in ("html", "htm"):
            return "html"
        if suffix in ("tf", "hcl", "tftpl"):
            return "hcl"
        if suffix in ("sh", "bash", "bats"):
            return "shell"
        if suffix in HASH_SUFFIXES:
            return "hash"
        if suffix in SLASH_SUFFIXES:
            return "slash"
        return None
    first = text.split("\n", 1)[0]
    if first.startswith("#!"):
        return "python" if "python" in first else "shell"
    return None


def _scan_line_hash(line: str, shell: bool) -> int | None:
    """Column of the first `#` that starts a comment, else None."""
    quote = None
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 2
                continue
            if c == quote:
                quote = None
        elif c == "\\":
            i += 2
            continue
        elif (c in "'\"" or (c == "`" and not shell)) and not (not shell and i and line[i - 1].isalnum()):
            quote = c
        elif c == "#":
            prev = line[i - 1] if i else " "
            if shell and prev in "${":
                pass
            elif prev.isspace() or i == 0 or prev in ";(":
                return i
        i += 1
    return None


RECIPE_PREFIX = re.compile(r"(?m)(?<=^\t)[@+-]+(?=\s*#)")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def hash_comments(text: str, shell: bool = False, hcl: bool = False) -> list[tuple[int, str, bool]]:
    found = []
    heredoc = None
    block = False
    for n, line in enumerate(text.splitlines(), 1):
        if heredoc:
            if line.strip() == heredoc:
                heredoc = None
            continue
        if hcl:
            stripped = line.lstrip()
            if block:
                found.append((n, stripped, True))
                if "*/" in line:
                    block = False
                continue
            if stripped.startswith("/*"):
                found.append((n, stripped, True))
                block = "*/" not in stripped
                continue
            if stripped.startswith("//"):
                found.append((n, stripped[2:], True))
                continue
        col = _scan_line_hash(line, shell)
        if hcl:
            slash = _slash_inline(line)
            if slash is not None and (col is None or slash < col):
                found.append((n, line[slash + 2 :], not line[:slash].strip()))
                line = line[:slash]
                col = None
        if col is not None:
            full = not line[:col].strip()
            found.append((n, line[col + 1 :], full))
            line = line[:col]
        if shell or hcl:
            m = HEREDOC.search(line)
            if m and "<<<" not in line:
                heredoc = m.group(2)
    return found


def python_comments(text: str) -> list[tuple[int, str, bool]]:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return hash_comments(text)
    lines = text.splitlines()
    found = []
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            row, col = tok.start
            full = not lines[row - 1][:col].strip()
            found.append((row, tok.string[1:], full))
    return found


def slash_comments(text: str) -> list[tuple[int, str, bool]]:
    found = []
    block = False
    for n, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if block:
            found.append((n, stripped, True))
            block = "*/" not in line
            continue
        if stripped.startswith("/*"):
            found.append((n, stripped, True))
            block = "*/" not in stripped[2:]
            continue
        if stripped.startswith("<!--"):
            found.append((n, stripped, True))
            continue
        idx = _slash_inline(line)
        if idx is not None:
            found.append((n, line[idx + 2 :], not line[:idx].strip()))
    return found


def _slash_inline(line: str) -> int | None:
    quote = None
    i = 0
    while i < len(line) - 1:
        c = line[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "'\"`":
            quote = c
        elif line.startswith("//", i) and (i == 0 or line[i - 1] != ":"):
            return i
        i += 1
    return None


HTML_COMMENT = re.compile(r"<!--(.*?)-->", re.S)
JINJA_COMMENT = re.compile(r"\{#-?(.*?)-?#\}", re.S)
JINJA_EXPR = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)


def _span_lines(text: str, pattern: re.Pattern) -> tuple[list[tuple[int, str, bool]], str]:
    found = []
    for m in pattern.finditer(text):
        start = text.count("\n", 0, m.start()) + 1
        body = m.group(1).split("\n")
        for k, piece in enumerate(body):
            found.append((start + k, piece, True))
    masked = pattern.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    return found, masked


def html_comments(text: str) -> list[tuple[int, str, bool]]:
    return _span_lines(text, HTML_COMMENT)[0]


def jinja_comments(text: str, inner: str) -> list[tuple[int, str, bool]]:
    found, rest = _span_lines(text, JINJA_COMMENT)
    rest = JINJA_EXPR.sub(lambda m: "x" * len(m.group(0).split("\n")[0]) + "\n" * m.group(0).count("\n"), rest)
    found += comments_for(inner, rest)
    return sorted(found)


def comments_for(lang: str, text: str) -> list[tuple[int, str, bool]]:
    if lang == "python":
        return python_comments(text)
    if lang == "shell":
        return hash_comments(text, shell=True)
    if lang == "hcl":
        return hash_comments(text, hcl=True)
    if lang == "make":
        return hash_comments(RECIPE_PREFIX.sub(lambda m: " " * len(m.group()), text))
    if lang == "hash":
        return hash_comments(text)
    if lang == "slash":
        return slash_comments(text)
    if lang == "html":
        return html_comments(text)
    if lang.startswith("jinja+"):
        inner = lang.split("+", 1)[1]
        if inner == "python":
            inner = "hash"
        return jinja_comments(text, inner if inner != "none" else "")
    return []


def is_directive(lineno: int, body: str) -> bool:
    if lineno == 1 and body.startswith("!"):
        return True
    return bool(DIRECTIVE.match(body) or ANSIBLE_MANAGED.search(body))


def file_comments(path: str) -> list[dict]:
    if EXCLUDED.search(path):
        return []
    full = REPO_ROOT / path
    if full.is_symlink() or not full.is_file():
        return []
    try:
        text = full.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []
    lang = language(path, text)
    if not lang:
        return []
    found = comments_for(lang, text)
    result = [
        {"path": path, "line": lineno, "full": full_line, "text": body.rstrip()}
        for lineno, body, full_line in found
        if not is_directive(lineno, body)
    ]
    if path.endswith(".rego"):
        result = _drop_rego_metadata(text, result)
    return result


def _drop_rego_metadata(text: str, comments: list[dict]) -> list[dict]:
    lines = text.splitlines()
    skip = set()
    i = 0
    while i < len(lines):
        if lines[i].strip() == "# METADATA":
            j = i + 1
            while j < len(lines) and lines[j].lstrip().startswith("#"):
                skip.add(j + 1)
                j += 1
            i = j
        i += 1
    return [c for c in comments if c["line"] not in skip]


def counts(paths: list[str]) -> dict[str, int]:
    result = {}
    for path in paths:
        n = len(file_comments(path))
        if n:
            result[path] = n
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--update", action="store_true", help="rewrite the baseline; refuses increases")
    parser.add_argument("--list", nargs="*", metavar="PATH", help="print comments as JSON lines")
    args = parser.parse_args()

    if args.list is not None:
        for path in args.list or tracked():
            for c in file_comments(path):
                print(json.dumps(c, ensure_ascii=False))
        return 0

    current = counts(tracked())
    if not BASELINE.exists():
        if not args.update:
            print(f"missing {BASELINE.relative_to(REPO_ROOT)}; create it with --update", file=sys.stderr)
            return 1
        BASELINE.write_text(json.dumps(dict(sorted(current.items())), indent=1) + "\n")
        return 0
    baseline = json.loads(BASELINE.read_text())
    grown = {p: (baseline.get(p, 0), n) for p, n in current.items() if n > baseline.get(p, 0)}
    shrunk = {p: (b, current.get(p, 0)) for p, b in baseline.items() if current.get(p, 0) < b}

    for path, (was, now) in sorted(grown.items()):
        print(f"{path}: {now} comment lines, baseline {was}. Comments are banned; "
              "move a decision to docs/decisions/ and a shortcut to a task.", file=sys.stderr)
    if grown:
        print("List them with: python3 scripts/check-comments.py --list " + " ".join(sorted(grown)), file=sys.stderr)
        return 1
    if args.update:
        BASELINE.write_text(json.dumps(dict(sorted(current.items())), indent=1) + "\n")
        print(f"baseline: {sum(current.values())} comment lines in {len(current)} files")
        return 0
    if shrunk:
        for path, (was, now) in sorted(shrunk.items()):
            print(f"{path}: {now} comment lines, baseline {was}", file=sys.stderr)
        print("Comments were removed; lock that in with: python3 scripts/check-comments.py --update", file=sys.stderr)
        return 1
    print(f"comments: {sum(current.values())} grandfathered lines in {len(current)} files, none new")
    return 0


if __name__ == "__main__":
    sys.exit(main())
