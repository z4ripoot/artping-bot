# Age-Restricted Channels Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn down slash commands used in age-restricted channels, unless `commands.allow_age_restricted_channels` is on.

**Architecture:** A new boolean setting in `config.py`, and one check at the start of `slash.runner.run`, which every
slash command goes through.

**Tech Stack:** Python, discord.py 2.7, pytest.

**Spec:** `docs/superpowers/specs/2026-11-30-age-restricted-channels-design.md`

## Global Constraints

- Setting: `[commands] allow_age_restricted_channels`, `false` in `config.example.ini`; field `allow_age_restricted_channels: bool`.
- Refusal text, exact: `Commands can't be used in age-restricted channels`, ephemeral, admins included, no cooldown started.
- A channel without `is_nsfw` (DMs, group DMs, `PartialMessageable`) is not age-restricted.

## Review Focus

- A DM: `DMChannel` has no `is_nsfw`; the command must run, not fail with `AttributeError` (test in Task 2).
- A thread in an age-restricted channel: discord.py's `Thread.is_nsfw()` returns its parent's flag, so calling
  `is_nsfw()` covers it; no fake needed.
- An admin in an age-restricted channel is refused too (test in Task 2).
- A refused command must not start the cooldown (test in Task 2).
- `interaction.channel` is `None` (no channel data): treated as not age-restricted (covered by the `getattr` default).

---

### Task 1: The setting

**Files:**
- Modify: `config.example.ini` (`[commands]`), `src/fjormcord/bot/artping/config.py`, `CLAUDE.md` (Configuration list)
- Test: `tests/fjormcord/bot/artping/test_config.py`

- [ ] **Step 1:** In `test_example_is_a_complete_config` assert `settings.allow_age_restricted_channels is False`; in
  `test_settings_are_read_from_the_file` set `("commands", "allow_age_restricted_channels"): "true"` and assert it is `True`.
- [ ] **Step 2:** Run `.venv/Scripts/python -m pytest tests/fjormcord/bot/artping/test_config.py` — FAIL (no attribute).
- [ ] **Step 3:** Add the setting with a comment to the example, the `Settings` field (after `autocomplete_max_choices`),
  parsed with `config.getboolean("commands", "allow_age_restricted_channels")`; mention it in CLAUDE.md's setting list.
- [ ] **Step 4:** Run the config tests — PASS.

### Task 2: The check in the runner

**Files:**
- Modify: `src/fjormcord/bot/artping/slash/runner.py`, `tests/fakes.py` (`FakeChannel(…, nsfw=False)` with `is_nsfw()`)
- Test: `tests/fjormcord/bot/artping/slash/test_runner.py`

**Interfaces:** consumes `read_settings().allow_age_restricted_channels` from Task 1.

- [ ] **Step 1: Tests** (use `FakeInteraction(channel=FakeChannel(nsfw=True))`):
  - `test_age_restricted_channel_is_refused`: replies `[("Commands can't be used in age-restricted channels", True)]`, the call didn't run.
  - `test_age_restricted_channel_refuses_admins`: same with `administrator=True`.
  - `test_age_restricted_refusal_starts_no_cooldown`: after the refusal, the same user's command in a normal channel replies.
  - `test_age_restricted_channel_allowed_by_setting`: `use_settings(monkeypatch, allow_age_restricted_channels=True)`, the reply is public.
  - `test_channel_without_nsfw_flag_is_allowed`: a channel object lacking `is_nsfw`, as a DM's, the reply is public.
- [ ] **Step 2:** Run `.venv/Scripts/python -m pytest tests/fjormcord/bot/artping/slash/test_runner.py` — the refusal tests FAIL.
- [ ] **Step 3:** In `run`, inside the `try` before the admin check: raise `CommandError` with the text above when
  the setting is off and `_is_age_restricted(interaction.channel)`; `_is_age_restricted(channel) -> bool` uses
  `getattr(channel, "is_nsfw", None)`. Document it in CLAUDE.md's `slash/` bullet.
- [ ] **Step 4:** Run the whole suite and ruff — PASS, clean.
- [ ] **Step 5:** Commit the spec, plan and both tasks.
