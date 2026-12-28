"""Exercise the actionlint compatibility boundary with the real linter."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


GATE = Path(__file__).resolve().parents[1] / "scripts/check-actionlint.py"


class ActionlintTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workflow = self.root / ".github/workflows/test.yml"
        self.workflow.parent.mkdir(parents=True)
        action = self.root / ".github/actions/check/action.yml"
        action.parent.mkdir(parents=True)
        action.write_text(
            "name: check\ndescription: Check input\ninputs:\n  arg:\n    description: Argument\n    required: true\n"
            "runs:\n  using: composite\n  steps:\n    - run: echo ok\n      shell: bash\n"
        )

    def lint(self, job, error=None):
        source = "on: push\njobs:\n  test:\n" + job
        self.workflow.write_text(source)
        result = subprocess.run(
            [sys.executable, str(GATE)], cwd=self.root, text=True, capture_output=True, check=False
        )
        self.assertEqual(self.workflow.read_text(), source)
        output = result.stdout + result.stderr
        if error:
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn(error, output)
        else:
            self.assertEqual(result.returncode, 0, output)

    def test_local_action_inputs(self):
        job = "    runs-on: ubuntu-latest\n    steps:\n      - uses: '$/.github/actions/check'\n"
        self.lint(job + "        with:\n          arg: value\n")
        self.lint(job, "arg")

    def test_reusable_workflow_inputs(self):
        self.workflow.with_name("called.yaml").write_text(
            "on:\n  workflow_call:\n    inputs:\n      flag:\n        type: boolean\n"
            "jobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ok\n"
        )
        job = "    uses: $/.github/workflows/called.yaml\n    with:\n      flag: "
        self.lint(job + "true\n")
        self.lint(job.replace("flag:", "unknown:") + "true\n", "unknown")

    def test_missing_or_escaping_references(self):
        self.lint("    uses: $/.github/workflows/absent.yml\n", "missing")
        self.lint("    uses: $/.github/workflows/../absent.yml\n", "invalid self-repository")

    def test_unrelated_lint_errors(self):
        self.lint("    runs-on: ubuntu-latest\n    steps:\n      - run: echo ${{ unknown.value }}\n", "unknown")


if __name__ == "__main__":
    unittest.main()
