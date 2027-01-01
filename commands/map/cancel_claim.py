# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands

from services.land_claim_service import cancel_claim as cancel_claim_service
from services.land_claim_service import get_cancellable_claims, get_claim
from services.user_service import get_user_access_level
from utils.checks import require_access_level
from utils.embeds import error_embed, success_embed
from utils.faction_utils import get_faction_by_id, hex_to_int, is_faction_leader

STAFF_LEVEL = 4


def land_of(claim) -> str:
    return f"of {claim.from_name} on {claim.world_name}" if claim.from_name else f"on {claim.world_name}"


async def claim_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[int]]:
    is_staff = await get_user_access_level(interaction.user.id) >= STAFF_LEVEL
    claims = await get_cancellable_claims(interaction.user.id, is_staff)
    labels = [(f"{c.id}: {c.faction_name}, {c.hexes:,} hex(es) {land_of(c)}"[:100], c.id) for c in claims]
    return [app_commands.Choice(name=label, value=claim_id) for label, claim_id in labels if current.lower() in label.lower()][:25]


@app_commands.command(name="cancel-claim", description="Cancel a website land claim or conquest before it takes effect")
@app_commands.describe(claim="Number of the claim")
@app_commands.autocomplete(claim=claim_autocomplete)
@require_access_level(0)
async def cancel_claim(interaction: discord.Interaction, claim: int):
    await interaction.response.defer(ephemeral=True)

    pending = await get_claim(claim)
    if not pending:
        await interaction.followup.send(embed=error_embed("Error", f"Claim {claim} is not pending."))
        return

    if not await is_faction_leader(interaction.user.id, await get_faction_by_id(pending.faction_id)):
        await interaction.followup.send(embed=error_embed("Error", "Only the leader of the nation or staff can cancel this claim."))
        return

    try:
        refund = await cancel_claim_service(claim)
    except ValueError as e:
        await interaction.followup.send(embed=error_embed("Error", str(e)))
        return

    embed = success_embed(
        title="Conquest Cancelled" if pending.from_name else "Claim Cancelled",
        description=f"**{pending.faction_name}** no longer takes **{pending.hexes:,}** hex(es) {land_of(pending)}.",
    )
    embed.color = hex_to_int(pending.color)
    embed.add_field(name="Refund", value=f"{refund:,} Influence", inline=True)
    await interaction.followup.send(embed=embed)


async def setup(bot):
    bot.tree.add_command(cancel_claim)
