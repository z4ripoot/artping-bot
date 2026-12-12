import asyncio
import contextlib
import logging
from types import SimpleNamespace

import aiohttp
import pytest

from fjormcord.bot.artping import ai_art_detection, danbooru
from fjormcord.bot.artping.ai_art_detection import check_message, find_links
from fjormcord.bot.artping.model.danbooru import DanbooruArtist
from fjormcord.bot.artping.service import art_channel_service
from tests.fakes import FakeChannel, make_message, use_settings


def test_find_links_recognises_supported_sites():
    content = (
        "look https://youtube.com/watch?v=5 https://example.com/a https://x.com/a/status/1"
        " https://fxtwitter.com/b/status/2 https://bsky.app/profile/c.bsky.social/post/3"
    )

    assert find_links(content) == [
        "https://x.com/a/status/1",
        "https://fxtwitter.com/b/status/2",
        "https://bsky.app/profile/c.bsky.social/post/3",
    ]


@pytest.mark.parametrize(
    "link",
    [
        "https://twitter.com/a/status/1",
        "https://www.x.com/a",
        "https://vxtwitter.com/a/status/1",
        "https://fixupx.com/a/status/1",
        "http://bsky.app/profile/did:plc:abc/post/3",
        "https://www.pixiv.net/en/artworks/4",
        "https://pixiv.net/users/4",
        "https://www.phixiv.net/artworks/4",
        "https://i.pximg.net/img-original/img/2026/12/06/22/55/17/152927675_p0.png",
    ],
)
def test_find_links_recognises_every_supported_host(link):
    assert find_links(f"art {link} here") == [link]


@pytest.mark.parametrize(
    "content", ["https://bsky.app/search?q=a", "https://notx.com/a", "https://x.company.com/a", "x.com/a"]
)
def test_find_links_ignores_other_links(content):
    assert find_links(content) == []


def test_find_links_caps_the_links_per_message():
    content = " ".join(f"https://x.com/a/status/{number}" for number in range(5))

    assert find_links(content) == [f"https://x.com/a/status/{number}" for number in range(3)]


def test_find_links_strips_wrapping():
    content = "<https://x.com/a/status/1> (https://bsky.app/profile/b), https://i.pximg.net/img/1_p0.png."

    assert find_links(content) == [
        "https://x.com/a/status/1",
        "https://bsky.app/profile/b",
        "https://i.pximg.net/img/1_p0.png",
    ]


@pytest.mark.parametrize(
    "content",
    [
        "||https://x.com/a_/status/1||",
        "**https://x.com/a_/status/1**",
        "*https://x.com/a_/status/1*",
        "`https://x.com/a_/status/1`",
        '"https://x.com/a_/status/1"',
        "'https://x.com/a_/status/1'",
        "[art](https://x.com/a_/status/1)",
        "https://x.com/a_/status/1:",
        "https://x.com/a_/status/1;",
    ],
)
def test_find_links_strips_discord_markup(content):
    assert find_links(content) == ["https://x.com/a_/status/1"]


def test_find_links_dedupes_ignoring_case():
    assert find_links("https://X.com/a https://x.com/A") == ["https://X.com/a"]


def test_find_links_dedupes():
    assert find_links("https://x.com/a https://x.com/a https://twitter.com/a") == [
        "https://x.com/a",
        "https://twitter.com/a",
    ]


class FakeDanbooru:
    # Stands in for the Danbooru module: artists by link and post counts by tags; a value that is an exception is raised
    def __init__(self, monkeypatch, artists, counts):
        self.artists = artists
        self.counts = counts
        self.looked_up = []
        self.counted = []
        monkeypatch.setattr(danbooru, "open_session", self.open_session)
        monkeypatch.setattr(danbooru, "find_artists", self.find_artists)
        monkeypatch.setattr(danbooru, "count_posts", self.count_posts)

    @contextlib.asynccontextmanager
    async def open_session(self):
        yield "session"

    async def find_artists(self, session, link):
        self.looked_up.append(link)
        result = self.artists.get(link, [])
        if isinstance(result, Exception):
            raise result
        return result

    async def count_posts(self, session, tags):
        self.counted.append(tags)
        return self.counts.get(tags, 0)


AI_LINK = "https://x.com/prompter/status/1"
HUMAN_LINK = "https://x.com/kantoku_5th/status/2"
PROMPTER = DanbooruArtist(1, "prompter")
KANTOKU = DanbooruArtist(2, "kantoku")
COUNTS = {
    "prompter ai-generated status:any": 22,
    "kantoku ai-generated status:any": 0,
}


