from typing import Any

import aiohttp

from fjormcord.bot.artping.config import read_settings
from fjormcord.bot.artping.model.danbooru import DanbooruArtist

BASE_URL = "https://danbooru.donmai.us"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
USER_AGENT = "artping-bot"


def open_session() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(timeout=REQUEST_TIMEOUT, headers={"User-Agent": USER_AGENT})


async def get_json(session: aiohttp.ClientSession, path: str, params: dict[str, str]) -> Any:
    # Signed with the configured account, for its higher rate limits; anonymous without one
    settings = read_settings()
    if settings.danbooru_login:
        params = {**params, "login": settings.danbooru_login, "api_key": settings.danbooru_api_key}
    async with session.get(BASE_URL + path, params=params) as response:
        response.raise_for_status()
        return await response.json()


async def find_artists(session: aiohttp.ClientSession, link: str) -> list[DanbooruArtist]:
    # Danbooru matches the account in the full link, so it also finds the artist of a post it has never seen
    params = {"search[url_matches]": link, "only": "id,name,is_deleted"}
    artists = await get_json(session, "/artists.json", params)
    return [DanbooruArtist(artist["id"], artist["name"]) for artist in artists if not artist["is_deleted"]]


async def count_posts(session: aiohttp.ClientSession, tags: str) -> int:
    json = await get_json(session, "/counts/posts.json", {"tags": tags})
    return json["counts"]["posts"]
