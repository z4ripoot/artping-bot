from types import SimpleNamespace

from fjormcord.bot.artping.slash.cog.help_cog import HelpCog, show_slash_help
from tests.fakes import FakeInteraction, invoke, registered_slash_commands, use_settings


def help_text(administrator=False):
    return "\n".join(show_slash_help(registered_slash_commands(), administrator).texts)


def test_help_starts_with_the_title_and_the_tips():
    out = show_slash_help(registered_slash_commands(), administrator=False)

    assert out.texts[0].splitlines() == [
        "## Commands",
        "Options in brackets are optional",
        "The same commands also work with ~, type ~help",
    ]


def test_help_lists_the_slash_commands_in_the_sections_of_legacy_help():
    out = show_slash_help(registered_slash_commands(), administrator=False)

    assert out.texts[1].splitlines()[:3] == [
        "### Art Ping Commands",
        "**/artping character [character2 … character10]**",
        "Ping users for art of these characters",
    ]
    assert out.texts[2].startswith("### Gacha Currency Commands\n**/setcurrency currency amount**\n")
    assert "**/scoreboard currency [page]**" in out.texts[2]


def test_help_lists_resource_after_resources_and_leaves_out_the_easter_eggs():
    text = help_text()

    assert text.index("**/resources**") < text.index("**/resource name**") < text.index("**/help**")
    assert "/lorenz" not in text
    assert "/chromk" not in text


def test_help_lists_the_optional_characters_of_a_short_artping_one_by_one(monkeypatch):
    use_settings(monkeypatch, art_ping_slash_max_characters=3)

    out = show_slash_help(registered_slash_commands(), administrator=False)

    assert "**/artping character [character2] [character3]**" in out.texts[1]


def test_help_hides_admin_commands_from_non_admins():
    out = show_slash_help(registered_slash_commands(), administrator=False)

    assert len(out.texts) == 4
    assert out.texts[3].startswith("### Reminder Commands\n**/closingtimes**\n")
    assert "/removecharacter" not in "\n".join(out.texts)


def test_help_lists_every_command_but_the_easter_eggs_for_admins():
    out = show_slash_help(registered_slash_commands(), administrator=True)

    assert out.texts[4].startswith("### Admin Commands\n")
    for command in registered_slash_commands():
        if command.name not in ("lorenz", "chromk"):
            assert f"**/{command.name}" in "\n".join(out.texts)


def test_admin_help_fits_one_message(monkeypatch):
    use_settings(monkeypatch, art_ping_slash_max_characters=25)

    assert sum(len(text) for text in show_slash_help(registered_slash_commands(), administrator=True).texts) <= 4000


def test_help_is_private_and_reads_the_registered_commands():
    commands = registered_slash_commands()
    interaction = FakeInteraction(administrator=True)
    interaction.client.tree = SimpleNamespace(get_commands=lambda guild=None: commands)

    cog = HelpCog()
    invoke(cog.help, interaction, cog)

    [sent] = interaction.sent
    assert sent.ephemeral is True
    assert sent.content.startswith("## Commands\n")
    assert "Admin Commands" in sent.content


def test_art_channel_commands_are_listed_last_for_admins_only():
    admin_help = help_text(administrator=True)

    positions = [
        admin_help.index(f"**/{name}**")
        for name in ["sendvotinggauntlet", "registerchannel", "unregisterchannel", "artchannels"]
    ]
    assert positions == sorted(positions)
    assert "/registerchannel" not in help_text()