@pytest.fixture
def fake_danbooru(monkeypatch):
    return FakeDanbooru(monkeypatch, {AI_LINK: [PROMPTER], HUMAN_LINK: [KANTOKU]}, dict(COUNTS))


@pytest.fixture(autouse=True)
def fresh_check_limit(monkeypatch):
    # Each test runs its own event loop; a limit used under contention stays bound to the loop it was used in
    monkeypatch.setattr(ai_art_detection, "_check_limit", asyncio.Semaphore(ai_art_detection.MAX_CONCURRENT_CHECKS))


@pytest.fixture
def art_channel():
    art_channel_service.register_channel("10")
    return FakeChannel(10)


def art_message(content, channel, bot=False):
    message = make_message(content, channel=channel, bot=bot)
    message.replies = []

    async def reply(content, **options):
        message.replies.append((content, options))

    message.reply = reply
    return message


def check(message):
    asyncio.run(check_message(message))
    return message.replies


def test_ai_artist_link_gets_one_reply(fake_danbooru, art_channel):
    replies = check(art_message(f"look {AI_LINK}", art_channel))

    assert len(replies) == 1
    content, options = replies[0]
    assert content == "AI art detected: A match found in Danbooru"
    assert options["delete_after"] == 10


def test_reply_pings_only_the_poster(fake_danbooru, art_channel):
    replies = check(art_message(f"look {AI_LINK}", art_channel))

    _, options = replies[0]
    assert options["mention_author"] is True
    mentions = options["allowed_mentions"]
    assert mentions.replied_user
    assert not (mentions.everyone or mentions.users or mentions.roles)


def test_reply_once_for_several_matching_links(fake_danbooru, art_channel):
    fake_danbooru.artists["https://fxtwitter.com/prompter/status/3"] = [PROMPTER]

    replies = check(art_message(f"{AI_LINK} https://fxtwitter.com/prompter/status/3", art_channel))

    assert [content for content, _ in replies] == ["AI art detected: A match found in Danbooru"]


def test_human_artist_gets_no_reply(fake_danbooru, art_channel):
    assert check(art_message(HUMAN_LINK, art_channel)) == []


def test_unknown_artist_gets_no_reply(fake_danbooru, art_channel):
    assert check(art_message("https://x.com/nobody/status/4", art_channel)) == []
    assert fake_danbooru.counted == []


def test_ambiguous_artist_gets_no_reply(fake_danbooru, art_channel):
    fake_danbooru.artists[AI_LINK] = [PROMPTER, KANTOKU]

    assert check(art_message(AI_LINK, art_channel)) == []
    assert fake_danbooru.counted == []


@pytest.mark.parametrize(("ai_posts", "min_ai_posts", "matched"), [(3, 3, True), (2, 3, False), (1, 1, True)])
def test_min_ai_posts_is_the_threshold(monkeypatch, fake_danbooru, art_channel, ai_posts, min_ai_posts, matched):
    use_settings(monkeypatch, danbooru_include_ai_assisted=False, danbooru_min_ai_posts=min_ai_posts)
    fake_danbooru.counts["prompter ai-generated status:any"] = ai_posts

    assert len(check(art_message(AI_LINK, art_channel))) == int(matched)


def test_ai_assisted_is_added_without_an_account_below_the_threshold(fake_danbooru, art_channel):
    fake_danbooru.counts.update({"prompter ai-generated status:any": 1, "prompter ai-assisted status:any": 2})

    assert len(check(art_message(AI_LINK, art_channel))) == 1
    assert fake_danbooru.counted == ["prompter ai-generated status:any", "prompter ai-assisted status:any"]


def test_ai_assisted_is_not_requested_without_an_account_at_the_threshold(fake_danbooru, art_channel):
    assert len(check(art_message(AI_LINK, art_channel))) == 1
    assert fake_danbooru.counted == ["prompter ai-generated status:any"]


def test_ai_assisted_is_or_ed_in_one_request_with_an_account(monkeypatch, fake_danbooru, art_channel):
    use_settings(monkeypatch, danbooru_login="bot", danbooru_api_key="key")
    fake_danbooru.counts["prompter (ai-generated or ai-assisted) status:any"] = 3

    assert len(check(art_message(AI_LINK, art_channel))) == 1
    assert fake_danbooru.counted == ["prompter (ai-generated or ai-assisted) status:any"]


