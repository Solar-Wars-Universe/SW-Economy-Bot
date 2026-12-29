# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands
from utils.checks import require_access_level
from utils.embeds import success_embed, error_embed
from utils.faction_utils import hex_to_int, is_faction_leader
from services.pact_request_service import request_join
from services.validation_service import require_faction


@app_commands.command(name="join", description="Ask to join a diplomatic pact")
@app_commands.describe(faction="Faction name", pact_id="Pact ID to join")
@require_access_level(0)
async def join_pact(interaction: discord.Interaction, faction: str, pact_id: int):
    await interaction.response.defer()

    r_faction_data = await require_faction(faction)
    if not r_faction_data.ok: return await interaction.followup.send(embed=error_embed("Error", r_faction_data.error))
    faction_data = r_faction_data.data

    if not await is_faction_leader(interaction.user.id, faction_data):
        await interaction.followup.send(embed=error_embed("Access Denied", "You must be the faction leader or have admin privileges to ask on its behalf."))
        return

    try:
        request = await request_join(pact_id, faction_data.id)
    except (ValueError, LookupError) as e:
        await interaction.followup.send(embed=error_embed("Error", str(e)))
        return

    embed = success_embed(
        title="Request Sent",
        description=f"**{faction_data.display_name}** asks to join **{request.pact_name}** ({request.pact_type}).\n\n"
                    f"**{request.leader_name}** can answer with `/pact decide` and request ID {request.id}."
    )
    embed.color = hex_to_int(faction_data.color)
    await interaction.followup.send(embed=embed)


async def setup(bot):
    pass
