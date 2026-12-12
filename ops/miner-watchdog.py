"""Recover this miner after a sustained backend failure, without starting a stopped service."""
import json
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

CONTAINER = "wot-drops-v2-miner-1"
LAST_RESTART = Path("/var/lib/wot-miner-watchdog/last-restart")


def restart_needed(state, last_restart, now):
    return (state.get("Running", False)
            and state.get("Health", {}).get("Status") == "unhealthy"
            and now - last_restart >= 600)


def main():
    result = subprocess.run(
        ["docker", "inspect", "--format", "{{json .State}}", CONTAINER],
        capture_output=True, text=True,
    )
    if result.returncode:
        print("Miner container is absent; no action")
        return
    state = json.loads(result.stdout)
    last_restart = float(LAST_RESTART.read_text()) if LAST_RESTART.exists() else 0
    now = time.time()
    if not restart_needed(state, last_restart, now):
        print("Miner state:", state.get("Health", {}).get("Status", "stopped"))
        return
    try:
        with urlopen("http://127.0.0.1:8769/api/state", timeout=3) as response:
            if json.load(response).get("status") == "awaiting_login":
                print("Miner awaits the owner's Twitch login; no restart")
                return
    except (URLError, TimeoutError, ValueError):
        pass
    LAST_RESTART.write_text(str(now))
    subprocess.run(["docker", "restart", "--timeout", "20", CONTAINER], check=True)
    print("Restarted unhealthy miner; next recovery permitted after ten minutes")


if __name__ == "__main__":
    main()
