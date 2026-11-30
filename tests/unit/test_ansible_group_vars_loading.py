"""Playbooks must load the canonical profile variables before convergence."""

import json
import shutil
import subprocess
from pathlib import Path

from jinja2 import Environment, nodes
import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]


def test_playbook_directory_exposes_canonical_group_vars(tmp_path):
    ansible_inventory = shutil.which("ansible-inventory")
    if ansible_inventory is None:
        pytest.skip("ansible-inventory is not installed")

    group_vars = ROOT / "ansible/playbooks/group_vars"
    assert group_vars.is_symlink()
    assert group_vars.resolve() == ROOT / "ansible/group_vars"

    inventory = tmp_path / "inventory.ini"
    inventory.write_text("[vpn-p1-web]\np1-test\n")
    result = subprocess.run(
        [
            ansible_inventory,
            "-i",
            str(inventory),
            "--playbook-dir",
            str(ROOT / "ansible/playbooks"),
            "--host",
            "p1-test",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    profile = json.loads(result.stdout)["vpn"]
    assert profile["enable_xray_reality"] is False
    assert profile["enable_nginx_xhttp"] is True
    assert profile["enable_geodata"] is False


class _AnsibleYamlLoader(yaml.SafeLoader):
    pass


_AnsibleYamlLoader.add_multi_constructor(
    "!",
    lambda loader, _suffix, node: loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else None,
)
_CONDITIONAL_KEYS = {"when", "failed_when", "changed_when", "until", "that"}


def _jinja_sources(path: Path):
    """Yield each Jinja source in a consumer file; bare conditionals are wrapped as expressions."""
    if path.suffix == ".j2":
        yield path.read_text()
        return

    def walk(value, conditional):
        if isinstance(value, str):
            if conditional and "{{" not in value and "{%" not in value:
                yield "{{ (" + value + ") }}"
            else:
                yield value
        elif isinstance(value, dict):
            for key, item in value.items():
                yield from walk(item, key in _CONDITIONAL_KEYS)
        elif isinstance(value, list):
            for item in value:
                yield from walk(item, conditional)

    yield from walk(yaml.load(path.read_text(), Loader=_AnsibleYamlLoader), False)


def _vpn_key(node):
    """Return the key of a static `vpn.<key>`, `vpn['<key>']` or `(vpn | default(...)).<key>` read."""
    base = node.node if isinstance(node, (nodes.Getattr, nodes.Getitem)) else None
    if isinstance(base, nodes.Filter) and base.name == "default":
        base = base.node
    if not (isinstance(base, nodes.Name) and base.name == "vpn"):
        return None
    if isinstance(node, nodes.Getattr):
        return node.attr
    return node.arg.value if isinstance(node.arg, nodes.Const) else None


_NO_DEFAULT = object()
_NON_LITERAL = object()


def _vpn_reads(tree):
    """Yield (key, default) for each vpn read; default is _NO_DEFAULT when unguarded."""
    defaults = {}
    for node in tree.find_all(nodes.Filter):
        if node.name in ("default", "d") and node.node is not None and _vpn_key(node.node):
            defaults[id(node.node)] = node.args[0] if node.args else nodes.Const("")
    for node in tree.find_all(nodes.Test):
        if node.name == "defined" and _vpn_key(node.node):
            defaults[id(node.node)] = None
    for node in tree.find_all(nodes.Call):
        callee = node.node
        if (
            isinstance(callee, nodes.Getattr)
            and callee.attr == "get"
            and _vpn_key(callee)
            and node.args
            and isinstance(node.args[0], nodes.Const)
        ):
            defaults[id(callee)] = None
            yield node.args[0].value, node.args[1] if len(node.args) > 1 else nodes.Const(None)
    for node in (*tree.find_all(nodes.Getattr), *tree.find_all(nodes.Getitem)):
        key = _vpn_key(node)
        if key is None:
            continue
        default = defaults.get(id(node), _NO_DEFAULT)
        if default is None:
            continue
        yield key, default


def _literal(node):
    if node is _NO_DEFAULT:
        return node
    try:
        return node.as_const()
    except nodes.Impossible:
        return _NON_LITERAL


def test_vpn_reads_resolve_to_all_yml_for_hosts_whose_profile_omits_the_key():
    """A profile's `vpn` map replaces all.yml's as a whole (no hash merge).

    A key that a profile omits therefore reaches its hosts as the consumer's
    `| default(...)` literal, not as the all.yml value. That literal must equal
    the all.yml value, or a change in all.yml silently skips those hosts. A
    disagreeing literal is allowed only for keys that every profile sets: role
    Molecule scenarios supply partial maps and rely on those role literals.
    """
    all_vpn = yaml.safe_load((ROOT / "ansible/group_vars/all.yml").read_text())["vpn"]
    profiles = {
        path.name: yaml.safe_load(path.read_text())["vpn"]
        for path in sorted((ROOT / "ansible/group_vars").glob("vpn-*.yml"))
    }
    assert profiles
    environment = Environment(extensions=["jinja2.ext.do", "jinja2.ext.loopcontrols"], autoescape=True)

    failures = []
    reads = 0
    for directory in ("ansible/playbooks", "ansible/roles"):
        for path in sorted((ROOT / directory).rglob("*")):
            relative = path.relative_to(ROOT)
            if "molecule" in relative.parts or path.suffix not in (".yml", ".yaml", ".j2") or not path.is_file():
                continue
            for source in _jinja_sources(path):
                if "vpn" not in source:
                    continue
                for key, default in _vpn_reads(environment.parse(source)):
                    reads += 1
                    value = _literal(default)
                    if key not in all_vpn:
                        if value is _NO_DEFAULT:
                            failures.append(f"{relative}: vpn.{key} is not in all.yml and has no default")
                        continue
                    omitting = sorted(name for name, vpn in profiles.items() if key not in vpn)
                    if not omitting or value is _NO_DEFAULT:
                        continue
                    expected = all_vpn[key]
                    if value is _NON_LITERAL or type(value) is not type(expected) or value != expected:
                        shown = "a non-literal" if value is _NON_LITERAL else repr(value)
                        failures.append(
                            f"{relative}: vpn.{key} defaults to {shown}, all.yml has {expected!r}; "
                            f"omitted by {', '.join(omitting)}"
                        )
    assert reads > 100
    assert sorted(set(failures)) == []
