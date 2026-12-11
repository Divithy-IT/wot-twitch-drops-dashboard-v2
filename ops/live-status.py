"""Publish only the official World of Tanks channel's live status, using a Helix app token."""
import json
import os
import time
from pathlib import Path
from urllib import parse, request
from urllib.error import HTTPError

official_login = "worldoftanks"
public = Path("/var/lib/wot-channel-status")
token_path = Path("/run/wot-channel-status/token")
client_id = os.environ["TWITCH_CLIENT_ID"]


def app_token():
    data = parse.urlencode({
        "client_id": client_id,
        "client_secret": os.environ["TWITCH_CLIENT_SECRET"],
        "grant_type": "client_credentials",
    }).encode()
    with request.urlopen("https://id.twitch.tv/oauth2/token", data, timeout=10) as response:
        token = json.load(response)["access_token"]
    token_path.write_text(token)
    return token


def channels(token):
    query = parse.urlencode({"user_login": official_login})
    req = request.Request("https://api.twitch.tv/helix/streams?" + query, headers={
        "Client-Id": client_id, "Authorization": "Bearer " + token,
    })
    with request.urlopen(req, timeout=10) as response:
        return {row["user_login"].lower(): row["game_name"] for row in json.load(response)["data"]}


token = token_path.read_text() if token_path.exists() else app_token()
try:
    streams = channels(token)
except HTTPError as exc:
    if exc.code != 401:
        raise
    streams = channels(app_token())

selected = official_login if official_login in streams else None

pending = public / "status.new"
pending.write_text(json.dumps({"channel": selected, "checked": int(time.time())}))
pending.chmod(0o644)
pending.replace(public / "status.json")