def test_no_ai_post_with_an_account_takes_one_request(monkeypatch, fake_danbooru, art_channel):
    use_settings(monkeypatch, danbooru_login="bot", danbooru_api_key="key")

    assert check(art_message(AI_LINK, art_channel)) == []
    assert fake_danbooru.counted == ["prompter (ai-generated or ai-assisted) status:any"]


@pytest.mark.parametrize("login", ["", "bot"])
def test_ai_assisted_is_not_counted_when_disabled(monkeypatch, fake_danbooru, art_channel, login):
    use_settings(monkeypatch, danbooru_include_ai_assisted=False, danbooru_login=login, danbooru_api_key=login)
    fake_danbooru.counts.update(
        {
            "prompter ai-generated status:any": 2,
            "prompter ai-assisted status:any": 2,
            "prompter (ai-generated or ai-assisted) status:any": 4,
        }
    )

    assert check(art_message(AI_LINK, art_channel)) == []
    assert fake_danbooru.counted == ["prompter ai-generated status:any"]


def test_failure_on_one_link_does_not_stop_the_others(fake_danbooru, art_channel, caplog):
    fake_danbooru.artists["https://x.com/broken/status/5"] = aiohttp.ClientError("429")

    replies = check(art_message(f"https://x.com/broken/status/5 {AI_LINK}", art_channel))

    assert len(replies) == 1
    assert "https://x.com/broken/status/5" in caplog.text


def test_timeout_is_only_a_warning(fake_danbooru, art_channel, caplog):
    fake_danbooru.artists[AI_LINK] = asyncio.TimeoutError()

    assert check(art_message(AI_LINK, art_channel)) == []
    assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
        (logging.WARNING, f"Checking {AI_LINK} for AI art on Danbooru timed out")
    ]


def test_timeout_on_one_link_does_not_stop_the_others(fake_danbooru, art_channel):
    fake_danbooru.artists["https://x.com/slow/status/6"] = asyncio.TimeoutError()

    assert len(check(art_message(f"https://x.com/slow/status/6 {AI_LINK}", art_channel))) == 1


def test_match_is_logged(fake_danbooru, art_channel, caplog):
    caplog.set_level(logging.INFO)

    check(art_message(AI_LINK, art_channel))

    assert "prompter" in caplog.text and AI_LINK in caplog.text and "22 posts" in caplog.text


def test_thread_of_art_channel_is_checked(fake_danbooru, art_channel):
    thread = SimpleNamespace(id=99, parent_id=10)

    assert len(check(art_message(AI_LINK, thread))) == 1


def test_unregistered_channel_is_not_checked(fake_danbooru):
    assert check(art_message(AI_LINK, FakeChannel(20))) == []
    assert fake_danbooru.looked_up == []


def test_messages_from_bots_are_not_checked(fake_danbooru, art_channel):
    assert check(art_message(AI_LINK, art_channel, bot=True)) == []
    assert fake_danbooru.looked_up == []


def test_same_link_twice_is_looked_up_once(fake_danbooru, art_channel):
    check(art_message(f"{AI_LINK} {AI_LINK}", art_channel))

    assert fake_danbooru.looked_up == [AI_LINK]


def test_check_message_never_raises(fake_danbooru, art_channel, caplog):
    fake_danbooru.artists[AI_LINK] = RuntimeError("unexpected")

    assert check(art_message(AI_LINK, art_channel)) == []
    assert "unexpected" in caplog.text


def test_unexpected_error_on_one_link_does_not_stop_the_others(fake_danbooru, art_channel, caplog):
    fake_danbooru.artists["https://x.com/broken/status/5"] = RuntimeError("unexpected")

    replies = check(art_message(f"https://x.com/broken/status/5 {AI_LINK}", art_channel))

    assert len(replies) == 1
    assert "https://x.com/broken/status/5" in caplog.text


def test_concurrent_checks_are_limited(monkeypatch, fake_danbooru, art_channel):
    active = 0
    most_active = 0

    async def slow_find_artists(session, link):
        nonlocal active, most_active
        active += 1
        most_active = max(most_active, active)
        await asyncio.sleep(0.01)
        active -= 1
        return []

    monkeypatch.setattr(danbooru, "find_artists", slow_find_artists)
    messages = [art_message(f"https://x.com/a/status/{number}", art_channel) for number in range(6)]

    async def check_all():
        await asyncio.gather(*(check_message(message) for message in messages))

    asyncio.run(check_all())

    assert most_active == ai_art_detection.MAX_CONCURRENT_CHECKS == 2
