# AI art detection via Danbooru — design

## Intent

Fjormcord's art channels are for art by human artists. People sometimes post links to AI-generated art without
knowing it. The bot should spot links to posts by known AI prompters and say so, using Danbooru's artist database as
the source of truth: Danbooru tags fully AI-generated posts `ai-generated` (and deletes them, since its upload rules
ban them), so an artist whose posts there are mostly tagged that way is a known AI prompter. Unless configured
otherwise, AI-assisted art (tagged `ai-assisted`: AI output with human editing) counts as AI art too.

The check is about the **artist behind the link**, not the picture itself, so the reply says "detected" based on a
match in Danbooru. It doesn't link to Danbooru (decided with the user).

## Goals

- Admins register the channels to check, so Danbooru is only called for links posted there.
- In a registered channel, every message with a link to an X/Twitter, Bluesky or Pixiv post or profile is checked;
  when the link's artist is a known AI prompter, the bot replies:

  ```
  AI art detected: A match found in Danbooru
  ```

## Non-goals

- Analysing the image itself (no AI-detection model or paid detection service).
- Deleting, hiding or otherwise moderating the message; the reply is the whole action.
- Sites other than X/Twitter, Bluesky and Pixiv (Danbooru knows more; they can be added later by extending the link
  pattern).
- Re-checking edited messages.

## Anti-goals

- Flagging human artists. A single mis-tagged post must not make a human artist a match (see the threshold).
- Calling Danbooru for messages outside registered channels, or for links to other sites.
- Pinging the poster or anyone else with the reply.
- Delaying or breaking commands: a failing or slow Danbooru never affects the `~` commands or anything else in
  `on_message`.

## What Danbooru offers (verified against the live API, 2026-12-09)

- `GET /artists.json?search[url_matches]=<full link>` resolves a link to the artist entries holding that account's
  URL. It works for new posts Danbooru has never seen, because it matches the account in the link:
  - X: `x.com/<handle>`, `x.com/<handle>/status/<id>`, `twitter.com/…`, `fxtwitter.com/…`, `vxtwitter.com/…`,
    `fixupx.com/…`, case-insensitive. `x.com/i/status/<id>` (no handle) only resolves for posts Danbooru already has.
  - Bluesky: `bsky.app/profile/<handle or did:plc:…>` and `…/post/<id>`.
  - Pixiv: `pixiv.net/users/<id>`, `pixiv.net/(en/)artworks/<id>` (Danbooru looks the author up on Pixiv),
    `phixiv.net/artworks/<id>`, `i.pximg.net/…` image links.
  - A bare handle (no URL) does a substring match (`dove` → 20 artists), so the bot always sends the full link.
- `GET /counts/posts.json?tags=<artist name> ai-generated status:any` and `…tags=<artist name> status:any` give the
  artist's AI-generated and total post counts, deleted posts included (`status:any`), which is where AI posts end up.
  `ai-assisted` (AI art with human editing, which Danbooru allows, so those posts are usually not deleted) is counted
  the same way: `…tags=<artist name> ai-assisted status:any`.
- A search takes at most 2 tags (`status:` doesn't count) for anonymous users and basic accounts, so
  `<artist> ~ai-generated ~ai-assisted` (OR) is refused with `TagLimitError`; the two AI tags are counted in separate
  requests and added. A post carries one of the two tags, not both.
- Examples: `x.com/Ironicboboguy/status/<new id>` → `ironicboboguy`, 22 of 22 AI-generated (a match);
  `x.com/kantoku_5th/status/<new id>` → `kantoku`, 0 of 2484 (no match); an account Danbooru doesn't know → `[]`.
- Requests are authenticated with a Danbooru account's login and API key (`login` and `api_key` parameters, or HTTP
  basic auth), which raises the rate limits. Danbooru expects a descriptive `User-Agent`.

## Approaches

1. **Check each message as it arrives (chosen).** In `on_message`, for a registered channel, find the supported links
   and run the Danbooru check. Simple, fits how the bot already works (`voting_gauntlet.py`
   already uses `aiohttp`); the reply appears a second or two after the post.
2. **Queue checks for a background task.** Smooths bursts, but more code and failure modes, and an art channel
   doesn't post fast enough to need it.
3. **Authenticate with a Danbooru account and API key.** Higher rate limits, at the cost of a secret in `config.ini`.

Chosen: **1 together with 3** — the user will register a Danbooru account for an API key.

## Design

### Registered channels

- New table in migration `db/migrations/004_…sql`: `ART_CHANNEL` with `CHANNEL_ID TEXT PRIMARY KEY` (Discord ID text,
  like user IDs elsewhere). Repository `repository/art_channel_repository.py`, service
  `service/art_channel_service.py`.
- Commands, **slash-only** (decided with the user: no `~` versions, so no legacy handlers and no `COMMANDS` entries),
  admin-only (`runner.admin_command`, so guild-only), acting on the channel the command is used in (no channel
  argument), in a new cog (e.g. `slash/cog/art_channel_cog.py`, added in `setup_hook` like the others):
  - `/registerchannel`: registers the current channel for AI art checks; registering it twice answers that it already
    is.
  - `/unregisterchannel`: removes it; answers when it wasn't registered.
  - `/artchannels`: lists the registered channels as `<#id>` mentions, or says there are none.
