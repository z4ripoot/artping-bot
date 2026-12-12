# AI Art Detection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In channels admins register, reply `AI art detected: A match found in Danbooru` to messages linking X,
Bluesky or Pixiv art by artists whose Danbooru posts are mostly tagged AI.

**Architecture:** Registered channels live in a new `ART_CHANNEL` table, managed by three slash-only admin commands.
`ArtPingClient.on_message` starts a background task per message that finds supported links, resolves each to a
Danbooru artist (`artists.json?search[url_matches]=`), counts the artist's AI and total posts
(`counts/posts.json`), and replies once when any artist matches. The Danbooru HTTP calls sit in their own module so
tests replace them.

**Tech Stack:** Python, discord.py 2.x, aiohttp (already a dependency), SQLite, pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-09-ai-art-detection-design.md`

## Global Constraints

- Follow `CLAUDE.md`: services take typed arguments and return the reply; repositories own SQL and return plain
  values; ruff (line length 120, keep comments and strings within 120 by hand); run
  `.venv/Scripts/python -m ruff check --fix src tests && .venv/Scripts/python -m ruff format src tests` before each
  commit.
- Run tests with `.venv/Scripts/python -m pytest`. Tests never reach Danbooru.
- Reply text, exactly: `AI art detected: A match found in Danbooru`. No link, artist name or counts in it. Sent with
  `message.reply(..., mention_author=False, allowed_mentions=discord.AllowedMentions.none())`; one reply per message.
- Match: `ai_posts >= MIN_AI_POSTS` (3) and `ai_posts * 2 >= all_posts`. `MIN_AI_POSTS`, `MAX_LINKS_PER_MESSAGE` (3)
  are module constants.
- Counts use `status:any`. `ai_posts` = `<name> ai-generated status:any` count, plus `<name> ai-assisted status:any`
  when `danbooru.include_ai_assisted` is true (separate requests: Danbooru allows 2 tags per search). All posts:
  `<name> status:any`.
- An artist lookup returning zero or more than one non-deleted artist is no match.
- No cache. Every failure (aiohttp error, timeout, non-2xx including 429, unexpected JSON) is logged and the link
  counts as no match; nothing escapes the background task.
- The commands are slash-only (no `~` versions, no `COMMANDS` entries), admin-only via `runner.admin_command`.
- New settings, all required in the file: `[danbooru] login=`, `api_key=`, `include_ai_assisted=true`. Login and key
  both empty = anonymous; exactly one set = startup error.
- `User-Agent: artping-bot` on every Danbooru request.

## Review Focus

1. A link wrapped in `<…>` (Discord's no-preview syntax) or followed by `)`, `,` or `.` — the bracket/punctuation
   must not become part of the link sent to Danbooru. Test in Task 4 (`test_find_links_strips_wrapping`).
2. One link fails at Danbooru while another in the same message matches — the bot still replies once. Test in Task 4
   (`test_failure_on_one_link_does_not_stop_the_others`).
3. A message in a thread whose parent channel is registered — checked. Test in Task 2 (`test_thread_of_registered_
   channel_is_checked`).
4. An artist with 0 posts on Danbooru (an entry without uploads) — no match, no division error. Test in Task 4
   (`test_is_ai_artist`).
5. The same link pasted twice, or in a message from a bot — looked up once / not at all. Tests in Task 4
   (`test_find_links_dedupes_and_caps`, `test_messages_from_bots_are_not_checked`).

---

### Task 1: Danbooru settings

**Files:**
- Modify: `config.example.ini` (new `[danbooru]` section after `[tasks]`)
- Modify: `src/fjormcord/bot/artping/config.py` (`Settings` fields, `load_settings`)
- Test: `tests/fjormcord/bot/artping/test_config.py`

**Interfaces:**
- Produces: `Settings.danbooru_login: str`, `Settings.danbooru_api_key: str` (both `""` when empty),
  `Settings.danbooru_include_ai_assisted: bool`.

- [ ] **Step 1: Write the failing tests** — extend `test_example_is_a_complete_config` with
  `settings.danbooru_login == ""`, `settings.danbooru_api_key == ""`, `settings.danbooru_include_ai_assisted is True`;
  extend `test_settings_are_read_from_the_file` with `("danbooru", "login"): "bot"`, `("danbooru", "api_key"): "key"`,
  `("danbooru", "include_ai_assisted"): "false"` and the matching asserts; add:

```python
@pytest.mark.parametrize("key", ["login", "api_key"])
def test_danbooru_login_and_api_key_go_together(tmp_path, key):
    path = write_config(tmp_path, {("danbooru", key): "x"})

    with pytest.raises(ValueError, match="danbooru.login and danbooru.api_key must both be set or both be empty"):
        load_settings(path)
