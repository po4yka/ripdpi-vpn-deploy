#!/usr/bin/env python3
"""Run actionlint 1.7.12 on an isolated copy with equivalent local uses paths."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import yaml


def fields(node, name):
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            if key.value == name:
                yield value


def references(document):
    for jobs in fields(document, "jobs"):
        for _, job in jobs.value:
            yield from fields(job, "uses")
            for steps in fields(job, "steps"):
                for step in steps.value:
                    yield from fields(step, "uses")


def translate(workflow):
    source = workflow.read_text()
    text = list(source)
    for node in references(yaml.compose(source, Loader=yaml.BaseLoader)):
        if not isinstance(node, yaml.ScalarNode) or not node.value.startswith("$/"):
            continue
        match = re.fullmatch(r"\$/(\.github/(actions/[\w-]+|workflows/[\w.-]+\.ya?ml))", node.value)
        if not match:
            raise ValueError(f"{workflow}: invalid self-repository reference {node.value}")
        target = Path(match[1])
        if match[2].startswith("actions/"):
            target /= "action.yml"
        if not target.is_file():
            raise ValueError(f"{workflow}: missing {target}")
        start = node.start_mark.index + int(node.style in ("'", '"'))
        if not source.startswith(node.value, start):
            raise ValueError(f"{workflow}: expected a literal uses path")
        text[start] = "."
    workflow.write_text("".join(text))


def main():
    github = Path(".github")
    if github.is_symlink() or any(path.is_symlink() for path in github.rglob("*")):
        raise ValueError("Workflow linting requires a self-contained .github tree")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / ".git").mkdir()
        mirror = shutil.copytree(github, root / github)
        for workflow in (mirror / "workflows").rglob("*"):
            if workflow.suffix in (".yml", ".yaml"):
                translate(workflow)
        return subprocess.run(["actionlint"], cwd=root, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
