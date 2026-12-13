"""Observe the running miner without storing authentication data."""
import asyncio
import logging
import time

from channel_policy import PREFERRED_IDS

logger = logging.getLogger("TwitchDrops")


async def monitor(client, bridge):
    last_progress = None
    last_change = time.monotonic()
    previous_channel = None
    while True:
        try:
            if client._auth_state._logged_in.is_set():
                # Polling also recovers a missed websocket notification or an ended stream.
                from constants import State
                if client._state in (State.IDLE, State.CHANNEL_SWITCH) and not client._state_change.is_set():
                    # Only the preferred channels are polled; others rely on websocket events
                    # and the periodic reload, which keeps the request rate low.
                    for channel in list(client.channels.values()):
                        if channel.id in PREFERRED_IDS:
                            await channel.update_stream()
                candidates = sorted(
                    client.channels.values(),
                    key=lambda ch: (client.get_priority(ch), -client._viewers_key(ch)),
                )
                best = next((channel for channel in candidates if client.can_watch(channel)), None)
                watching = client.watching_channel.get_with_default(None)
                if best is not None and (
                    watching is None
                    or watching.id != best.id and client.should_switch(best)
                ):
                    client.watch(best)
                elif best is None and watching is not None:
                    client.stop_watching()

                watching = client.watching_channel.get_with_default(None)
                current_channel = watching.name if watching else None
                progress = [
                    {
                        "campaign": campaign.name,
                        "drop": drop.name,
                        "minutes": drop.real_current_minutes,
                        "required": drop.required_minutes,
                        "claimed": drop.is_claimed,
                    }
                    for campaign in client.inventory if campaign.active
                    for drop in campaign.timed_drops.values()
                ]
                fingerprint = tuple(sorted((p["campaign"], p["drop"], p["minutes"], p["claimed"]) for p in progress))
                if fingerprint != last_progress or current_channel != previous_channel:
                    last_change = time.monotonic()
                    if progress:
                        logger.warning("Twitch inventory progress: %s", progress)
                        print("Twitch inventory progress: " + str(progress), flush=True)
                last_progress = fingerprint
                previous_channel = current_channel
                inventory_at = getattr(client, "_inventory_fetched_at", 0)
                stale_inventory = time.time() - inventory_at > 180
                stalled = bool(watching) and time.monotonic() - last_change > 300
                phase = "stalled" if stalled else "watching" if watching else "waiting"
                bridge.runtime = {
                    "checked": time.time(),
                    "ready": inventory_at > 0 and not stale_inventory,
                    "phase": phase,
                    "watching": current_channel,
                    "inventory_checked": inventory_at,
                    "playback_last_success": getattr(client, "_watch_success_at", None),
                    "playback_last_result": getattr(client, "_last_watch_result", None),
                    "progress": progress,
                    "channels": [
                        {"login": ch._login, "online": ch.online, "eligible": client.can_watch(ch)}
                        for ch in candidates
                    ],
                }
                if stalled:
                    logger.error("No server-reported drop progress for five minutes on %s", current_channel)
                    print("ERROR: No Twitch progress for five minutes on " + str(current_channel), flush=True)
            await asyncio.sleep(15)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            bridge.runtime = {"checked": time.time(), "ready": False, "phase": "error"}
            logger.error("Runtime monitor failed (%s)", type(exc).__name__)
            await asyncio.sleep(15)
