import importlib.util
import json
import os
import re
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("deployer", ROOT / "deploy/deploy.py")
deployer = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = deployer
spec.loader.exec_module(deployer)

A, B, C, D = ("a" * 40, "b" * 40, "c" * 40, "d" * 40)
REF = "wot-twitch-drops-dashboard-v2:2.0.0"
OLD, NEW = "sha256:" + "1" * 64, "sha256:" + "2" * 64


class FakeHost:
    """In-memory git history A-B-C(-D), one image tag and one container."""

    def __init__(self, head=A, origin_main=C, diff="M\tapp/launcher.py\n", dirty="",
                 container=True, running=True, built=NEW, build_fails=False,
                 states=None, root_owned=True):
        self.history = [A, B, C, D]
        self.head, self.origin_main = head, origin_main
        self.diff, self.dirty = diff, dirty
        self.container = container
        self.running = running
        self.container_image = OLD
        self.tags = {REF: OLD}
        self.built, self.build_fails = built, build_fails
        self.states = states or {OLD: "healthy", NEW: "healthy"}
        self.root_owned = root_owned
        self.calls = []
        self.clock = 0.0

    @staticmethod
    def ok(stdout="", code=0):
        return SimpleNamespace(stdout=stdout, stderr="", returncode=code)

    def sha(self, name):
        name = name.removesuffix("^{commit}")
        if name == "HEAD":
            return self.head
        if name == deployer.ORIGIN_MAIN:
            return self.origin_main
        return name if name in self.history else None

    def git(self, *args, check=True):
        self.calls.append(("git",) + args)
        if args[:2] == ("rev-parse", "--is-inside-work-tree"):
            return self.ok("true\n")
        if args[0] == "rev-parse":
            sha = self.sha(args[-1])
            return self.ok(sha + "\n") if sha else self.ok("", 1)
        if args[0] == "status":
            return self.ok(self.dirty)
        if args[0] == "merge-base":
            older, newer = self.sha(args[2]), self.sha(args[3])
            return self.ok(code=0 if self.history.index(older) <= self.history.index(newer) else 1)
        if args[0] == "diff":
            return self.ok(self.diff)
        if args[0] == "rev-list":
            return self.ok("2\n")
        if args[0] == "merge":
            self.head = args[-1]
            return self.ok()
        if args[0] == "reset":
            self.head = args[-1]
            return self.ok()
        raise AssertionError(args)

    def docker(self, *args, check=True):
        self.calls.append(("docker",) + args)
        if args[0] == "inspect":
            return self.ok(f"{'true' if self.running else 'false'} {self.container_image}\n")
        if args[:2] == ("image", "inspect"):
            image = self.tags.get(args[-1])
            return self.ok(image + "\n") if image else self.ok("", 1)
        if args[0] == "tag":
            self.tags[args[2]] = args[1]
            return self.ok()
        raise AssertionError(args)

    def compose(self, *args, check=True):
        self.calls.append(("compose",) + args)
        if args[0] == "ps":
            return self.ok("cid\n" if self.container else "")
        if args[0] == "config":
            return self.ok(REF + "\n")
        if args[0] == "build":
            if self.build_fails:
                raise deployer.CommandError(("docker", "compose", "build"), 1, "pip failed")
            self.tags[REF] = self.built
            return self.ok()
        if args[0] == "stop":
            self.running = False
            return self.ok()
        if args[0] == "up":
            self.running = True
            self.container_image = self.tags[REF]
            return self.ok()
        raise AssertionError(args)

    def owned_by_root(self, path):
        return self.root_owned

    def http_get(self, url):
        if not self.running:
            return 0, b""
        state = self.states[self.container_image]
        if url == deployer.HEALTH_URL:
            return (200 if state == "healthy" else 503), b""
        status = "awaiting_login" if state == "awaiting_login" else "running"
        return 200, json.dumps({"status": status}).encode()

    def monotonic(self):
        return self.clock

    def sleep(self, seconds):
        self.clock += seconds

    def did(self, *prefix):
        return any(call[:len(prefix)] == prefix for call in self.calls)


class DeployTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "data/config").mkdir(parents=True)
        (self.repo / "data/config/settings.json").write_text("{}")
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def run_deploy(self, host, target=C, apply=True):
        return deployer.deploy(host, self.repo, target, apply, out=self.lines.append)

    def output(self):
        return "\n".join(self.lines)

    def backups(self):
        return sorted((self.repo / deployer.BACKUP_DIR).glob("config-*.tar.gz"))

    def test_plan_changes_nothing(self):
        host = FakeHost(diff="M\tapp/launcher.py\nM\tops/wot-miner-watchdog.service\n")
        self.assertEqual(self.run_deploy(host, apply=False), 0)
        self.assertEqual(host.head, A)
        self.assertFalse(host.did("git", "merge") or host.did("compose", "build") or host.did("docker", "tag"))
        self.assertIn("MANUAL ops/wot-miner-watchdog.service", self.output())
        self.assertIn("PLAN_OK changed=2 manual=1", self.output())

    def test_successful_deploy_builds_before_stopping_and_backs_up_config(self):
        host = FakeHost()
        self.assertEqual(self.run_deploy(host), 0)
        self.assertEqual(host.head, C)
        self.assertEqual(host.container_image, NEW)
        self.assertEqual(host.tags[deployer.keep_tag(REF)], OLD)
        order = [call[:2] for call in host.calls if call[1] in ("merge", "build", "stop", "up")]
        self.assertEqual(order, [("git", "merge"), ("compose", "build"), ("compose", "stop"), ("compose", "up")])
        self.assertIn("restart=performed health=healthy", self.output())
        [archive] = self.backups()
        self.assertIn(A[:7], archive.name)
        with tarfile.open(archive) as tar:
            self.assertIn("config/settings.json", tar.getnames())
        if os.name == "posix":
            self.assertEqual(archive.stat().st_mode & 0o777, 0o600)

    def test_build_failure_restores_commit_and_leaves_container_alone(self):
        host = FakeHost(build_fails=True)
        self.assertEqual(self.run_deploy(host), 1)
        self.assertEqual(host.head, A)
        self.assertTrue(host.running)
        self.assertFalse(host.did("compose", "stop") or host.did("compose", "up"))
        self.assertIn("DEPLOY_FAILED stage=build", self.output())
        self.assertIn("container=untouched", self.output())
        self.assertEqual(self.backups(), [])

    def test_unhealthy_release_is_rolled_back_to_previous_image(self):
        host = FakeHost(states={OLD: "healthy", NEW: "unhealthy"})
        self.assertEqual(self.run_deploy(host), 1)
        self.assertEqual(host.head, A)
        self.assertEqual(host.tags[REF], OLD)
        self.assertEqual(host.container_image, OLD)
        self.assertTrue(host.running)
        self.assertIn("DEPLOY_FAILED stage=health", self.output())
        self.assertIn(f"ROLLBACK commit={A[:7]} health=healthy", self.output())
        self.assertEqual(host.calls.count(("compose", "build", "miner")), 1)
        self.assertGreaterEqual(host.clock, deployer.HEALTH_TIMEOUT)

    def test_lost_twitch_session_after_deploy_is_a_regression(self):
        host = FakeHost(states={OLD: "healthy", NEW: "awaiting_login"})
        self.assertEqual(self.run_deploy(host), 1)
        self.assertEqual(host.container_image, OLD)

    def test_login_wait_is_accepted_when_it_was_already_waiting(self):
        host = FakeHost(states={OLD: "awaiting_login", NEW: "awaiting_login"})
        self.assertEqual(self.run_deploy(host), 0)
        self.assertEqual(host.container_image, NEW)
        self.assertIn("health=awaiting_login", self.output())

    def test_unchanged_image_does_not_restart_the_miner(self):
        host = FakeHost(diff="M\tdocs/DEPLOYMENT.md\n", built=OLD)
        self.assertEqual(self.run_deploy(host), 0)
        self.assertEqual(host.head, C)
        self.assertFalse(host.did("compose", "stop"))
        self.assertIn("restart=not-needed", self.output())
        self.assertEqual(self.backups(), [])

    def test_compose_change_restarts_even_with_same_image(self):
        host = FakeHost(diff="M\tcompose.yaml\n", built=OLD)
        self.assertEqual(self.run_deploy(host), 0)
        self.assertTrue(host.did("compose", "up"))

    def test_stopped_miner_stays_stopped(self):
        host = FakeHost(running=False)
        self.assertEqual(self.run_deploy(host), 0)
        self.assertFalse(host.running)
        self.assertFalse(host.did("compose", "up"))
        self.assertIn("reason=miner-stopped", self.output())

    def test_same_commit_is_a_no_op(self):
        host = FakeHost(head=C)
        self.assertEqual(self.run_deploy(host), 0)
        self.assertFalse(host.did("compose", "build"))
        self.assertIn("changed=0", self.output())

    def test_missing_container_is_refused(self):
        host = FakeHost(container=False)
        with self.assertRaisesRegex(deployer.DeployError, "nie istnieje"):
            self.run_deploy(host)
        self.assertEqual(host.head, A)

    def test_refusals(self):
        cases = {
            "lokalne zmiany": dict(dirty=" M app/launcher.py\n"),
            "roota": dict(root_owned=False),
            "do przodu": dict(head=C),
        }
        for message, options in cases.items():
            with self.subTest(message):
                host = FakeHost(**options)
                with self.assertRaisesRegex(deployer.DeployError, message):
                    self.run_deploy(host, target=B)
                self.assertFalse(host.did("git", "merge"))

    def test_commit_outside_origin_main_is_refused(self):
        host = FakeHost(origin_main=B)
        with self.assertRaisesRegex(deployer.DeployError, "origin/main"):
            self.run_deploy(host, target=C)

    def test_missing_data_config_is_refused(self):
        (self.repo / "data/config/settings.json").unlink()
        (self.repo / "data/config").rmdir()
        with self.assertRaisesRegex(deployer.DeployError, "init.sh"):
            self.run_deploy(FakeHost())

    def test_backup_retention_keeps_newest(self):
        directory = self.repo / deployer.BACKUP_DIR
        directory.mkdir(parents=True)
        for stamp in ("20260101T000000Z", "20260102T000000Z", "20260103T000000Z"):
            (directory / f"config-{stamp}-{A[:7]}.tar.gz").write_bytes(b"")
        (directory / "manual.tar.gz").write_bytes(b"")
        archive = deployer.backup_config(self.repo, B, keep=2)
        names = [path.name for path in self.backups()]
        self.assertEqual(names, ["config-20260103T000000Z-aaaaaaa.tar.gz", archive.name])
        self.assertTrue((directory / "manual.tar.gz").exists())

    def test_keep_tag(self):
        self.assertEqual(deployer.keep_tag(REF), "wot-twitch-drops-dashboard-v2:previous")
        self.assertEqual(deployer.keep_tag("localhost:5000/wot"), "localhost:5000/wot:previous")