```

- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/fjormcord/bot/artping/test_config.py -v` — expect FAIL
  (`AttributeError` / `NoSectionError`).
- [ ] **Step 3: Implement.** Section in `config.example.ini`, comments as in the spec's Configuration block:

```
[danbooru]
# Login of the Danbooru account whose API key signs the AI art checks; empty sends them anonymously
login=
# API key of that account (Danbooru: My Account > API Key); never commit a real key. Empty sends them anonymously
api_key=
# Whether posts tagged ai-assisted (AI art with human editing) count as AI art too (true/false), next to ai-generated
include_ai_assisted=true
```

  `Settings` fields with one-line comments like their neighbours; `include_ai_assisted` via `config.getboolean`; raise
  the `ValueError` above when exactly one of login/api_key is non-empty.
- [ ] **Step 4: Run** the config tests, then the whole suite — expect PASS.
- [ ] **Step 5: Commit** `feat: add Danbooru settings`.

---

### Task 2: Registered art channels and their slash commands

**Files:**
- Create: `db/migrations/004_art_channels.sql`
- Create: `src/fjormcord/bot/artping/repository/art_channel_repository.py`
- Create: `src/fjormcord/bot/artping/service/art_channel_service.py`
- Create: `src/fjormcord/bot/artping/slash/cog/art_channel_cog.py`
- Modify: `src/fjormcord/bot/artping/bot.py` (`setup_hook`: `await self.add_cog(ArtChannelCog())`)
- Modify: `src/fjormcord/bot/artping/slash/cog/help_cog.py` (`SLASH_ONLY_AFTER`)
- Modify: `tests/fjormcord/bot/artping/slash/test_parity.py` (`SLASH_ONLY` and its comment)
- Modify: `README.md`, `CLAUDE.md`
- Test: `tests/fjormcord/bot/artping/service/test_art_channel_service.py`,
  `tests/fjormcord/bot/artping/slash/cog/test_art_channel_cog.py`, `tests/fjormcord/bot/artping/slash/cog/test_help_cog.py`

**Interfaces:**
- Produces (`art_channel_repository`): `is_art_channel(channel_id: str) -> bool`, `add_art_channel(channel_id: str)`,
  `remove_art_channel(channel_id: str)`, `get_art_channel_ids() -> list[str]` (in insertion order).
- Produces (`art_channel_service`): `register_channel(channel_id: str) -> str`, `unregister_channel(channel_id: str)
  -> str`, `list_channels() -> str`, `is_checked(channel) -> bool` (true when `channel.id` or, for a thread,
  `getattr(channel, "parent_id", None)` is registered; IDs compared as `str`).

- [ ] **Step 1: Write the failing service tests** (`test_art_channel_service.py`):

