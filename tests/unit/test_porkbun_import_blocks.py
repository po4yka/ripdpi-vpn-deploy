"""Porkbun adoption imports exactly the reviewed records and changes nothing."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from script_loader import load_script

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/porkbun-import-blocks.py"


def create(key, domain, rtype, content, subdomain="", ttl=600, prio=0):
    return {
        "address": f'porkbun_dns_record.this["{key}"]',
        "type": "porkbun_dns_record",
        "change": {"actions": ["create"], "before": None, "after": {
            "domain": domain, "subdomain": subdomain, "type": rtype, "content": content, "ttl": ttl, "prio": prio}},
    }


PLAN = {"resource_changes": [
    create("apex-a", "example.com", "A", "203.0.113.10"),
    create("www-cname", "example.com", "CNAME", "example.com", subdomain="www", ttl=3600),
]}
LIVE = {"example.com": [
    {"id": "101", "name": "example.com", "type": "A", "content": "203.0.113.10", "ttl": "600", "prio": "0"},
    {"id": "102", "name": "www.example.com", "type": "CNAME", "content": "example.com", "ttl": "3600", "prio": None},
    {"id": "103", "name": "example.com", "type": "TXT", "content": "provider-verification", "ttl": "600", "prio": "0"},
]}


def run(tmp_path, *args, plan=PLAN, live=LIVE):
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    (tmp_path / "live.json").write_text(json.dumps(live))
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=tmp_path, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("adopted", [[], [{"address": 'porkbun_dns_record.this["old"]', "type": "porkbun_dns_record",
                                           "change": {"actions": ["no-op"], "before": {}, "after": {}}}]])
def test_blocks_import_each_reviewed_record_by_its_live_id(tmp_path, adopted):
    # Records already in state show as no-op while a further domain is adopted.
    result = run(tmp_path, "blocks", "--plan", "plan.json", "--live", "live.json", "--exclude", "example.com:103",
                 "--out", "imports.tf", plan={"resource_changes": adopted + PLAN["resource_changes"]})
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "imports.tf").read_text() == (
        'import {\n  to = porkbun_dns_record.this["apex-a"]\n  id = "example.com:101"\n}\n\n'
        'import {\n  to = porkbun_dns_record.this["www-cname"]\n  id = "example.com:102"\n}\n'
    )


@pytest.mark.parametrize(("plan", "live", "exclude", "reason"), [
    (PLAN, LIVE, [], "neither reviewed nor excluded: example.com:103"),
    ({"resource_changes": PLAN["resource_changes"] + [dict(create("old", "example.com", "A", "203.0.113.1"),
                                                           change={"actions": ["update"], "before": {}, "after": {}})]},
     LIVE, ["example.com:103"], "the plan without imports must only create records"),
    ({"resource_changes": [create("apex-a", "example.com", "A", "203.0.113.99")]}, LIVE, ["example.com:102", "example.com:103"],
     "apex-a: 0 identical live records"),
    (PLAN, {"example.com": LIVE["example.com"] + [dict(LIVE["example.com"][0], id="104")]}, ["example.com:103"],
     "apex-a: 2 identical live records"),
    (PLAN, LIVE, ["example.com:103", "example.com:999"], "excluded IDs are not live records: example.com:999"),
    ({"resource_changes": [create("apex-a", "example.net", "A", "203.0.113.10")]}, LIVE, [], "no live inventory for: example.net"),
])
def test_blocks_refuse_an_incomplete_or_ambiguous_match(tmp_path, plan, live, exclude, reason):
    args = [arg for record_id in exclude for arg in ("--exclude", record_id)]
    result = run(tmp_path, "blocks", "--plan", "plan.json", "--live", "live.json", *args, "--out", "imports.tf",
                 plan=plan, live=live)
    assert result.returncode == 1
    assert reason in result.stderr
    assert not (tmp_path / "imports.tf").exists()
    assert "203.0.113" not in result.stderr


IMPORTS = ('import {\n  to = porkbun_dns_record.this["apex-a"]\n  id = "example.com:101"\n}\n')


def imported(address, record_id, actions=("no-op",)):
    return {"address": address, "type": "porkbun_dns_record",
            "change": {"actions": list(actions), "importing": {"id": record_id}}}


@pytest.mark.parametrize(("changes", "accepted"), [
    ([imported('porkbun_dns_record.this["apex-a"]', "example.com:101")], True),
    ([imported('porkbun_dns_record.this["apex-a"]', "example.com:101", ("update",))], False),
    ([imported('porkbun_dns_record.this["apex-a"]', "example.com:102")], False),
    ([imported('porkbun_dns_record.this["apex-a"]', "example.com:101"),
      {"address": 'porkbun_dns_record.this["new"]', "type": "porkbun_dns_record", "change": {"actions": ["create"]}}], False),
    ([], False),
])
def test_check_accepts_only_an_import_plan_without_changes(tmp_path, changes, accepted):
    (tmp_path / "imports.tf").write_text(IMPORTS)
    result = run(tmp_path, "check", "--plan", "plan.json", "--imports", "imports.tf", plan={"resource_changes": changes})
    assert (result.returncode == 0) is accepted, result.stderr


def test_fetch_reads_each_domain_once_and_keeps_the_inventory_private(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("porkbun_import_blocks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    requests = []

    def urlopen(request, timeout):
        requests.append((request.full_url, json.loads(request.data)))
        return io.BytesIO(json.dumps({"status": "SUCCESS", "records": LIVE["example.com"]}).encode())

    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("PORKBUN_API_KEY", "pk1_test")
    monkeypatch.setenv("PORKBUN_SECRET_API_KEY", "sk1_test")
    out = tmp_path / "live.json"
    out.write_text("stale")
    out.chmod(0o644)  # a refetch into an older, wider file must still end private
    assert module.fetch(["example.com"], out) == 3
    assert requests == [("https://api.porkbun.com/api/json/v3/dns/retrieve/example.com",
                         {"apikey": "pk1_test", "secretapikey": "sk1_test"})]
    assert json.loads(out.read_text()) == LIVE
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert "sk1_test" not in out.read_text()


def test_failed_fetch_write_keeps_the_previous_inventory(tmp_path, monkeypatch):
    module = load_script("scripts/porkbun-import-blocks.py")
    monkeypatch.setattr(module.urllib.request, "urlopen", lambda request, timeout: io.BytesIO(
        json.dumps({"status": "SUCCESS", "records": LIVE["example.com"]}).encode()))
    monkeypatch.setenv("PORKBUN_API_KEY", "pk1_test")
    monkeypatch.setenv("PORKBUN_SECRET_API_KEY", "sk1_test")
    out = tmp_path / "live.json"
    out.write_text('{"previous": []}\n')

    def fsync(_fd):
        raise OSError("injected fsync failure")

    monkeypatch.setattr(os, "fsync", fsync)
    with pytest.raises(OSError, match="injected"):
        module.fetch(["example.com"], out)
    assert out.read_text() == '{"previous": []}\n'
    assert sorted(p.name for p in tmp_path.iterdir()) == ["live.json"]


def test_fetch_refuses_without_both_keys(tmp_path, monkeypatch):
    monkeypatch.delenv("PORKBUN_API_KEY", raising=False)
    monkeypatch.setenv("PORKBUN_SECRET_API_KEY", "sk1_test")
    result = subprocess.run([sys.executable, str(SCRIPT), "fetch", "--domain", "example.com", "--out", "live.json"],
                            cwd=tmp_path, capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "PORKBUN_API_KEY and PORKBUN_SECRET_API_KEY are required" in result.stderr
    assert not (tmp_path / "live.json").exists()
