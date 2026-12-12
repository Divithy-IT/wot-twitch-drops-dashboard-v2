"""Keep the upstream miner intact; replace only its retired device-code login."""
import asyncio
import runpy
import sys
from pathlib import Path

from auth_bridge import LoginBridge, start_server
from runtime_monitor import monitor

sys.argv[0] = str(Path(__file__).with_name("main.py"))
import twitch

bridge = LoginBridge()
server = start_server(bridge)
original_validate = twitch._AuthState._validate
original_run = twitch.Twitch.run


async def local_browser_login(self):
    bridge.begin()
    self._twitch.gui.login.update("Zaloguj się na stronie WoT Drops v2", None)
    self._twitch.gui.print(
        "Zaloguj Twitch przez https://lemanczyk-it.pl/world-of-tanks-dropy/ "
        "w swojej przeglądarce. Nie wpisuj hasła Twitcha na VPS."
    )
    while True:
        token = bridge.take_token()
        if token:
            return token
        await asyncio.sleep(0.5)


async def validated(self):
    await original_validate(self)
    bridge.authenticated(self.user_id)


async def monitored_run(self):
    task = asyncio.create_task(monitor(self, bridge))
    try:
        await original_run(self)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


twitch._AuthState._oauth_login = local_browser_login
twitch._AuthState._validate = validated
twitch.Twitch.run = monitored_run
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
finally:
    server.shutdown()
