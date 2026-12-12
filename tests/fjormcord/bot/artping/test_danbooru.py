import asyncio

import pytest

from fjormcord.bot.artping import danbooru
from fjormcord.bot.artping.model.danbooru import DanbooruArtist
from tests.fakes import use_settings


class FakeResponse:
    def __init__(self, json):
        self._json = json

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    def raise_for_status(self):
        pass

    async def json(self):
        return self._json


class FakeSession:
    def __init__(self, json):
        self.json = json
        self.requests = []

    def get(self, url, params=None):
        self.requests.append((url, params))
        return FakeResponse(self.json)


def fake_get_json(monkeypatch, json):
    requests = []

    async def get_json(session, path, params):
        requests.append((path, params))
        return json

    monkeypatch.setattr(danbooru, "get_json", get_json)
    return requests


def test_find_artists_sends_the_full_link_and_skips_deleted(monkeypatch):
    requests = fake_get_json(
        monkeypatch, [{"id": 1, "name": "a", "is_deleted": False}, {"id": 2, "name": "b", "is_deleted": True}]
    )

    artists = asyncio.run(danbooru.find_artists(None, "https://x.com/a/status/1"))

    assert artists == [DanbooruArtist(1, "a")]
    assert requests == [
        ("/artists.json", {"search[url_matches]": "https://x.com/a/status/1", "only": "id,name,is_deleted"})
    ]


def test_count_posts(monkeypatch):
    requests = fake_get_json(monkeypatch, {"counts": {"posts": 22}})

    assert asyncio.run(danbooru.count_posts(None, "a ai-generated status:any")) == 22
    assert requests == [("/counts/posts.json", {"tags": "a ai-generated status:any"})]


def test_count_posts_times_out_when_danbooru_could_not_count(monkeypatch):
    # Danbooru answers a null count when the search timed out on its side
    fake_get_json(monkeypatch, {"counts": {"posts": None}})

    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(danbooru.count_posts(None, "a ai-generated status:any"))


def test_get_json_never_puts_the_api_key_in_the_url(monkeypatch):
    # The URL ends up in the log when a request fails, so the account goes in the session's basic auth instead
    use_settings(monkeypatch, danbooru_login="bot", danbooru_api_key="key")
    session = FakeSession({"counts": {"posts": 1}})

    json = asyncio.run(danbooru.get_json(session, "/counts/posts.json", {"tags": "a"}))

    assert json == {"counts": {"posts": 1}}
    assert session.requests == [("https://danbooru.donmai.us/counts/posts.json", {"tags": "a"})]


def session_headers():
    async def headers():
        async with danbooru.open_session() as session:
            return session.headers

    return asyncio.run(headers())


def test_session_signs_requests_with_basic_auth_when_configured(monkeypatch):
    use_settings(monkeypatch, danbooru_login="bot", danbooru_api_key="key")

    # base64 of "bot:key"
    assert session_headers()["Authorization"] == "Basic Ym90OmtleQ=="


def test_session_is_anonymous_without_login():
    assert "Authorization" not in session_headers()


def test_session_identifies_the_bot():
    assert session_headers()["User-Agent"] == "artping-bot"
