# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from services.supply_service import plan_supply, send_supply, survey_supply
from services.user_service import get_user_automation
from utils.currency import handle_return
from utils.economy_errors import InsufficientResources
from utils.embeds import error_embed, stamp
from utils.faction_utils import hex_to_int
from utils.views import OwnerOnlyView


def describe_cargo(resources: dict) -> str:
    return ", ".join(f"{handle_return(amount)} {name}" for name, amount in resources.items())


def _describe_lacking(lacking: dict, world: dict) -> str:
    local = {name: amount for name, amount in lacking.items() if name in ('Population', 'Military')}
    shared = {name: amount for name, amount in lacking.items() if name not in local}
    lines = []
    if shared:
        lines.append(f"Counting all your worlds, you are still missing {describe_cargo(shared)}.")
    if local:
        lines.append(f"**{world['name']}** is missing {describe_cargo(local)}, which cannot be sent there.")
    return "\n".join(lines)


def _offer_embed(plan: dict, world: dict, color: int) -> discord.Embed:
    now = discord.utils.utcnow()
    embed = discord.Embed(
        title="Missing Resources",
        description=(
            f"**{world['name']}** is missing {describe_cargo(plan['missing'])}.\n"
            f"Your other worlds can send it. Repeat the purchase once it arrives."
        ),
        color=color,
    )
    for shipment in plan['shipments'][:20]:
        embed.add_field(
            name=shipment['world_name'],
            value=f"{describe_cargo(shipment['resources'])}\nArrives {stamp(now + shipment['travel_time'], 'R')}",
            inline=False,
        )
    if len(plan['shipments']) > 20:
        embed.add_field(name="More Worlds", value=f"{len(plan['shipments']) - 20} more shipments", inline=False)
    return embed


async def _send_and_describe(faction_id: int, world: dict, costs: dict, color: int) -> discord.Embed:
    plan = await plan_supply(faction_id, world, costs)
    if plan is None:
        return error_embed("Nothing Sent", "Stock changed and this transfer is no longer needed or possible. Try the purchase again.")

    result = await send_supply(faction_id, world, plan)
    if not result['sent']:
        return error_embed("Nothing Sent", "None of the transfers could be created. Try again.")

    embed = discord.Embed(
        title="Resources Sent",
        description=f"Transfers are heading to **{world['name']}**. Repeat the purchase once they arrive.",
        color=color,
    )
    for shipment in result['sent'][:20]:
        status = "Stopped by a blockade" if shipment['intercepted'] else f"Arrives {stamp(shipment['arrival_time'], 'R')}"
        embed.add_field(
            name=f"{shipment['world_name']}, transfer {shipment['transfer_id']}",
            value=f"{describe_cargo(shipment['resources'])}\n{status}",
            inline=False,
        )
    if len(result['sent']) > 20:
        embed.add_field(name="More Transfers", value=f"{len(result['sent']) - 20} more sent", inline=False)
    if result['failed']:
        names = ", ".join(s['world_name'] for s in result['failed'])
        embed.add_field(name="Not Sent", value=names[:1024], inline=False)
    return embed


class SupplyOfferView(OwnerOnlyView):
    def __init__(self, owner_id: int, faction_id: int, world: dict, costs: dict, color: int):
        super().__init__(owner_id)
        self.faction_id = faction_id
        self.world = world
        self.costs = costs
        self.color = color
        self.used = False

    @discord.ui.button(label="Transfer Resources", style=discord.ButtonStyle.success)
    async def send_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        await interaction.response.defer()
        if self.used:
            return
        self.used = True
        self.stop()
        embed = await _send_and_describe(self.faction_id, self.world, self.costs, self.color)
        await interaction.edit_original_response(embed=embed, view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        self.stop()
        embed = discord.Embed(title="Transfer Cancelled", description="Nothing was sent.", color=self.color)
        await interaction.response.edit_message(embed=embed, view=None)


async def offer_supply(interaction: discord.Interaction, faction, world, error: ValueError) -> bool:
    if world is None or not isinstance(error, InsufficientResources):
        return False
    survey = await survey_supply(faction.id, world, error.costs)
    color = hex_to_int(faction.color)
    if survey['lacking']:
        await interaction.followup.send(embed=error_embed(
            "Not Enough Resources", _describe_lacking(survey['lacking'], world)
        ))
        return True
    if survey['short'] and not survey['missing']:
        embed = discord.Embed(
            title="Resources on the Way",
            description=f"**{world['name']}** has everything {stamp(survey['arrival'], 'R')}. Repeat the purchase then.",
            color=color,
        )
        await interaction.followup.send(embed=embed)
        return True
    plan = await plan_supply(faction.id, world, error.costs, survey)
    if plan is None:
        return False

    automation = await get_user_automation(interaction.user.id)
    if automation['auto_transfer']:
        embed = await _send_and_describe(faction.id, world, error.costs, color)
        await interaction.followup.send(embed=embed)
        return True

    view = SupplyOfferView(interaction.user.id, faction.id, world, error.costs, color)
    await interaction.followup.send(embed=_offer_embed(plan, world, color), view=view)
    return True
