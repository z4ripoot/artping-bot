import pytest

from fjormcord.bot.artping.slash.cog.art_channel_cog import ArtChannelCog
from tests.fakes import FakeChannel, FakeInteraction, invoke


@pytest.fixture
def cog():
    return ArtChannelCog()


def admin_interaction():
    return FakeInteraction(administrator=True, channel=FakeChannel(10))


def test_register_channel(cog):
    interaction = admin_interaction()

    invoke(cog.register_channel, interaction, cog)

    assert interaction.sent[0].content == "<#10> is now checked for AI art"


def test_unregister_channel(cog):
    invoke(cog.register_channel, admin_interaction(), cog)
    interaction = admin_interaction()

    invoke(cog.unregister_channel, interaction, cog)

    assert interaction.sent[0].content == "<#10> is no longer checked for AI art"


def test_art_channels_are_listed_privately(cog):
    invoke(cog.register_channel, admin_interaction(), cog)
    interaction = admin_interaction()

    invoke(cog.art_channels, interaction, cog)

    assert interaction.sent[0][:2] == ("Channels checked for AI art: <#10>", True)


@pytest.mark.parametrize("command", ["register_channel", "unregister_channel", "art_channels"])
def test_commands_are_for_admins_only(cog, command):
    interaction = FakeInteraction(channel=FakeChannel(10))

    invoke(getattr(cog, command), interaction, cog)

    assert interaction.sent[0][:2] == ("This command is for admins only", True)
