# Slash commands in age-restricted channels

## Why

The `~` commands only work where the bot can read the channel, and the bot has no access to the server's
age-restricted channels, so they don't work there. Slash commands reach the bot through Discord whatever the bot's
channel access, so they do work there. The bot shouldn't be used in age-restricted channels.

## Goals

- A slash command used in an age-restricted channel is turned down with an ephemeral reply, unless a setting allows it.
- The setting is a new `config.ini` flag.

## Non-goals

- The `~` commands: already restricted by the bot's channel access.
- Buttons and dropdowns (Subscribe, Vote, Track, pages, scoreboard): they only exist on messages the bot posted, so
  in channels it can see.
- Autocomplete: it only suggests names and shows nothing in the channel.
- Hiding the commands from the `/` menu in those channels: Discord has no way to do that per channel (its command
  `nsfw` flag does the opposite, limiting a command to age-restricted channels).

## Approaches

1. Only work where the bot can view the channel (`interaction.app_permissions`). Mirrors the `~` commands exactly.
2. **Chosen:** turn down commands in age-restricted channels (`channel.is_nsfw()`), behind a config flag.
3. No code: turn the commands off per channel in Server Settings → Integrations. Has to be redone for every new channel.

The user picked 2.

## Design

- Setting: `commands.allow_age_restricted_channels` (boolean), `false` in `config.example.ini`; `Settings` field
  `allow_age_restricted_channels: bool`, parsed with `getboolean`. Production has to add it to its `config.ini`.
- Check: in `slash.runner.run`, first, before the admin check and the cooldown, so a refused command starts no
  cooldown: when the setting is off and the interaction's channel is age-restricted, raise
  `CommandError("Commands can't be used in age-restricted channels")`, answered ephemerally like every refusal.
- Age-restricted: `channel.is_nsfw()` where the channel has it (text, voice, stage and forum channels; a thread
  takes its parent's flag). A DM or a channel object without `is_nsfw` counts as not age-restricted.

## My calls (correct me)

- Admins are turned down too: the rule is about the channel, not the user, and the `~` commands don't work there for
  admins either.
- The flag allows rather than blocks (`allow_… = false` blocks), so the safe value is the one written down.
- Tests: a command in an age-restricted channel, or in a thread of one, is refused (ephemeral, no cooldown); it works
  with the flag on, in a normal channel and in a DM; `test_config.py` covers the new setting.
