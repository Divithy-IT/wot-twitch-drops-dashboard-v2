"""Channel order: the official WoT broadcast first, then the owner's usual creators,
then any other channel where an active WoT campaign can be progressed."""
OFFICIAL_ID = 182560660

# (id, login, display name), in the owner's order of preference.
# The official channel carries the most valuable drops and always comes first.
PREFERRED_CHANNELS = (
    (OFFICIAL_ID, "worldoftanks", "WorldofTanks"),
    (25722719, "dakillzor", "Dakillzor"),
    (62603776, "cyganzor", "cyganzor"),
    (123584344, "kamileater", "KamilEater"),
)
PREFERRED_IDS = tuple(channel_id for channel_id, _, _ in PREFERRED_CHANNELS)
OTHER_PRIORITY = len(PREFERRED_IDS)
# Limit of additional campaign channels tracked at once (keeps websocket topics low).
MAX_OTHER_CHANNELS = 20


WOT_GAME_ID = 27546


def is_wot_campaign(campaign_data):
    """Match by game ID: the campaign list may name the game only in displayName."""
    game = campaign_data.get("game") or {}
    try:
        return int(game.get("id")) == WOT_GAME_ID
    except (TypeError, ValueError):
        return "World of Tanks" in (game.get("name"), game.get("displayName"))


def priority(channel):
    try:
        return PREFERRED_IDS.index(channel.id)
    except ValueError:
        return OTHER_PRIORITY


def should_switch(client, candidate):
    if not client.can_watch(candidate):
        return False
    current = client.watching_channel.get_with_default(None)
    return (current is None or not client.can_watch(current)
            or priority(candidate) < priority(current))