```python
def test_register_and_list_channels():
    assert register_channel("10") == "<#10> is now checked for AI art"
    assert register_channel("10") == "<#10> is already checked for AI art"
    register_channel("20")
    assert list_channels() == "Channels checked for AI art: <#10>, <#20>"

def test_unregister_channel():
    register_channel("10")
    assert unregister_channel("10") == "<#10> is no longer checked for AI art"
    assert unregister_channel("10") == "<#10> isn't checked for AI art"
    assert list_channels() == "No channels are checked for AI art"

def test_thread_of_registered_channel_is_checked():
    register_channel("10")
    assert is_checked(SimpleNamespace(id=10))
    assert is_checked(SimpleNamespace(id=99, parent_id=10))
    assert not is_checked(SimpleNamespace(id=20))
```

  (These reply texts are the plan's choice; keep them.) The "already" / "isn't" replies are plain returns, not
  `CommandError` (my call: not errors, just state).
- [ ] **Step 2: Run** the file — expect FAIL (import error).
- [ ] **Step 3: Implement** the migration (`CREATE TABLE ART_CHANNEL (CHANNEL_ID TEXT PRIMARY KEY);` with a one-line
  comment like 003's), the repository (`database.exists`, `execute`, `fetch_column`; order by `ROWID`), and the
  service.
- [ ] **Step 4: Run** — expect PASS.
- [ ] **Step 5: Write the failing cog, parity and help tests.** In `test_art_channel_cog.py`, invoke each command
  with `FakeInteraction(administrator=True, channel=FakeChannel(10))` and assert `interaction.sent[0].content` equals
  the service replies above; and with a non-admin assert `"This command is for admins only"`, ephemeral. In
  `test_help_cog.py` add:

```python
def test_art_channel_commands_are_listed_for_admins_only():
    admin_help = help_text(administrator=True)
    assert admin_help.index("**/sendvotinggauntlet**") < admin_help.index("**/registerchannel**") \
        < admin_help.index("**/unregisterchannel**") < admin_help.index("**/artchannels**")
    assert "/registerchannel" not in help_text()
```

  Add `"registerchannel", "unregisterchannel", "artchannels"` to `SLASH_ONLY` in `test_parity.py`.
- [ ] **Step 6: Run** those files — expect FAIL.
- [ ] **Step 7: Implement `ArtChannelCog`** with three `@admin_command`s named `registerchannel`,
  `unregisterchannel`, `artchannels`, each `await run(interaction, lambda: art_channel_service.…(str(interaction.channel_id)))`
  (`artchannels` with `ephemeral=True`); descriptions ≤100 characters, e.g. "Check links posted in this channel for AI
  art on Danbooru", "Stop checking links in this channel for AI art", "See which channels are checked for AI art".
  Register the cog in `setup_hook`. Make `SLASH_ONLY_AFTER` ordered so the three follow `sendvotinggauntlet` in that
  order (it maps slash-only name → legacy name it follows; a dict keeps insertion order).
- [ ] **Step 8: Docs.** README: a bullet next to `/resource` in the slash section describing the three commands and
  what a registered channel does (links to X, Bluesky and Pixiv checked against Danbooru; the reply text). CLAUDE.md:
  add the commands to the slash-only lists (`test_parity.py` sentence, `SLASH_ONLY_AFTER` sentence), the cog to the
  cog list, `ART_CHANNEL` to the Schema paragraph, and a line for `004` in Database migrations.
- [ ] **Step 9: Run** the whole suite — expect PASS (`test_descriptions.py` included).
- [ ] **Step 10: Commit** `feat: register art channels with slash-only admin commands`.

---

### Task 3: Danbooru client

**Files:**
- Create: `src/fjormcord/bot/artping/model/danbooru.py`
- Create: `src/fjormcord/bot/artping/danbooru.py`
- Test: `tests/fjormcord/bot/artping/test_danbooru.py`

**Interfaces:**
- Produces: `model.danbooru.DanbooruArtist(id: int, name: str)` (frozen dataclass).
- Produces (`danbooru`): `BASE_URL = "https://danbooru.donmai.us"`; `REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)`;
  `open_session() -> aiohttp.ClientSession` (timeout, `User-Agent: artping-bot`);
  `async get_json(session, path: str, params: dict[str, str]) -> Any` (adds `login`/`api_key` from the settings when
  set, `raise_for_status()`, returns the JSON);
  `async find_artists(session, link: str) -> list[DanbooruArtist]` (`/artists.json`,
  `{"search[url_matches]": link, "only": "id,name,is_deleted"}`, drops `is_deleted` entries);
  `async count_posts(session, tags: str) -> int` (`/counts/posts.json`, `{"tags": tags}`, returns
  `["counts"]["posts"]`). Malformed JSON shapes raise `KeyError`/`TypeError`, which Task 4 catches.

- [ ] **Step 1: Write the failing tests.** For `find_artists` and `count_posts`, monkeypatch `danbooru.get_json` with
  a fake that records `(path, params)` and returns canned JSON. For `get_json` itself, pass a fake session whose
  `get(url, params=...)` records its arguments and returns an async context manager with `raise_for_status()` and
  `async json()`:

```python
def test_find_artists_sends_the_full_link_and_skips_deleted(monkeypatch): ...
    # returns [{"id": 1, "name": "a", "is_deleted": False}, {"id": 2, "name": "b", "is_deleted": True}]
    # assert result == [DanbooruArtist(1, "a")] and params["search[url_matches]"] == "https://x.com/a/status/1"

def test_count_posts(monkeypatch): ...
    # returns {"counts": {"posts": 22}}; assert result == 22 and params == {"tags": "a ai-generated status:any"}

def test_get_json_signs_requests_when_configured(monkeypatch):
    # use_settings(monkeypatch, danbooru_login="bot", danbooru_api_key="key"); params include login/api_key

def test_get_json_is_anonymous_without_login(monkeypatch):
    # example settings; params have no login/api_key
```

- [ ] **Step 2: Run** — expect FAIL.
- [ ] **Step 3: Implement** `model/danbooru.py` and `danbooru.py` per the Interfaces.
- [ ] **Step 4: Run** — expect PASS.
- [ ] **Step 5: Commit** `feat: add Danbooru client`.

---

### Task 4: Detecting AI art in registered channels

**Files:**
- Create: `src/fjormcord/bot/artping/ai_art_detection.py`
- Modify: `src/fjormcord/bot/artping/bot.py` (`on_message`)
- Modify: `README.md`, `CLAUDE.md`
- Test: `tests/fjormcord/bot/artping/test_ai_art_detection.py`, `tests/fjormcord/bot/artping/test_bot.py`

**Interfaces:**
- Consumes: `art_channel_service.is_checked(channel)`, `danbooru.open_session`, `danbooru.find_artists`,
  `danbooru.count_posts`, `Settings.danbooru_include_ai_assisted`.
- Produces (`ai_art_detection`): `REPLY = "AI art detected: A match found in Danbooru"`, `MIN_AI_POSTS = 3`,
  `MAX_LINKS_PER_MESSAGE = 3`, `LINK_PATTERN`;
  `find_links(content: str) -> list[str]` (distinct, in order, at most `MAX_LINKS_PER_MESSAGE`);
  `is_ai_artist(ai_posts: int, all_posts: int) -> bool`;
  `async check_link(session, link: str) -> DanbooruArtist | None` (the matching artist, logged at info level with
  link, name, ID and counts; `None` otherwise);
  `async check_message(message: discord.Message)` (never raises);
  `start_check(message: discord.Message)` (schedules `check_message` with `asyncio.create_task`, keeping the task in a
  module-level set until done).

- [ ] **Step 1: Write the failing pure tests:**

```python
def test_find_links_recognises_supported_sites():
    content = ("look https://x.com/a/status/1 https://fxtwitter.com/b/status/2 https://bsky.app/profile/c.bsky.social/post/3"
               " https://www.pixiv.net/en/artworks/4 https://youtube.com/watch?v=5 https://example.com")
    assert find_links(content) == ["https://x.com/a/status/1", "https://fxtwitter.com/b/status/2",
                                   "https://bsky.app/profile/c.bsky.social/post/3"]   # capped at 3

def test_find_links_strips_wrapping():
    assert find_links("<https://x.com/a/status/1> (https://bsky.app/profile/b), https://i.pximg.net/img/1_p0.png.") == [
        "https://x.com/a/status/1", "https://bsky.app/profile/b", "https://i.pximg.net/img/1_p0.png"]

def test_find_links_dedupes_and_caps():
    assert find_links("https://x.com/a https://x.com/a https://twitter.com/a") == ["https://x.com/a", "https://twitter.com/a"]

@pytest.mark.parametrize(("ai", "total", "expected"),
    [(22, 22, True), (3, 6, True), (2, 2, False), (3, 7, False), (0, 2484, False), (0, 0, False)])
def test_is_ai_artist(ai, total, expected):
    assert is_ai_artist(ai, total) is expected
```

  Supported hosts (with or without `www.`, `http` or `https`): `x.com`, `twitter.com`, `fxtwitter.com`,
  `vxtwitter.com`, `fixupx.com`, `bsky.app/profile/…`, `pixiv.net`, `phixiv.net`, `i.pximg.net`. A link runs until
  whitespace or `<>`; then strip trailing `)`, `,`, `.`, `!`, `?`.
- [ ] **Step 2: Run** — expect FAIL.
- [ ] **Step 3: Implement** `find_links`, `is_ai_artist`, the constants.
- [ ] **Step 4: Run** — expect PASS.
- [ ] **Step 5: Write the failing flow tests**, monkeypatching `danbooru.open_session` (a dummy async context
  manager), `danbooru.find_artists` and `danbooru.count_posts` (fakes keyed by link / tags, recording calls; raising
  `aiohttp.ClientError` where a test needs a failure), and using a channel registered through `art_channel_service`.
  Give `FakeChannel`'s posted messages a `reply` recorder if needed (add it to `tests/fakes.py`, e.g. a `make_message`
  whose `reply` appends `(content, kwargs)` to `message.replies`):
  - `test_ai_artist_link_gets_one_reply`: two matching links → `message.replies == [(REPLY, …)]` once, with
    `mention_author=False` and `allowed_mentions` that mention nobody.
  - `test_human_artist_gets_no_reply` (0 of 2484), `test_unknown_artist_gets_no_reply` (`[]`),
    `test_ambiguous_artist_gets_no_reply` (two artists, and `count_posts` never called).
  - `test_ai_assisted_counts_when_enabled`: 1 generated + 2 assisted of 4 → reply; with
    `use_settings(monkeypatch, danbooru_include_ai_assisted=False)` → no reply and no `ai-assisted` request.
  - `test_failure_on_one_link_does_not_stop_the_others`: first link raises, second matches → one reply; the failure
    is logged (`caplog`).
  - `test_unregistered_channel_is_not_checked` and `test_messages_from_bots_are_not_checked`: `find_artists` never
    called.
  - `test_check_message_never_raises`: `find_artists` raises `RuntimeError` → no exception, logged.
- [ ] **Step 6: Run** — expect FAIL.
- [ ] **Step 7: Implement** `check_link`, `check_message` (bot author → return; `not is_checked(channel)` → return;
  no links → return, so no session is opened; one session per message; per link catch `aiohttp.ClientError`,
  `asyncio.TimeoutError`, `KeyError`, `TypeError`, `ValueError` and log; reply once if any match; outer
  `except Exception` logs), and `start_check`.
- [ ] **Step 8: Hook into the bot.** `ArtPingClient.on_message` calls `ai_art_detection.start_check(message)` before
  `await handle_message(self, message)`. Add to `test_bot.py` a test that `on_message` calls `start_check` with the
  message (monkeypatch it) and still runs commands.
- [ ] **Step 9: Docs.** CLAUDE.md: an Architecture bullet for `ai_art_detection.py` and `danbooru.py` (what the spec's
  Design says, briefly), the `bot.py` bullet's `on_message`, the `[danbooru]` settings in Configuration. README: the
  three `[danbooru]` properties in the configuration list (with how to get an API key), next to the existing ones.
- [ ] **Step 10: Run** the whole suite and ruff — expect PASS, no ruff findings.
- [ ] **Step 11: Commit** `feat: reply to AI art links in registered channels`.

---

## After the last task

Tell the user that production's `config.ini` needs the `[danbooru]` section (`login`, `api_key`,
`include_ai_assisted=true`) before deploying, or the bot won't start; and that migration `004` runs on the next start.
