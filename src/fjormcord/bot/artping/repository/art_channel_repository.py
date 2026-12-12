from fjormcord.bot.artping.database import execute, exists, fetch_column


def is_art_channel(channel_id: str) -> bool:
    return exists("SELECT 1 FROM ART_CHANNEL A WHERE A.CHANNEL_ID = ?", (channel_id,))


def add_art_channel(channel_id: str):
    execute("INSERT INTO ART_CHANNEL (CHANNEL_ID) VALUES (?)", (channel_id,))


def remove_art_channel(channel_id: str):
    execute("DELETE FROM ART_CHANNEL WHERE CHANNEL_ID = ?", (channel_id,))


def get_art_channel_ids() -> list[str]:
    return fetch_column("SELECT A.CHANNEL_ID FROM ART_CHANNEL A ORDER BY A.ROWID")
