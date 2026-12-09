import asyncio
import logging
import re

import aiohttp
import discord

from fjormcord.bot.artping import danbooru
from fjormcord.bot.artping.config import read_settings
from fjormcord.bot.artping.model.danbooru import DanbooruArtist
from fjormcord.bot.artping.service import art_channel_service

REPLY = "AI art detected: A match found in Danbooru"

# A link is checked when its artist has at least this many AI posts on Danbooru, making up at least half of their posts
MIN_AI_POSTS = 3
MAX_LINKS_PER_MESSAGE = 3
# Messages checked at the same time; the others wait, so a burst of links doesn't run into Danbooru's rate limits
MAX_CONCURRENT_CHECKS = 2

# Links to X/Twitter (and the embed fixers), Bluesky profiles and posts, and Pixiv, up to whitespace, <> (no preview),
# || (spoiler), ` (code) or a quote
LINK_PATTERN = re.compile(
    r"https?://(?:www\.)?"
    r"(?:(?:x|twitter|fxtwitter|vxtwitter|fixupx)\.com|bsky\.app/profile|pixiv\.net|phixiv\.net|i\.pximg\.net)"
    r"(?=[/\s<>|`\"]|$)[^\s<>|`\"]*",
    re.IGNORECASE,
)
# Punctuation and markup that end a sentence or close brackets, bold or italics around a link rather than belonging
# to it; not _, which a handle can end with
TRAILING_PUNCTUATION = ").,!?*]';:"


def find_links(content: str) -> list[str]:
    # Keyed ignoring case, as Danbooru matches X.com/Artist and x.com/artist alike; the first spelling is kept
    links = {}
    for match in LINK_PATTERN.finditer(content):
        link = match.group().rstrip(TRAILING_PUNCTUATION)
        links.setdefault(link.casefold(), link)
    return list(links.values())[:MAX_LINKS_PER_MESSAGE]


def is_ai_artist(ai_posts: int, all_posts: int) -> bool:
    return ai_posts >= MIN_AI_POSTS and ai_posts * 2 >= all_posts


async def check_link(session: aiohttp.ClientSession, link: str) -> DanbooruArtist | None:
    artists = await danbooru.find_artists(session, link)
    # Several artists for one link is ambiguous; a missed match is better than flagging a human artist
    if len(artists) != 1:
        return None
    artist = artists[0]

    ai_posts = await danbooru.count_posts(session, f"{artist.name} ai-generated status:any")
    # Danbooru searches at most 2 tags at a time, so ai-assisted is counted separately rather than OR-ed
    if read_settings().danbooru_include_ai_assisted:
        ai_posts += await danbooru.count_posts(session, f"{artist.name} ai-assisted status:any")
    all_posts = await danbooru.count_posts(session, f"{artist.name} status:any")
    if not is_ai_artist(ai_posts, all_posts):
        return None

    logging.info(
        "AI art detected at %s: Danbooru artist %s (%d) has %d of %d posts tagged AI",
        link,
        artist.name,
        artist.id,
        ai_posts,
        all_posts,
    )
    return artist


async def check_message(message: discord.Message):
    # Runs as its own task, so nothing may escape: errors are logged and the message gets no reply
    try:
        if message.author.bot or not art_channel_service.is_checked(message.channel):
            return
        links = find_links(message.content)
        if not links:
            return

        matched = False
        async with _check_limit, danbooru.open_session() as session:
            for link in links:
                try:
                    matched = await check_link(session, link) is not None
                except Exception:
                    # Whatever went wrong with this link, the others are still checked
                    logging.exception("Checking %s for AI art on Danbooru failed", link)
                if matched:
                    # One match is enough for the reply; the other links need no requests
                    break

        if matched:
            await message.reply(REPLY, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
    except Exception:
        logging.exception("Checking a message for AI art failed")


_check_limit = asyncio.Semaphore(MAX_CONCURRENT_CHECKS)

# The running checks, kept so they aren't garbage collected before they finish
_checks: set[asyncio.Task] = set()


def start_check(message: discord.Message):
    task = asyncio.create_task(check_message(message))
    _checks.add(task)
    task.add_done_callback(_checks.discard)
