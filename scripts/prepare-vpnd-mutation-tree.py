#!/usr/bin/env python3
"""Preserve repository-relative paths in mutmut's generated execution tree."""

import shutil
import sys
import tomllib
from pathlib import Path

import tomli_w


def prepare(root):
    package = root / "vpnd/pyproject.toml"
    metadata = tomllib.loads(package.read_text())
    configuration = metadata["tool"]["mutmut"]
    selected = configuration["source_paths"]
    patterns = []
    for value in selected:
        path = Path(value)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("mutation source paths must stay inside vpnd")
        source = root / "vpnd" / path
        if not source.exists():
            raise ValueError("mutation source input is missing")
        patterns.append(path.as_posix() + ("/*" if source.is_dir() else ""))
    ignored = []
    for name in ("test_delivery_installer.py", "test_delivery_builder.py"):
        if (root / "vpnd/tests" / name).exists():
            ignored.append(f"--ignore=vpnd/tests/{name}")
    copied = [
        "vpnd/tests",
        "vpnd/config",
        "vpnd/templates",
        "vpnd/pyproject.toml",
        "vpnd/requirements.txt",
        "scripts",
        "docs",
        "tests/fixtures",
    ]
    if any(not (root / path).exists() for path in copied):
        raise ValueError("required mutation input is missing")
    data = root / "vpnd/src/vpnd/data"
    data.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "vpnd/templates/recipient.html", data / "recipient.html")
    shutil.copytree(root / "docs", data / "docs", dirs_exist_ok=True)
    target = root / "pyproject.toml"
    if target.exists():
        raise ValueError("scratch root already has a project configuration")
    source_alias = root / "src"
    if source_alias.exists():
        raise ValueError("scratch root source projection already exists")
    source_alias.symlink_to("vpnd/src", target_is_directory=True)
    (root / "mutants/src").mkdir(parents=True, exist_ok=True)
    generated_package = root / "mutants/vpnd"
    generated_package.mkdir(parents=True, exist_ok=True)
    (generated_package / "src").symlink_to("../src", target_is_directory=True)
    target.write_text(
        tomli_w.dumps(
            {
                "project": metadata.get("project", {}),
                "tool": {
                    "mutmut": {
                        "source_paths": ["src/vpnd/"],
                        "only_mutate": patterns,
                        "also_copy": copied,
                        "pytest_add_cli_args": [
                            "-x",
                            "-q",
                            "-c",
                            "pyproject.toml",
                            *ignored,
                        ],
                        "pytest_add_cli_args_test_selection": ["vpnd/tests/"],
                        "timeout_multiplier": configuration.get(
                            "timeout_multiplier", 5.0
                        ),
                    },
                    "pytest": {
                        "ini_options": {
                            "testpaths": ["vpnd/tests"],
                            "pythonpath": ["src"],
                            "addopts": "-ra",
                        }
                    },
                },
            }
        )
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Expected one scratch repository path")
    prepare(Path(sys.argv[1]))
