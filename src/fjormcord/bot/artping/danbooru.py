import asyncio
import base64
from typing import Any

import aiohttp

from fjormcord.bot.artping.config import read_settings
from fjormcord.bot.artping.model.danbooru import DanbooruArtist

BASE_URL = "https://danbooru.donmai.us"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
USER_AGENT = "artping-bot"


def open_session() -> aiohttp.ClientSession:
    # Signed with the configured account, for its higher rate limits; anonymous without one. Basic auth rather than
    # login and api_key parameters, which would put the key in the URL, and so in the log when a request fails
    settings = read_settings()
    headers = {"User-Agent": USER_AGENT}
    if settings.danbooru_login:
        credentials = f"{settings.danbooru_login}:{settings.danbooru_api_key}".encode()
        headers["Authorization"] = "Basic " + base64.b64encode(credentials).decode("ascii")
    return aiohttp.ClientSession(timeout=REQUEST_TIMEOUT, headers=headers)


async def get_json(session: aiohttp.ClientSession, path: str, params: dict[str, str]) -> Any:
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
    count = json["counts"]["posts"]
    # Danbooru answers null when the count timed out on its side; that is no count, so not 0 either
    if count is None:
        raise asyncio.TimeoutError(f"Danbooru timed out counting {tags}")
    return count
