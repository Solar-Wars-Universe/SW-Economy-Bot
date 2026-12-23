# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands
from services.faction_service import list_hibernated_factions, set_hibernated
from services.validation_service import require_faction
from utils.autocomplete import faction_autocomplete
from utils.checks import require_access_level
from utils.embeds import error_embed, success_embed
from utils.faction_utils import hex_to_int

list_group = app_commands.Group(name="list", description="List commands")


@app_commands.command(name="hibernate", description="Hide a faction's fleets and block its actions (staff)")
@app_commands.describe(faction="Faction name", enabled="True to hibernate, False to wake it up")
@require_access_level(4)
async def hibernate(interaction: discord.Interaction, faction: str, enabled: bool = True):
    await interaction.response.defer()

    r_faction = await require_faction(faction)
    if not r_faction.ok: return await interaction.followup.send(embed=error_embed("Error", r_faction.error))
    faction_data = r_faction.data

    if faction_data.hibernated == enabled:
        state = "already under hibernation" if enabled else "not under hibernation"
        await interaction.followup.send(embed=error_embed("Error", f"{faction_data.display_name} is {state}."))
        return

    await set_hibernated(faction_data.id, enabled)
    if enabled:
        embed = success_embed(
            "Faction Hibernated",
            f"**{faction_data.display_name}** is under hibernation. Its fleets are hidden and it cannot act."
        )
    else:
        embed = success_embed("Faction Awake", f"**{faction_data.display_name}** is active again.")
    embed.color = hex_to_int(faction_data.color)
    await interaction.followup.send(embed=embed)


@list_group.command(name="hibernate", description="List factions under hibernation")
@require_access_level(0)
async def list_hibernate(interaction: discord.Interaction):
    await interaction.response.defer()
    names = [f.display_name for f in await list_hibernated_factions()]
    description = "\n".join(names) if names else "No factions are under hibernation."
    if len(description) > 4000:
        description = description[:4000].rsplit("\n", 1)[0]
    embed = success_embed(title=f"Hibernating Factions ({len(names)})", description=description)
    await interaction.followup.send(embed=embed)


async def setup(bot):
    hibernate.autocomplete('faction')(faction_autocomplete)
    bot.tree.add_command(hibernate)
    bot.tree.add_command(list_group)
