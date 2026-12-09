import asyncio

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


def test_get_json_signs_requests_when_configured(monkeypatch):
    use_settings(monkeypatch, danbooru_login="bot", danbooru_api_key="key")
    session = FakeSession({"counts": {"posts": 1}})

    json = asyncio.run(danbooru.get_json(session, "/counts/posts.json", {"tags": "a"}))

    assert json == {"counts": {"posts": 1}}
    assert session.requests == [
        ("https://danbooru.donmai.us/counts/posts.json", {"tags": "a", "login": "bot", "api_key": "key"})
    ]


def test_get_json_is_anonymous_without_login():
    session = FakeSession([])

    asyncio.run(danbooru.get_json(session, "/artists.json", {"only": "id"}))

    assert session.requests == [("https://danbooru.donmai.us/artists.json", {"only": "id"})]


def test_session_identifies_the_bot():
    async def headers():
        async with danbooru.open_session() as session:
            return session.headers["User-Agent"]

    assert asyncio.run(headers()) == "artping-bot"
