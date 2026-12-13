import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "deploy/setup-vps.sh"
WRAPPER = ROOT / "deploy/bin/wot-drops-v2-deploy"
SUDOERS_DIR = ROOT / "deploy/sudoers"


def constant(text, name):
    match = re.search(rf"(?m)^{name}=(\S+)$", text)
    if not match:
        raise AssertionError(f"missing {name}")
    return match.group(1)


class SetupScriptTests(unittest.TestCase):
    def setUp(self):
        self.script = SETUP.read_text(encoding="utf-8")
        self.wrapper = WRAPPER.read_text(encoding="utf-8")

    def test_matches_wrapper_and_sudoers(self):
        runner_user = constant(self.script, "RUNNER_USER")
        runner_dir = constant(self.script, "RUNNER_DIR")
        self.assertEqual(runner_user, constant(self.wrapper, "RUNNER_USER"))
        self.assertTrue(constant(self.wrapper, "CHECKOUT").startswith(runner_dir + "/_work/"))
        self.assertEqual(constant(self.script, "REPO"), constant(self.wrapper, "REPO"))
        sudoers = constant(self.script, "SUDOERS")
        self.assertTrue(sudoers.startswith("/etc/sudoers.d/"))
        rule = (SUDOERS_DIR / Path(sudoers).name).read_text(encoding="utf-8")
        wrapper_path = constant(self.script, "WRAPPER")
        self.assertIn(f"{runner_user} ALL=(root) NOPASSWD: {wrapper_path} \"\"", rule)

    def test_runner_release_is_pinned(self):
        self.assertRegex(constant(self.script, "RUNNER_SHA256"), r"\A[0-9a-f]{64}\Z")
        self.assertRegex(constant(self.script, "RUNNER_VERSION"), r"\A\d+\.\d+\.\d+\Z")
        self.assertIn("sha256sum -c", self.script)
        self.assertEqual(constant(self.script, "RUNNER_LABELS"), "lemanczyk-vps")

    def test_safe_to_pipe_into_bash(self):
        lines = [line for line in self.script.splitlines() if line.strip()]
        self.assertEqual(lines[-1], 'main "$@"')
        self.assertIn("    exec </dev/null", self.script)
        for line in self.script.splitlines():
            if re.search(r"\bread -r", line) and "< <(" not in line:
                self.assertIn("</dev/tty", line)

    def test_token_is_never_printed_or_stored(self):
        for line in self.script.splitlines():
            if "$token" in line or "$TOKEN" in line:
                self.assertNotRegex(line, r"\b(say|echo|printf)\b")
                self.assertNotRegex(line, r">\s*[\"$/\w]")
        self.assertIn("ACTIONS_RUNNER_INPUT_TOKEN=$token", self.script)

    def test_does_not_trigger_deploy(self):
        code = [line for line in self.script.splitlines() if not line.lstrip().startswith(("#", "say "))]
        self.assertNotIn("gh workflow run", "\n".join(code))
        self.assertNotIn("--apply", "\n".join(code))

    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_refuses_non_root_when_piped(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("running as root")
        result = subprocess.run(
            ["bash"], input=SETUP.read_bytes(), capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("musi działać jako root", result.stderr.decode("utf-8", "replace"))
        self.assertNotIn("== 0.", result.stdout.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
