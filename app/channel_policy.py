"""Channel order for the two broadcasters configured by the account owner."""
OFFICIAL_ID = 182560660
FALLBACK_ID = 25722719


def priority(channel):
    return {OFFICIAL_ID: 0, FALLBACK_ID: 1}.get(channel.id, 2**63 - 1)


def should_switch(client, candidate):
    if not client.can_watch(candidate):
        return False
    current = client.watching_channel.get_with_default(None)
    return (current is None or not client.can_watch(current)
            or priority(candidate) < priority(current))
