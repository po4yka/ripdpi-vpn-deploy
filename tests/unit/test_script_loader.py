"""The shared loader gives each test its own copy of a hyphenated script."""
from __future__ import annotations

import sys

from script_loader import load_script

SCRIPT = "scripts/list-container-images.py"


def test_each_load_is_a_separate_module_that_is_not_registered() -> None:
    first = load_script(SCRIPT)
    second = load_script(SCRIPT)
    first.image_references = None

    assert second is not first
    assert callable(second.image_references)
    assert first.__name__ == "list_container_images"
    assert sys.modules.get("list_container_images") is not first


def test_register_puts_the_module_in_sys_modules_under_its_name() -> None:
    try:
        module = load_script(SCRIPT, name="script_loader_registered_probe", register=True)
        assert sys.modules["script_loader_registered_probe"] is module
    finally:
        sys.modules.pop("script_loader_registered_probe", None)
