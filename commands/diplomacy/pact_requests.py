# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands
from utils.checks import require_access_level
from utils.embeds import success_embed, error_embed
from utils.faction_utils import get_faction_by_id, hex_to_int, is_faction_leader
from services.pact_request_service import accept_request, deny_request, list_requests
from services.validation_service import require_faction


async def _require_led_faction(interaction: discord.Interaction, faction: str):
    result = await require_faction(faction)
    if not result.ok:
        await interaction.followup.send(embed=error_embed("Error", result.error))
        return None
    if not await is_faction_leader(interaction.user.id, result.data):
        await interaction.followup.send(embed=error_embed("Access Denied", "You must be the faction leader or have admin privileges for this faction's pact requests."))
        return None
    return result.data


async def _names(faction_ids: list) -> str:
    factions = [await get_faction_by_id(faction_id) for faction_id in faction_ids]
    return ", ".join(faction.display_name for faction in factions if faction)


async def _accept(request_id: int, faction_data, confirm_removals: bool) -> dict:
    result = await accept_request(request_id, faction_data.id, confirm_removals)
    request = result['request']
    leaving = await _names(result['at_risk_faction_ids'])
    if not result['joined']:
        embed = discord.Embed(
            title="Confirm Acceptance",
            description=f"With **{request.faction_name}** in **{request.pact_name}**, these members could no longer pay and will be REMOVED from the pact:\n{leaving}",
            color=0xFF6600,
        )
        return {'embed': embed, 'needs_confirmation': True}
    embed = success_embed(
        title="Request Accepted",
        description=f"**{request.faction_name}** has joined **{request.pact_name}** ({request.pact_type}).\n\n"
                    f"**Total Members:** {result['member_count']}"
                    + (f"\n**Removed:** {leaving}" if leaving else "")
    )
    embed.color = hex_to_int(faction_data.color)
    return {'embed': embed, 'needs_confirmation': False}


class ConfirmAcceptanceView(discord.ui.View):
    def __init__(self, user_id: int, request_id: int, faction_data):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.request_id = request_id
        self.faction_data = faction_data

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.user_id:
            return True
        await interaction.response.send_message(embed=error_embed("Access Denied", "Only the person who used the command can confirm."), ephemeral=True)
        return False

    @discord.ui.button(label="Accept and remove them", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            embed = (await _accept(self.request_id, self.faction_data, True))['embed']
        except (ValueError, LookupError, PermissionError) as e:
            embed = error_embed("Error", str(e))
        await interaction.edit_original_response(embed=embed, view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(embed=error_embed("Cancelled", "The request is still waiting."), view=None)


@app_commands.command(name="requests", description="View requests to join pacts, received and sent")
@app_commands.describe(faction="Your faction name")
@require_access_level(0)
async def pact_requests(interaction: discord.Interaction, faction: str):
    await interaction.response.defer(ephemeral=True)
    faction_data = await _require_led_faction(interaction, faction)
    if faction_data is None:
        return

    pending = [r for r in await list_requests(faction_data.id) if r.status == "pending"]
    received = [f"`#{r.id}` **{r.faction_name}** asks to join **{r.pact_name}**, <t:{int(r.requested_at.timestamp())}:R>" for r in pending if r.leader_id == faction_data.id]
    sent = [f"`#{r.id}` **{r.pact_name}**, waiting for **{r.leader_name}**" for r in pending if r.faction_id == faction_data.id]
    embed = success_embed(title="Pact Requests", description="Answer with `/pact decide`." if received else "No requests to answer.")
    if received:
        embed.add_field(name="Received", value="\n".join(received)[:1024], inline=False)
    if sent:
        embed.add_field(name="Sent", value="\n".join(sent)[:1024], inline=False)
    embed.color = hex_to_int(faction_data.color)
    await interaction.followup.send(embed=embed)


@app_commands.command(name="decide", description="Accept or deny a request to join a pact you lead")
@app_commands.describe(faction="Your faction name (Pact Leader)", request_id="The request ID shown in /pact requests", accept="Accept the request, or deny it")
@require_access_level(0)
async def pact_decide(interaction: discord.Interaction, faction: str, request_id: int, accept: bool):
    await interaction.response.defer()
    faction_data = await _require_led_faction(interaction, faction)
    if faction_data is None:
        return

    try:
        if accept:
            result = await _accept(request_id, faction_data, False)
            if result['needs_confirmation']:
                await interaction.followup.send(embed=result['embed'], view=ConfirmAcceptanceView(interaction.user.id, request_id, faction_data))
                return
            embed = result['embed']
        else:
            request = await deny_request(request_id, faction_data.id)
            embed = success_embed(title="Request Denied", description=f"**{request.faction_name}** will not join **{request.pact_name}**.")
    except (ValueError, LookupError, PermissionError) as e:
        embed = error_embed("Error", str(e))
    await interaction.followup.send(embed=embed)


async def setup(bot):
    pass
