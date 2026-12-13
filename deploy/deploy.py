#!/usr/bin/env python3
"""Fail-closed deployment of the WoT drops miner on the VPS.

Runs as root against the root-owned checkout in /opt. It never reads files from
the GitHub runner's working tree: the wrapper hands over only a commit SHA, and
everything else comes from the root-owned repository.

Sequence for a change that needs a new container:

    fast-forward checkout -> docker compose build -> stop miner
    -> back up data/config -> docker compose up -d -> /health

The running container keeps serving while the image builds. Any failure after
the checkout moves the tree back to the previous commit, points the image tag
back at the previous image and, if the container was already touched, starts it
again from that image. Nothing is rebuilt during a rollback, so it does not
depend on the network or on the build cache.

Without --apply the program only prints the plan.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO = Path("/opt/wot-twitch-drops-dashboard-v2")
SERVICE = "miner"
HEALTH_URL = "http://127.0.0.1:8769/health"
STATE_URL = "http://127.0.0.1:8769/api/state"
HEALTH_TIMEOUT = 300.0
HEALTH_INTERVAL = 5.0
STOP_TIMEOUT = "20"
BACKUP_DIR = Path("backups/deploy")
KEEP_BACKUPS = 10
LOCK = Path("/run/lock/wot-drops-v2-deploy.lock")
ORIGIN_MAIN = "refs/remotes/origin/main"
SHA = re.compile(r"\A[0-9a-f]{40}\Z")

# Paths the deployer does not apply. They live outside the container and are
# installed by hand on the host; the plan lists them so a change is not missed.
MANUAL = (
    (re.compile(r"\Aops/.+\.(service|timer)\Z"), "jednostka systemd: skopiuj do /etc/systemd/system i daemon-reload"),
    (re.compile(r"\Adeploy/nginx/"), "konfiguracja nginx: zainstaluj recznie, nginx -t, reload"),
    (re.compile(r"\Adeploy/bin/"), "wrapper: zainstaluj recznie w /usr/local/sbin"),
    (re.compile(r"\Adeploy/sudoers/"), "sudoers: zainstaluj recznie po visudo -cf"),
)


class CommandError(Exception):
    def __init__(self, command: tuple[str, ...], returncode: int, stderr: str):
        detail = stderr.strip().splitlines()[-1] if stderr.strip() else f"kod {returncode}"
        super().__init__(f"{' '.join(command)}: {detail}")
        self.returncode = returncode


class DeployError(Exception):
    pass


class Host:
    """Every side effect outside the backup directory goes through here."""

    def __init__(self, repo: Path):
        self.repo = repo

    def _run(self, command: tuple[str, ...], check: bool) -> subprocess.CompletedProcess:
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        result = subprocess.run(command, cwd=self.repo, capture_output=True, text=True, env=env)
        if check and result.returncode:
            raise CommandError(command, result.returncode, result.stderr)
        return result

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return self._run(("git", *args), check)

    def docker(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return self._run(("docker", *args), check)

    def compose(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return self._run(("docker", "compose", *args), check)

    def owned_by_root(self, path: Path) -> bool:
        info = path.stat()
        return info.st_uid == 0 and not info.st_mode & 0o022

    def http_get(self, url: str) -> tuple[int, bytes]:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                return response.status, response.read(65536)
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(65536)
        except (urllib.error.URLError, OSError, ValueError):
            return 0, b""

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


@dataclass(frozen=True)
class Container:
    running: bool
    image: str


@dataclass(frozen=True)
class Previous:
    commit: str
    image: str
    image_ref: str
    running: bool
    health: str


def short(sha: str) -> str:
    return sha[:7]


def resolve(host: Host, revision: str) -> str:
    result = host.git("rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}", check=False)
    sha = result.stdout.strip()
    if result.returncode or not SHA.match(sha):
        raise DeployError(f"nie znam commita {revision!r}")
    return sha


def is_ancestor(host: Host, older: str, newer: str) -> bool:
    return host.git("merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


def preflight(host: Host, repo: Path, target: str) -> tuple[str, str]:
    for path in (repo, repo / ".git"):
        if not host.owned_by_root(path):
            raise DeployError(f"{path} musi nalezec do roota i nie moze byc zapisywalny dla grupy ani innych")
    if host.git("rev-parse", "--is-inside-work-tree", check=False).stdout.strip() != "true":
        raise DeployError(f"{repo} nie jest repozytorium Git")
    dirty = host.git("status", "--porcelain").stdout.strip()
    if dirty:
        raise DeployError("checkout w /opt ma lokalne zmiany - odmawiam wdrozenia:\n" + dirty)
    if not (repo / "data/config").is_dir():
        raise DeployError("brak data/config - najpierw sudo ./scripts/init.sh")
    target = resolve(host, target)
    current = resolve(host, "HEAD")
    if not is_ancestor(host, target, ORIGIN_MAIN):
        raise DeployError(f"commit {short(target)} nie znajduje sie na origin/main")
    if current != target and not is_ancestor(host, current, target):
        raise DeployError(
            f"wdrozony commit {short(current)} nie jest przodkiem {short(target)}; "
            "wdrozenie dziala tylko do przodu - cofniecie robi sie revertem na main"
        )
    return current, target


def changed_paths(host: Host, current: str, target: str) -> list[tuple[str, str]]:
    if current == target:
        return []
    output = host.git("diff", "--name-status", "--no-renames", current, target).stdout
    changes = []
    for line in output.splitlines():
        status, _, path = line.partition("\t")
        if path:
            changes.append((status, path))
    return changes


def manual_steps(changes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    steps = []
    for _, path in changes:
        for pattern, note in MANUAL:
            if pattern.search(path):
                steps.append((path, note))
                break
    return steps


def container(host: Host) -> Container | None:
    cid = host.compose("ps", "--all", "--quiet", SERVICE).stdout.strip()
    if not cid:
        return None
    running, _, image = host.docker("inspect", "--format", "{{.State.Running}} {{.Image}}", cid).stdout.strip().partition(" ")
    if not image:
        raise DeployError("nie udalo sie odczytac obrazu kontenera minera")
    return Container(running=running == "true", image=image)


def image_ref(host: Host) -> str:
    images = [line.strip() for line in host.compose("config", "--images").stdout.splitlines() if line.strip()]
    if len(images) != 1:
        raise DeployError(f"oczekiwano jednego obrazu w compose.yaml, jest {len(images)}")
    return images[0]


def image_id(host: Host, ref: str) -> str | None:
    result = host.docker("image", "inspect", "--format", "{{.Id}}", ref, check=False)
    if result.returncode:
        return None
    return result.stdout.strip() or None


def keep_tag(ref: str) -> str:
    name = ref.rsplit(":", 1)[0] if ":" in ref.rsplit("/", 1)[-1] else ref
    return f"{name}:previous"


def health(host: Host) -> str:
    status, _ = host.http_get(HEALTH_URL)
    if status == 200:
        return "healthy"
    state_status, body = host.http_get(STATE_URL)
    if state_status == 200:
        try:
            if json.loads(body).get("status") == "awaiting_login":
                return "awaiting_login"
        except (ValueError, AttributeError):
            pass
    return "unhealthy" if status or state_status else "unreachable"


def acceptable(state: str, before: str) -> bool:
    # A miner waiting for the owner's Twitch login cannot become healthy without
    # a human. That is acceptable only if it was not healthy before the deploy;
    # a session lost by the new version is a regression and gets rolled back.
    return state == "healthy" or (state == "awaiting_login" and before != "healthy")


def wait_for_health(host: Host, before: str, timeout: float = HEALTH_TIMEOUT) -> tuple[bool, str]:
    deadline = host.monotonic() + timeout
    while True:
        state = health(host)
        if acceptable(state, before):
            return True, state
        if host.monotonic() >= deadline:
            return False, state
        host.sleep(HEALTH_INTERVAL)


def backup_config(repo: Path, commit: str, keep: int = KEEP_BACKUPS) -> Path:
    directory = repo / BACKUP_DIR
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    archive = directory / f"config-{stamp}-{short(commit)}.tar.gz"
    partial = archive.with_name(archive.name + ".partial")
    descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle, tarfile.open(fileobj=handle, mode="w:gz") as tar:
            tar.add(repo / "data/config", arcname="config")
        os.replace(partial, archive)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    for old in sorted(directory.glob("config-*.tar.gz"))[:-keep] if keep > 0 else []:
        old.unlink()
    return archive


def rollback(host: Host, previous: Previous, container_touched: bool, out) -> bool:
    try:
        host.git("reset", "--keep", "--quiet", previous.commit)
        host.docker("tag", previous.image, previous.image_ref)
        if container_touched and previous.running:
            host.compose("up", "-d", "--no-build", SERVICE)
            ok, state = wait_for_health(host, previous.health)
            out(f"ROLLBACK commit={short(previous.commit)} health={state}")
            return ok
        out(f"ROLLBACK commit={short(previous.commit)} container=untouched")
        return True
    except (CommandError, DeployError) as exc:
        out(f"ROLLBACK_FAILED {exc}")
        out("Recznie: git reset --keep <poprzedni commit>, docker tag <obraz>:previous <tag z compose.yaml>, "
            "docker compose up -d --no-build miner - patrz docs/DEPLOYMENT.md")
        return False


def deploy(host: Host, repo: Path, target: str, apply: bool, out=print) -> int:
    current, target = preflight(host, repo, target)
    changes = changed_paths(host, current, target)
    manual = manual_steps(changes)
    commits = host.git("rev-list", "--count", f"{current}..{target}").stdout.strip() if current != target else "0"
    out(f"wot-drops-v2 deploy: repo={repo} current={short(current)} target={short(target)} commits={commits}")
    for status, path in changes:
        out(f"CHANGE {status} {path}")
    for path, note in manual:
        out(f"MANUAL {path} - {note}")

    if not apply:
        out(f"PLAN_OK changed={len(changes)} manual={len(manual)}")
        return 0
    if current == target:
        out(f"DEPLOY_OK commit={short(target)} changed=0 restart=not-needed health={health(host)}")
        return 0

    found = container(host)
    if found is None:
        raise DeployError("kontener minera nie istnieje - pierwsze uruchomienie wykonaj recznie (docker compose up -d)")
    previous = Previous(
        commit=current,
        image=found.image,
        image_ref=image_ref(host),
        running=found.running,
        health=health(host) if found.running else "stopped",
    )
    host.docker("tag", previous.image, keep_tag(previous.image_ref))
    out(f"PREVIOUS commit={short(current)} image={previous.image[:19]} running={int(previous.running)} health={previous.health}")

    stage = "checkout"
    touched = False
    try:
        host.git("merge", "--ff-only", "--quiet", target)
        stage = "build"
        host.compose("build", SERVICE)
        new_image = image_id(host, image_ref(host))
        if new_image is None:
            raise DeployError("po buildzie brak obrazu z compose.yaml")
        restart = new_image != previous.image or any(path == "compose.yaml" for _, path in changes)
        if not previous.running:
            out(f"DEPLOY_OK commit={short(target)} changed={len(changes)} restart=not-performed reason=miner-stopped")
            return 0
        if not restart:
            out(f"DEPLOY_OK commit={short(target)} changed={len(changes)} restart=not-needed health={health(host)}")
            return 0
        stage = "stop"
        touched = True
        host.compose("stop", "--timeout", STOP_TIMEOUT, SERVICE)
        stage = "backup"
        archive = backup_config(repo, current)
        out(f"BACKUP {archive}")
        stage = "start"
        host.compose("up", "-d", "--no-build", SERVICE)
        stage = "health"
        ok, state = wait_for_health(host, previous.health)
        if not ok:
            raise DeployError(f"{HEALTH_URL} nie potwierdzil zdrowia w {int(HEALTH_TIMEOUT)} s (stan: {state})")
    except (CommandError, DeployError, OSError) as exc:
        out(f"DEPLOY_FAILED stage={stage} {exc}")
        rollback(host, previous, touched, out)
        return 1
    out(f"DEPLOY_OK commit={short(target)} changed={len(changes)} restart=performed health={state} backup={archive.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", required=True, help="commit z origin/main do wdrozenia")
    parser.add_argument("--repo", type=Path, default=REPO)
    parser.add_argument("--apply", action="store_true", help="wdroz; bez flagi tylko plan")
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        print("deploy.py wymaga roota", file=sys.stderr)
        return 77
    import fcntl

    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("trwa inne wdrozenie wot-drops-v2", file=sys.stderr)
            return 75
        try:
            return deploy(Host(args.repo), args.repo, args.target, args.apply)
        except (DeployError, CommandError) as exc:
            print(f"DEPLOY_REFUSED {exc}", file=sys.stderr)
            return 65


if __name__ == "__main__":
    sys.exit(main())