class DeploymentWiringTests(unittest.TestCase):
    def test_workflow_follows_check_on_self_hosted_runner(self):
        check = (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        self.assertRegex(check, r"(?m)^name: Check$")
        self.assertIn('workflows: ["Check"]', workflow)
        self.assertIn("runs-on: [self-hosted, linux, lemanczyk-vps]", workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", workflow)
        self.assertNotIn("pull_request", workflow)

    def test_wrapper_sudoers_and_workflow_agree(self):
        wrapper = (ROOT / "deploy/bin/wot-drops-v2-deploy").read_text(encoding="utf-8")
        sudoers = (ROOT / "deploy/sudoers/54-wot-drops-v2-deploy").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        runner = re.search(r"(?m)^RUNNER_USER=(\S+)$", wrapper).group(1)
        rules = [line for line in sudoers.splitlines() if line and not line.startswith("#")]
        self.assertEqual(rules, [
            f'{runner} ALL=(root) NOPASSWD: /usr/local/sbin/wot-drops-v2-deploy "", '
            "/usr/local/sbin/wot-drops-v2-deploy --plan"
        ])
        self.assertIn("sudo -n /usr/local/sbin/wot-drops-v2-deploy --plan", workflow)
        self.assertRegex(workflow, r"(?m)sudo -n /usr/local/sbin/wot-drops-v2-deploy$")
        self.assertIn(f'REPO={deployer.REPO.as_posix()}', wrapper)
        self.assertIn('show "$head:deploy/deploy.py"', wrapper)
        self.assertNotIn('"$CHECKOUT/deploy', wrapper)


if __name__ == "__main__":
    unittest.main()
