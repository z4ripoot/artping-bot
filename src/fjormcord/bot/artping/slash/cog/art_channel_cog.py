import discord
from discord.ext import commands

from fjormcord.bot.artping.service import art_channel_service
from fjormcord.bot.artping.slash.runner import admin_command, run


class ArtChannelCog(commands.Cog):
    # Slash-only: these commands have no ~ version
    @admin_command(name="registerchannel", description="Check links posted in this channel for AI art on Danbooru")
    async def register_channel(self, interaction: discord.Interaction):
        await run(interaction, lambda: art_channel_service.register_channel(str(interaction.channel_id)))

    @admin_command(name="unregisterchannel", description="Stop checking links in this channel for AI art")
    async def unregister_channel(self, interaction: discord.Interaction):
        await run(interaction, lambda: art_channel_service.unregister_channel(str(interaction.channel_id)))

    @admin_command(name="artchannels", description="See which channels are checked for AI art")
    async def art_channels(self, interaction: discord.Interaction):
        await run(interaction, art_channel_service.list_channels, ephemeral=True)
