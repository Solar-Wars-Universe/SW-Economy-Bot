# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands
from utils.checks import require_access_level
from utils.embeds import success_embed, error_embed
from utils.currency import handle_return, parse_currency
from utils.faction_utils import hex_to_int
from utils.fleet_utils import get_vehicle_in_fleet
from services.refit_service import get_replaced_prices, order_refit, quote_refit
from services.user_service import get_user_access_level
from services.vehicle_service import get_vehicle_definition
from services.validation_service import require_faction, require_unit, require_world

STAFF_LEVEL = 4


def _amounts(costs: dict) -> str:
    return ", ".join(f"{handle_return(amount)} {name}" for name, amount in costs.items()) or "None"


def _typed_costs(old_cost: str, new_costs: dict) -> dict:
    canonical = {name.lower(): name for name in new_costs}
    costs: dict = {}
    for entry in parse_currency(old_cost):
        name = canonical.get(entry['resource'].lower(), entry['resource'])
        costs[name] = costs.get(name, 0) + entry['amount']
    return costs


@app_commands.command(name="refit", description="Refit vehicles in a unit to the current version of their design")
@app_commands.describe(
    faction="Faction that owns the unit",
    unit_id="Unit ID or name holding the vehicles",
    vehicle_id="Vehicle display ID or name",
    amount="Number of vehicles to refit (all outdated ones if left out)",
    world="World that pays, or gets back what is saved (the unit's world if left out)",
    vehicle_faction_origin="Faction that owns the vehicle design (if not the source faction)",
    old_cost="Staff only: price per vehicle for those without one on record, e.g. '1000 CM, 500 EL'"
)
@require_access_level(0)
async def refit_cmd(
    interaction: discord.Interaction,
    faction: str,
    unit_id: str,
    vehicle_id: str,
    amount: int = None,
    world: str = None,
    vehicle_faction_origin: str = None,
    old_cost: str = None
):
    await interaction.response.defer()

    is_staff = await get_user_access_level(interaction.user.id) >= STAFF_LEVEL
    if old_cost and not is_staff:
        await interaction.followup.send(embed=error_embed("Error", "Only staff can enter an old price."))
        return

    r_user_faction = await require_faction(faction)
    if not r_user_faction.ok: return await interaction.followup.send(embed=error_embed("Error", r_user_faction.error))
    user_faction = r_user_faction.data

    r_unit = await require_unit(unit_id, user_faction.id)
    if not r_unit.ok: return await interaction.followup.send(embed=error_embed("Error", r_unit.error))
    unit_data = r_unit.data

    world_id = None
    if world:
        r_world = await require_world(world)
        if not r_world.ok: return await interaction.followup.send(embed=error_embed("Error", r_world.error))
        world_id = r_world.data['id']

    origin_faction_id = None
    if vehicle_faction_origin:
        r_origin = await require_faction(vehicle_faction_origin)
        if not r_origin.ok: return await interaction.followup.send(embed=error_embed("Error", r_origin.error))
        origin_faction_id = r_origin.data.id

    target_vehicle = await get_vehicle_in_fleet(vehicle_id, unit_data['id'], origin_faction_id)
    if not target_vehicle:
        await interaction.followup.send(embed=error_embed("Error", f"Vehicle '{vehicle_id}' not found in unit."))
        return

    typed_costs = None
    if old_cost:
        definition = await get_vehicle_definition(target_vehicle['id'])
        try:
            typed_costs = _typed_costs(old_cost, definition['costs'])
        except Exception as e:
            await interaction.followup.send(embed=error_embed("Error", f"Invalid old cost format: {e}"))
            return

    try:
        order = await order_refit(
            user_faction.id, unit_data['id'], target_vehicle['id'], amount, world_id, typed_costs
        )
    except (ValueError, LookupError) as e:
        message = str(e)
        if is_staff and typed_costs is None:
            message += await _staff_hint(user_faction.id, unit_data['id'], target_vehicle['id'])
        await interaction.followup.send(embed=error_embed("Error", message))
        return

    plan = order['plan']
    unit_name = unit_data['name'] or f"Unit #{unit_data['faction_fleet_number']}"
    embed = success_embed(
        "Vehicles Refit Ordered",
        f"**{plan.amount:,}x {target_vehicle['name']}** in **{unit_name}** are being refit."
    )
    embed.color = hex_to_int(user_faction.color)
    embed.add_field(name="Order ID", value=", ".join(str(order_id) for order_id in order['order_ids']), inline=True)
    embed.add_field(name="Charged", value=_amounts(plan.charged), inline=False)
    embed.add_field(name="Credited", value=_amounts(plan.credited), inline=False)
    embed.add_field(name="Completion", value=f"<t:{int(order['completion'].timestamp())}:R>", inline=True)
    await interaction.followup.send(embed=embed)


async def _staff_hint(faction_id: int, fleet_id: int, vehicle_id: int) -> str:
    """What staff need to enter an old price themselves."""
    try:
        plan = await quote_refit(faction_id, fleet_id, vehicle_id)
        prices = await get_replaced_prices(vehicle_id)
    except (ValueError, LookupError):
        return ""
    if not plan.unpriced:
        return ""
    hint = f"\n\n{plan.unpriced:,} vehicles have no price on record. Give old_cost to refit them."
    if prices:
        hint += "\nEarlier prices of this design:\n" + "\n".join(_amounts(costs) for costs in prices)
    return hint


async def setup(bot):
    pass
