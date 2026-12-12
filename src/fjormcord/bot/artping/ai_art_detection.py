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
# The reply is deleted after this many seconds: the ping has told the poster, the channel needn't keep it
REPLY_SECONDS = 10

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


async def count_ai_posts(session: aiohttp.ClientSession, artist: DanbooruArtist) -> int:
    settings = read_settings()

    if not settings.danbooru_include_ai_assisted:
        return await danbooru.count_posts(session, f"{artist.name} ai-generated status:any")

    # Signed in, both tags are OR-ed in one request, which also counts a post with both tags once. That is three tags,
    # more than Danbooru allows an anonymous search (2), so without an account each tag is counted separately
    if settings.danbooru_login:
        # The OR-ed query already covers ai-assisted
        return await danbooru.count_posts(session, f"{artist.name} (ai-generated or ai-assisted) status:any")

    ai_generated = await danbooru.count_posts(session, f"{artist.name} ai-generated status:any")
    if ai_generated >= settings.danbooru_min_ai_posts:
        # Already a match, so ai-assisted needs no request
        return ai_generated

    return ai_generated + await danbooru.count_posts(session, f"{artist.name} ai-assisted status:any")


async def check_link(session: aiohttp.ClientSession, link: str) -> DanbooruArtist | None:
    artists = await danbooru.find_artists(session, link)
    # Several artists for one link is ambiguous; a missed match is better than flagging a human artist
    if len(artists) != 1:
        return None
    artist = artists[0]

    # A link matches when its artist has at least danbooru.min_ai_posts AI posts on Danbooru, deleted ones included
    ai_posts = await count_ai_posts(session, artist)
    if ai_posts < read_settings().danbooru_min_ai_posts:
        return None

    logging.info(
        "AI art detected at %s: Danbooru artist %s (%d) has %d posts tagged AI", link, artist.name, artist.id, ai_posts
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
                except asyncio.TimeoutError:
                    # Danbooru being slow is expected now and then: a warning without a traceback, and no reply
                    logging.warning("Checking %s for AI art on Danbooru timed out", link)
                except Exception:
                    # Whatever went wrong with this link, the others are still checked
                    logging.exception("Checking %s for AI art on Danbooru failed", link)
                if matched:
                    # One match is enough for the reply; the other links need no requests
                    break

        if matched:
            # Pings the poster through the reply, and nobody else
            await message.reply(
                REPLY,
                mention_author=True,
                allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=False, replied_user=True),
                delete_after=REPLY_SECONDS,
            )
    except Exception:
        logging.exception("Checking a message for AI art failed")


_check_limit = asyncio.Semaphore(MAX_CONCURRENT_CHECKS)

# The running checks, kept so they aren't garbage collected before they finish
_checks: set[asyncio.Task] = set()


def start_check(message: discord.Message):
    task = asyncio.create_task(check_message(message))
    _checks.add(task)
    task.add_done_callback(_checks.discard)
