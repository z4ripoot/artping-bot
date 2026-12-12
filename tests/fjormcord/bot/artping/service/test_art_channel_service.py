from types import SimpleNamespace

from fjormcord.bot.artping.service.art_channel_service import (
    is_checked,
    list_channels,
    register_channel,
    unregister_channel,
)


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
    assert not is_checked(SimpleNamespace(id=99, parent_id=20))
