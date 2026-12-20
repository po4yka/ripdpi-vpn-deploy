"""Ops operations run only from explicit, validated request files."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/validate-ops-request.py"
RECIPIENT = "age1q2xjv9mtf9v28fn7m23d8x7r7rtak5e9rch67j49c2pj37yg9v7qtmft2f"
HYBRID_RECIPIENT = (
    "age1pq1zpath9nv3jdyewa35ac4sm9gykctffm2dqgugn8k2f7aee63j0duejq6ca2dvye6kdyt6vy5qtvhkuq6j0f04xdfjatep9a5ph"
    "ds6cevzpjkdsgeaz9j6eds56gjt6x4fudsjhtclxln78pxe8yjtzlp8gcepzrysw654ycrlkrh6t4q00rsy3aqc3djm7pnqlsgclhxcz0"
    "ptq766g4rj7dyd04fvtljvdc8qv3pngfjhukdyf5cm4ue5p64xjcg5xw8w7qr9tu2jcrtpt078dpvmzmlvfdj3h627rl53zw7vte2cfqt"
    "fcuyl2u5s233y92tfrqf2cgt24vqnfgs2mwnfcymca82tpyz9eymaw25pq64xmwvcx46kkhpvgqlyu52v6v3h6zv5txrv3u0xey5cvwt2"
    "2lc4e5ywek30jvxsmx9r3xtst2mhcc8psrxgpppxx2qjfd3m9pr5qzl9f0vljjsqpwycqwpghasqfehc4pt8xfv49c8p3af7vtzy0j5xt"
    "vrkkt6vxj7ghpxv35e33swy6vp0flpsjp3gvvkpnt4ttwl22rp9few6c3eew5vkk0mpdtfc9k3y6q3jqyc5r6cu9ggfysn934ldxy02wy"
    "lnvk84ynhgz6598k50dyll33zqj93eglv3cdgcwa7pswmf724679pzxnfjxyu3ted66hgrfuf68ymgvvqcwxrqa9zkdcc9vxf5u9mn7hp"
    "50ccgpva9q7st35xmmf2xkfxk5teyf8hrphq73e77pvrsuw3wtlyppy2ld7l8wsgnvnqrudev27nsa95q50fcj6h9nvgt8vjs29gtnrvc"
    "d4kvwnurl4ps64ts0thpjk5dgrgl2yq357qcenst3prfg26q79lrutdkvszyjvfwkce9wnl8yeuz2re32m390z6yd6tnpwp3wud76rrtv"
    "aqq2fm02gtc2k2v0pq2rzln57tmxhyh75p2lt25x5m94mzw5c2p33z07dwdpldyagvg7m6rxmve6fznf9g3w3zj3tf7dqkj3vcy9zgcz7"
    "0w93fa3lxnlpn8mzqghhypngtkarn2q9cca43s2xy7zs5cj96xaamwf97xkspgp9rmtn6htf4w4p7q8gf32jkzfegxa3s9jq249as4g43"
    "rv5947s267uffyzw09pku7rj3ke9hpjf78ltxz0xxrshvtpnrpchmsuqtvg8cu75qqztapldjd63md4kstgeyaxggttf5xpcstrjmumzn"
    "0xk0mvhr8khp32mjxc75n79tnzuq6l4z2gte2erg462xekf78rxel5dsxr4sj5u49ykw4eh3wrcjshjtp9kfxnv2gqqgs92ck5t5tlkqz"
    "8gjq76ypaqg2m39e6p283et9vn3fuwmdg8mcq25e83xlp7twenmvdlt4az922p5gy5ngfncs67gasdnaw04huhhf95vx0wxyk0vrqe2ay"
    "mqmvtnjxv05gd27cp6m8uj75cdefjs773thtfkdms9fxn35pg205umathysr2cwe2232wfryywlmrsc3tewvzvzpp2y0pszquyg7z6dvj"
    "egwgc7a95qd6czmu2rcr7e2e2eew2k2cww9dm9pd3q2jgwe5qutzkct3hf6352sltg4ux69gtaxzprmgegg7aj4kqad5xqjsxx9dgzgzy"
    "cmpyv50g9c4vn2k54q4nffgqsxs9jmkgxtt0k3yyalncdg06x9pmtrn2u5qjulm8hhfh3ln726z39n6vzxt66afkcj2t2gdgptvahz64g"
    "3kfkzmjm2r0p7udwudlj40rnc27y7s9uptkpc0tpu4hcjkjrsc28w6pqxujekwvefvcqdgrwepvdkdml340gj4g29hvs6xhywmde3pvcn"
    "wat74xgs9t9cd7s7azexsfcmltqrc7vpt5y8x4sznhkte5fmgwpl28vwlzkcmgyf9dnqc"
)


def git(repository: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repository), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def ops(tmp_path: Path) -> Path:
    root = tmp_path / "ops"
    (root / "config/tfvars/vultr").mkdir(parents=True)
    (root / "config/tfvars/vultr/p2-vultr.tfvars").write_text('server_name = "node-c"\n')
    (root / "config/tfvars/porkbun").mkdir()
    (root / "config/tfvars/porkbun/zone.tfvars").write_text("managed_domains = []\n")
    (root / "config/inventories").mkdir()
    (root / "config/inventories/current.ini").write_text(
        "# fleet\n[vpn]\nnode-a ansible_host=203.0.113.1\nnode-c ansible_host=203.0.113.3\n\n[vpn:vars]\nansible_user=deploy\n")
    (root / "requests").mkdir()
    git(tmp_path, "init", "-q", "-b", "main", str(root))
    git(root, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    git(root, "add", "-A")
    git(root, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "config")
    return root


def write(ops: Path, name: str, text: str) -> str:
    (ops / "requests" / name).write_text(text)
    return f"requests/{name}"


def run(ops: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(ops), *args], capture_output=True, text=True, check=False)


VALID = {
    "plan-node-c.yaml": "schema_version: 1\nrequest_id: plan-node-c\noperation: plan\ntargets: [vultr/p2-vultr]\n",
    "destroy-node-c.yaml": "schema_version: 1\nrequest_id: destroy-node-c\noperation: destroy\ntargets: [vultr/p2-vultr]\n",
    "dns-zone.yaml": "schema_version: 1\nrequest_id: dns-zone\noperation: dns\ntargets: [porkbun/zone]\n",
    "deploy-two.yaml": "schema_version: 1\nrequest_id: deploy-two\noperation: deploy\ntargets: [node-a, node-c]\nreason: roll out the pinned release\n",
    "issue-phone.yaml": ("schema_version: 1\nrequest_id: issue-phone\noperation: issue-device\ntargets: [node-a]\n"
                         f"parameters:\n  device: phone-1\n  recipient: {RECIPIENT}\n"),
    "issue-hybrid.yaml": ("schema_version: 1\nrequest_id: issue-hybrid\noperation: issue-device\ntargets: [node-a]\n"
                          f"parameters:\n  device: phone-1\n  recipient: {HYBRID_RECIPIENT}\n"),
    "issue-cohorts.yaml": ("schema_version: 1\nrequest_id: issue-cohorts\noperation: issue-device\ntargets: [node-a]\n"
                           f"parameters:\n  device: phone-1\n  recipient: {RECIPIENT}\n  xray_cohorts: [edge-a, edge_b]\n  awg_instance: awg0\n"),
    "recipient-phone.yaml": ("schema_version: 1\nrequest_id: recipient-phone\noperation: set-recipient\ntargets: [node-a]\n"
                             f"parameters:\n  device: phone-1\n  recipient: {HYBRID_RECIPIENT}\n"),
    "deliver-all.yaml": "schema_version: 1\nrequest_id: deliver-all\noperation: deliver-device\ntargets: [node-a]\n",
    "deliver-phone.yaml": ("schema_version: 1\nrequest_id: deliver-phone\noperation: deliver-device\ntargets: [node-a]\n"
                           "parameters:\n  device: phone-1\n"),
    "policy-only.yaml": "schema_version: 1\nrequest_id: policy-only\noperation: tailnet-policy\ntargets: []\n",
    "config-only.yaml": "schema_version: 1\nrequest_id: config-only\noperation: none\ntargets: []\n",
}


@pytest.mark.parametrize("name", sorted(VALID))
def test_valid_requests_pass(ops, name):
    path = write(ops, name, VALID[name])
    result = run(ops, path)
    assert result.returncode == 0, result.stdout


BASE = "schema_version: 1\nrequest_id: bad-one\n"


@pytest.mark.parametrize(("body", "finding"), [
    ("operation: shell\ntargets: []\n", "unknown operation"),
    ("operation: plan\ntargets: [vultr/missing]\n", "targets[0] is not a known provider/environment"),
    ("operation: dns\ntargets: [vultr/p2-vultr]\n", "targets[0] is not a porkbun root"),
    ("operation: destroy\ntargets: [porkbun/zone]\n", "targets[0] is not a server root that destroy supports"),
    ("operation: deploy\ntargets: [node-z]\n", "targets[0] is not a known inventory host"),
    ("operation: deploy\ntargets: [vultr/p2-vultr]\n", "targets[0] is not a known inventory host"),
    ("operation: deploy\ntargets: []\n", "deploy needs at least one target"),
    ("operation: deploy\ntargets: [node-a, node-a]\n", "targets repeat a name"),
    ("operation: none\ntargets: [node-a]\n", "none takes no targets"),
    ("operation: issue-device\ntargets: [node-a]\nparameters:\n  device: phone-1\n", "parameters.recipient is missing or malformed"),
    ("operation: issue-device\ntargets: [node-a]\nparameters:\n  device: phone-1\n  recipient: age1short\n",
     "parameters.recipient is missing or malformed"),
    (f"operation: issue-device\ntargets: [node-a]\nparameters:\n  device: phone-1\n  recipient: {HYBRID_RECIPIENT[:-1]}\n",
     "parameters.recipient is missing or malformed"),
    (f"operation: issue-device\ntargets: [node-a]\nparameters:\n  device: phone-1\n  recipient: {RECIPIENT}\n  xray_cohorts: edge\n",
     "parameters.xray_cohorts is missing or malformed"),
    (f"operation: issue-device\ntargets: [node-a]\nparameters:\n  device: phone-1\n  recipient: {RECIPIENT}\n  xray_cohorts: [a, a]\n",
     "parameters.xray_cohorts is missing or malformed"),
    (f"operation: issue-device\ntargets: [node-a]\nparameters:\n  device: phone-1\n  recipient: {RECIPIENT}\n  xray_cohorts: ['a b']\n",
     "parameters.xray_cohorts is missing or malformed"),
    (f"operation: issue-device\ntargets: [node-a]\nparameters:\n  device: phone-1\n  recipient: {RECIPIENT}\n  awg_instance: ../x\n",
     "parameters.awg_instance is missing or malformed"),
    ("operation: deliver-device\ntargets: [node-a]\nparameters:\n  device: Phone_1\n", "parameters.device is missing or malformed"),
    ("operation: deliver-device\ntargets: [node-a]\nparameters:\n  recipient: x\n", "parameters.recipient is not accepted by deliver-device"),
    ("operation: revoke-device\ntargets: [node-a]\nparameters:\n  device: phone-1\n  awg_instance: awg0\n",
     "parameters.awg_instance is not accepted by revoke-device"),
    ("operation: set-recipient\ntargets: [node-a]\nparameters:\n  device: phone-1\n", "parameters.recipient is missing or malformed"),
    (f"operation: set-recipient\ntargets: [node-a]\nparameters:\n  device: phone-1\n  recipient: {RECIPIENT}\n  awg_instance: awg0\n",
     "parameters.awg_instance is not accepted by set-recipient"),
    ("operation: deploy\ntargets: [node-a]\nparameters:\n  tags: all\n", "parameters.tags is not accepted by deploy"),
    ("operation: none\ntargets: []\nreason: '{{ lookup(\"env\", \"HOME\") }}'\n", "request.reason contains template or shell syntax"),
    ("operation: none\ntargets: []\nreason: run $(id)\n", "request.reason contains template or shell syntax"),
    ("operation: none\ntargets: []\nreason: key " + "tskey" + "-auth-k1234-abcd\n", "request.reason looks like a secret"),
    ("operation: none\ntargets: []\nreason: " + "A" * 44 + "\n", "request.reason looks like a secret"),
    ("operation: none\ntargets: []\nreason: AGE-SECRET-KEY-1QQQ\n", "request.reason looks like a secret"),
    ("operation: none\ntargets: []\nextra: 1\n", "unknown fields ['extra']"),
    ("operation: none\noperation: plan\ntargets: []\n", "not valid YAML or has a repeated key"),
])
def test_invalid_requests_are_refused(ops, body, finding):
    path = write(ops, "bad-one.yaml", BASE + body)
    result = run(ops, path)
    assert result.returncode == 1
    assert finding in result.stdout
    assert "HOME" not in result.stdout and "tskey" not in result.stdout


def test_request_id_must_match_the_file_name(ops):
    path = write(ops, "other-name.yaml", VALID["config-only.yaml"])
    result = run(ops, path)
    assert result.returncode == 1 and "request_id must equal the file name" in result.stdout


def commit(ops: Path, message: str) -> str:
    git(ops, "add", "-A")
    git(ops, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", message)
    return git(ops, "rev-parse", "HEAD")


def test_pr_with_a_config_change_needs_a_request(ops):
    base = git(ops, "rev-parse", "HEAD")
    (ops / "config/inventories/current.ini").write_text("[vpn]\nnode-a ansible_host=203.0.113.9\n")
    head = commit(ops, "change inventory")
    result = run(ops, "--pr", base, head)
    assert result.returncode == 1
    assert "1 changed path(s) outside requests/ need a request file" in result.stdout


def test_pr_with_a_config_change_and_a_none_request_passes(ops):
    base = git(ops, "rev-parse", "HEAD")
    (ops / "config/inventories/current.ini").write_text("[vpn]\nnode-a ansible_host=203.0.113.9\n")
    write(ops, "config-only.yaml", VALID["config-only.yaml"])
    head = commit(ops, "change inventory with request")
    assert run(ops, "--pr", base, head).returncode == 0


def test_pr_validates_new_requests_against_targets_at_head(ops):
    base = git(ops, "rev-parse", "HEAD")
    (ops / "config/inventories/current.ini").write_text("[vpn]\nnode-a ansible_host=203.0.113.1\n")
    write(ops, "deploy-two.yaml", VALID["deploy-two.yaml"])
    head = commit(ops, "remove node-c and deploy it")
    result = run(ops, "--pr", base, head)
    assert result.returncode == 1
    assert "targets[1] is not a known inventory host" in result.stdout


def test_pr_refuses_changing_a_merged_request(ops):
    write(ops, "config-only.yaml", VALID["config-only.yaml"])
    base = commit(ops, "merged request")
    write(ops, "config-only.yaml", VALID["config-only.yaml"] + "reason: edited after merge\n")
    head = commit(ops, "edit request")
    result = run(ops, "--pr", base, head)
    assert result.returncode == 1
    assert "requests/config-only.yaml: a merged request is immutable" in result.stdout


def test_pr_with_only_prose_needs_no_request(ops):
    base = git(ops, "rev-parse", "HEAD")
    (ops / "README.md").write_text("notes\n")
    head = commit(ops, "docs")
    assert run(ops, "--pr", base, head).returncode == 0


def test_only_mutations_can_reference_a_distinct_prior_request(ops):
    path = write(ops, "deploy-two.yaml", VALID["deploy-two.yaml"] + "reconciles: deploy-first\n")
    assert run(ops, path).returncode == 0
    for name, reference in (("deploy-two.yaml", "deploy-two"), ("plan-node-c.yaml", "prior"), ("deploy-two.yaml", "../bad")):
        path = write(ops, name, VALID[name] + f"reconciles: {reference}\n")
        result = run(ops, path)
        assert result.returncode == 1 and "invalid reconciliation request" in result.stdout


@pytest.mark.parametrize("recipient", [RECIPIENT, HYBRID_RECIPIENT])
@pytest.mark.parametrize("operation", ["issue-device", "set-recipient"])
def test_wrong_checksum_refused_before_issuance(ops, recipient, operation):
    wrong = recipient[:-1] + ("q" if recipient[-1] != "q" else "p")
    path = write(ops, "bad-recipient.yaml", f"schema_version: 1\nrequest_id: bad-recipient\noperation: {operation}\n"
                 f"targets: [node-a]\nparameters:\n  device: phone\n  recipient: {wrong}\n")
    done = run(ops, path)
    assert done.returncode == 1 and "parameters.recipient is missing or malformed" in done.stdout
    assert wrong not in done.stdout + done.stderr
