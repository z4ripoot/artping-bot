from fjormcord.bot.artping.repository import art_channel_repository


def register_channel(channel_id: str) -> str:
    if art_channel_repository.is_art_channel(channel_id):
        return f"<#{channel_id}> is already checked for AI art"
    art_channel_repository.add_art_channel(channel_id)
    return f"<#{channel_id}> is now checked for AI art"


def unregister_channel(channel_id: str) -> str:
    if not art_channel_repository.is_art_channel(channel_id):
        return f"<#{channel_id}> isn't checked for AI art"
    art_channel_repository.remove_art_channel(channel_id)
    return f"<#{channel_id}> is no longer checked for AI art"


def list_channels() -> str:
    channel_ids = art_channel_repository.get_art_channel_ids()
    if not channel_ids:
        return "No channels are checked for AI art"
    return "Channels checked for AI art: " + ", ".join(f"<#{channel_id}>" for channel_id in channel_ids)


def is_checked(channel) -> bool:
    # A thread is checked when its parent channel is registered
    channel_ids = [channel.id, getattr(channel, "parent_id", None)]
    return any(
        art_channel_repository.is_art_channel(str(channel_id)) for channel_id in channel_ids if channel_id is not None
    )