- The services still take typed arguments (the channel ID) and return the reply, as every service does.
- Being slash-only means following what `/resource`, `/lorenz` and `/chromk` already do:
  - `tests/fjormcord/bot/artping/slash/test_parity.py`: add the three names to `SLASH_ONLY`, and update its comment.
  - `/help`: `show_slash_help` only lists slash commands placed after a legacy command through `SLASH_ONLY_AFTER`, so
    map the three to the last admin command, `sendvotinggauntlet`, so they show in `### Admin Commands` (admins only)
    in that order. `~help` doesn't list them.
  - README: list them with the other slash-only commands (next to `/resource`), not in the `~` command table.
  - CLAUDE.md: mention them where it lists the slash-only commands (`test_parity.py`, `SLASH_ONLY_AFTER`).
- The art channels are plain text channels (confirmed by the user), so acting on the current channel is enough; forum
  and media channels need not be supported.
- A thread counts as registered when its parent channel is (my call: art is often discussed in threads under the art
  channel). Running a command inside a thread acts on the thread itself, like any channel.
- Slash descriptions of at most 100 characters; `test_descriptions.py` covers them.

### The check

- Runs from `legacy.dispatch.handle_message` (or `ArtPingClient.on_message` next to it) for every non-bot message in a
  registered channel, **before** the early returns for empty content and the `~` prefix, and as a separate task
  (`asyncio.create_task`, reference kept until done) so command handling is never delayed. Not a command: no cooldown,
  no admin check.
- Links are taken from `message.content` with a pattern for the supported hosts above (with or without `www.`); at
  most `MAX_LINKS_PER_MESSAGE` = 3 distinct links per message are checked (my call; limits requests per message).
- Per link:
  1. `artists.json?search[url_matches]=<link>`, skipping deleted artist entries (`is_deleted`). No artist → no match.
     More than one artist → no match (my call: ambiguous, and a false positive is worse than a miss).
  2. Count the artist's `ai-generated` posts and all posts, both `status:any`; when `danbooru.include_ai_assisted` is
     `true`, also count their `ai-assisted` posts (a separate request, see the tag limit above). `ai_posts` is the
     `ai-generated` count, plus the `ai-assisted` count when included. Up to 4 requests per link.
  3. **Match** when `ai_posts >= MIN_AI_POSTS` (3) and `ai_posts * 2 >= all_posts` (at least half). Module constants,
     not settings (my call: fewer settings for production to maintain; easy to change in code).
- The reply is the same whether the match came from `ai-generated` or `ai-assisted` posts (my call: the user's
  wording covers both).
- One reply per message when any link matches, however many links or artists matched: `message.reply(...)` with
  `mention_author=False` and `allowed_mentions=AllowedMentions.none()`, text exactly
  `AI art detected: A match found in Danbooru`. No Danbooru link, artist name or counts in the reply (decided with the
  user).
- Each match is logged at info level with the link, the Danbooru artist name and ID, and the counts (my call: so an
  admin who doubts a reply can check it in the log).
- No cache (decided with the user): every link is looked up fresh. An art channel's volume stays far below Danbooru's
  rate limits, and a refused request is handled like any failure below. A cache can be added later if needed.
- Failures (network error, timeout, non-200, 429 rate limit, unexpected JSON) are logged and the link is treated as no
  match; nothing is replied and nothing escapes the task.
- HTTP: `aiohttp` with a timeout (as `voting_gauntlet.REQUEST_TIMEOUT`), `User-Agent: artping-bot`, authenticated with
  the configured login and API key. Keep the Danbooru calls in their own module (e.g. `danbooru.py` or
  `service/danbooru_service.py`) behind small functions (`find_artists(link)`, `count_posts(tags)`) so tests replace
  them without real HTTP.

### Configuration

New section in `config.example.ini`, `Settings` fields and parsing in `load_settings`:

```
[danbooru]
# Login of the Danbooru account whose API key signs the AI art checks; empty sends them anonymously
login=
# API key of that account (Danbooru: My Account > API Key); never commit a real key. Empty sends them anonymously
api_key=
# Whether posts tagged ai-assisted (AI art with human editing) count as AI art too (true/false), next to ai-generated
include_ai_assisted=true
```

All three must be present (the bot has no defaults; `true` is the example's and production's intended value); both
`login` and `api_key` empty means anonymous requests (lower rate limits, still works); one set without the other stops
the bot at startup with a message (my call). `include_ai_assisted` is parsed as a boolean like
`commands.allow_age_restricted_channels`; anything else stops the bot. Changes apply on restart. Production's
`config.ini` must get the section before the update, or the bot won't start — tell the user when this ships.

## Left to the builder

- Exact module names and where the hook sits (`dispatch` vs. `bot.on_message`), as long as the ordering and
  non-blocking rules above hold.
- The link regex details, and URL normalization (e.g. stripping query strings).
- Wording of the register/unregister/list replies and their help texts.
- Test approach for the HTTP layer (monkeypatching the Danbooru functions is expected; the tests must not reach
  Danbooru).
