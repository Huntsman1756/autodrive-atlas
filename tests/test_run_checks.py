import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ci" / "run-checks.sh"
STEPS = ["lint", "tipos", "tests", "build", "datos", "despliegue"]


class RunChecksTest(unittest.TestCase):
    def make_repo(self, tmp):
        """Copy the script into a throwaway repo so it never re-enters itself."""
        repo = Path(tmp) / "repo"
        target = repo / "scripts" / "ci" / "run-checks.sh"
        target.parent.mkdir(parents=True)
        shutil.copy(SCRIPT, target)
        return repo, target

    def run_script(self, repo, script, extra_path=None, extra_env=None):
        env = dict(os.environ)
        env.pop("RUN_CHECKS_OFFLINE", None)
        env["PATH"] = f"{extra_path}:{env['PATH']}" if extra_path else env["PATH"]
        env.update(extra_env or {})
        return subprocess.run(
            ["bash", str(script)],
            cwd="/",
            capture_output=True,
            text=True,
            env=env,
        )

    def test_script_declares_strict_mode_and_announces_steps(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail", text)
        for step in STEPS:
            self.assertIn("== STEP", text)

    def test_passes_in_repo_without_tooling_from_any_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, script = self.make_repo(tmp)
            result = self.run_script(repo, script)
            self.assertEqual(result.returncode, 0, result.stderr)
            for step in STEPS:
                self.assertIn(f"== STEP {step}", result.stdout)
            self.assertIn("SKIP", result.stdout)
            self.assertIn("RUN_CHECKS_OFFLINE=1", result.stdout)
            self.assertIn("== OK", result.stdout)

    def test_runs_python_tests_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, script = self.make_repo(tmp)
            tests_dir = repo / "tests"
            tests_dir.mkdir()
            ran = repo / "ran.txt"
            (tests_dir / "test_sample.py").write_text(
                "import pathlib, unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        pathlib.Path(__file__).resolve().parent.parent.joinpath('ran.txt').write_text('yes')\n",
                encoding="utf-8",
            )
            result = self.run_script(repo, script)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(ran.exists(), result.stdout + result.stderr)

    def test_fails_when_first_step_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, script = self.make_repo(tmp)
            (repo / "pyproject.toml").write_text("[tool.ruff]\n", encoding="utf-8")
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake = bin_dir / "ruff"
            fake.write_text("#!/usr/bin/env bash\nexit 3\n", encoding="utf-8")
            fake.chmod(0o755)
            result = self.run_script(repo, script, extra_path=str(bin_dir))
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("== OK", result.stdout)

    def test_fails_when_last_step_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, script = self.make_repo(tmp)
            failing = repo / "scripts" / "validate_data.py"
            failing.write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
            result = self.run_script(repo, script)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("== OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
