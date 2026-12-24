# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands
from utils.autocomplete import faction_autocomplete
from utils.checks import require_access_level
from utils.currency import handle_return
from utils.embeds import error_embed, success_embed
from utils.faction_utils import hex_to_int
from services.gift_service import claim_income_gift
from services.validation_service import require_faction

GIFT_KEY = "christmas"
GIFT_ORDER = ('ER', 'Influence', 'U-CM', 'U-EL', 'U-CS', 'CM', 'EL', 'CS', 'Population')


@app_commands.command(name="merry", description="Give a faction one free income for Christmas")
@app_commands.describe(faction="Faction that receives the gift, once per faction")
@app_commands.autocomplete(faction=faction_autocomplete)
@require_access_level(0)
async def merry(interaction: discord.Interaction, faction: str):
    await interaction.response.defer()

    r_faction = await require_faction(faction)
    if not r_faction.ok: return await interaction.followup.send(embed=error_embed("Error", r_faction.error))
    faction_data = r_faction.data

    try:
        gift = await claim_income_gift(GIFT_KEY, faction_data.id, interaction.user.id)
    except ValueError as e:
        await interaction.followup.send(embed=error_embed("Error", str(e)))
        return

    totals = gift['totals']
    lines = [f"**{faction_data.display_name}** received one free income, after upkeep and trades."]
    lines += [f"**{name}:** {'+' if totals[name] > 0 else ''}{handle_return(totals[name])}" for name in GIFT_ORDER if totals.get(name)]
    embed = success_embed(title=gift['title'], description="\n".join(lines))
    embed.color = hex_to_int(faction_data.color)
    await interaction.followup.send(embed=embed)


async def setup(bot):
    bot.tree.add_command(merry)
