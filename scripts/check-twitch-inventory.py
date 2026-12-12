"""Run inside the miner's Python environment to read authoritative WoT progress."""
import asyncio
import json
import sys
from datetime import datetime, timezone

sys.path.insert(0, "/TwitchDropsMiner")
sys.argv[0] = "/TwitchDropsMiner/main.py"

import aiohttp
from yarl import URL
from constants import ClientType, GQL_QUERIES


async def main():
    jar = aiohttp.CookieJar()
    jar.load("/config/cookies.jar")
    token = jar.filter_cookies(URL("https://www.twitch.tv"))["auth-token"].value
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        async with session.post(
            "https://gql.twitch.tv/gql",
            headers={"Client-Id": ClientType.ANDROID_APP.CLIENT_ID,
                     "Authorization": "OAuth " + token},
            json=GQL_QUERIES["Inventory"],
        ) as response:
            response.raise_for_status()
            data = await response.json()
    if data.get("errors"):
        raise RuntimeError("Twitch inventory returned GraphQL errors")
    inventory = data["data"]["currentUser"]["inventory"]
    campaigns = []
    for campaign in inventory.get("dropCampaignsInProgress") or []:
        if (campaign.get("game") or {}).get("name") == "World of Tanks":
            campaigns.append({
                "campaign": campaign["name"],
                "drops": [
                    {"name": drop["name"], "minutes": drop["self"]["currentMinutesWatched"],
                     "required": drop["requiredMinutesWatched"], "claimed": drop["self"]["isClaimed"]}
                    for drop in campaign.get("timeBasedDrops") or []
                ],
            })
    print(json.dumps({"checked": datetime.now(timezone.utc).isoformat(),
                      "campaigns": campaigns}, ensure_ascii=False))


asyncio.run(main())
