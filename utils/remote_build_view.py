# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import timedelta

import discord
from services.remote_build_service import plan_remote_build, start_remote_build
from services.travel_time_service import format_travel_time
from services.user_service import get_user_automation
from utils.embeds import error_embed, stamp
from utils.supply_view import describe_cargo
from utils.views import OwnerOnlyView


async def _plan_embed(title: str, plan: dict, vehicle: dict, amount: int, unit, unit_world: dict, color: int) -> discord.Embed:
    unit_name = unit['name'] or f"Unit #{unit['faction_fleet_number']}"
    embed = discord.Embed(
        title=title,
        description=(
            f"**{amount:,}x {vehicle['name']}** built on **{plan['world']['name']}**, "
            f"then sent to **{unit_name}** on **{unit_world['name']}**."
        ),
        color=color,
    )
    embed.add_field(name="Cost", value=describe_cargo(plan['costs']), inline=False)
    if plan['supply']:
        lines = [f"{s['world_name']}: {describe_cargo(s['resources'])}" for s in plan['supply']['shipments'][:10]]
        if len(plan['supply']['shipments']) > 10:
            lines.append(f"{len(plan['supply']['shipments']) - 10} more shipments")
        embed.add_field(name=f"Resources Sent to {plan['world']['name']}", value="\n".join(lines), inline=False)
    if plan['supply_time'] > timedelta(0):
        embed.add_field(name="Resources", value=await format_travel_time(plan['supply_time']), inline=True)
    embed.add_field(name="Build", value=await format_travel_time(plan['build_time']), inline=True)
    embed.add_field(name="Convoy", value=await format_travel_time(plan['convoy_time']), inline=True)
    embed.add_field(
        name="Total Time",
        value=f"{await format_travel_time(plan['total_time'])}, {stamp(discord.utils.utcnow() + plan['total_time'], 'f')}",
        inline=False,
    )
    return embed


async def _start(faction, unit, unit_world: dict, vehicle: dict, amount: int, world_id: int, color: int) -> discord.Embed:
    try:
        result = await start_remote_build(faction.id, unit, unit_world, vehicle, amount, world_id)
    except ValueError as e:
        return error_embed("Nothing Ordered", str(e))
    title = "Waiting for Resources" if result['is_waiting'] else "Vehicle Construction Ordered"
    embed = await _plan_embed(title, result, vehicle, amount, unit, unit_world, color)
    embed.add_field(name="Temporary Unit", value=f"#{result['unit_number']}", inline=True)
    stopped = [s['world_name'] for s in result['sent'] if s['intercepted']]
    if stopped:
        embed.add_field(
            name="Stopped by a Blockade",
            value=f"{', '.join(stopped)[:900]}. The build starts once the resources get through.",
            inline=False,
        )
    return embed


class RemoteBuildView(OwnerOnlyView):
    def __init__(self, owner_id: int, faction, unit, unit_world: dict, vehicle: dict, amount: int, world_id: int, color: int):
        super().__init__(owner_id)
        self.order = (faction, unit, unit_world, vehicle, amount, world_id, color)
        self.color = color
        self.used = False

    @discord.ui.button(label="Build", style=discord.ButtonStyle.success)
    async def build_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        await interaction.response.defer()
        if self.used:
            return
        self.used = True
        self.stop()
        await interaction.edit_original_response(embed=await _start(*self.order), view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        self.stop()
        embed = discord.Embed(title="Order Cancelled", description="Nothing was ordered.", color=self.color)
        await interaction.response.edit_message(embed=embed, view=None)


async def offer_remote_build(interaction: discord.Interaction, faction, unit, unit_world: dict, vehicle: dict,
                             amount: int, color: int) -> bool:
    plan = await plan_remote_build(faction.id, unit_world, vehicle, amount)
    if plan is None:
        return False
    if plan['lacking']:
        await interaction.followup.send(embed=error_embed(
            "Not Enough Resources",
            f"**{plan['world']['name']}** has the factories, but you are still missing {describe_cargo(plan['lacking'])}."
        ))
        return True

    world_id = plan['world']['id']
    automation = await get_user_automation(interaction.user.id)
    if automation['auto_convoy'] and (automation['auto_transfer'] or not plan['supply']):
        embed = await _start(faction, unit, unit_world, vehicle, amount, world_id, color)
        await interaction.followup.send(embed=embed)
        return True

    embed = await _plan_embed("Build on Another World?", plan, vehicle, amount, unit, unit_world, color)
    view = RemoteBuildView(interaction.user.id, faction, unit, unit_world, vehicle, amount, world_id, color)
    await interaction.followup.send(embed=embed, view=view)
    return True
