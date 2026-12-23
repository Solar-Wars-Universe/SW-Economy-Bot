# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands
from typing import Optional
from utils.checks import require_access_level
from utils.embeds import success_embed, error_embed
from utils.faction_utils import hex_to_int
from utils.currency import handle_return
from utils.views import RegisterVehicleView
from services.ratings.air_rating_service import rate_aircraft
from services.validation_service import require_faction


@app_commands.command(name="air", description="Calculate aircraft costs")
@app_commands.describe(
    length="Length of aircraft in meters",
    wingspan="Wingspan of aircraft in meters",
    name="Name of the aircraft",
    faction="The faction designing this aircraft (required to register)",
    speed_mach="Top speed in Mach, leave empty if it cannot fly in atmosphere",
    vacuum_acceleration="Acceleration in vacuum in m/s2, leave empty if it cannot fly in space",
    vtol="Can take off vertically?",
    helicopter="Is this a helicopter?",
    stealth="Is it stealthy?",
    drone="Is it uncrewed?",
    guns="Number of guns/cannons",
    ordnance_kg="Hardpoint capacity in kg",
    shield="Has shields?",
    cargo="Cargo capacity",
    systems="Number of additional systems",
    other="Additional cost modifier, 1 equals 1 million ER",
    designation="Short designation code (max 25 chars)"
)
@require_access_level(0)
async def air_rate(
    interaction: discord.Interaction,
    length: app_commands.Range[float, 0.1, 100000.0],
    wingspan: app_commands.Range[float, 0.0, 100000.0] = 0.0,
    name: Optional[str] = None,
    faction: Optional[str] = None,
    speed_mach: app_commands.Range[float, 0.0, 100.0] = 0.0,
    vacuum_acceleration: app_commands.Range[float, 0.0, 10000.0] = 0.0,
    vtol: bool = False,
    helicopter: bool = False,
    stealth: bool = False,
    drone: bool = False,
    guns: app_commands.Range[int, 0] = 0,
    ordnance_kg: app_commands.Range[float, 0.0, 10000000.0] = 0.0,
    shield: bool = False,
    cargo: app_commands.Range[float, 0.0] = 0.0,
    systems: app_commands.Range[int, 0] = 0,
    other: float = 0.0,
    designation: Optional[str] = None
):
    await interaction.response.defer()

    faction_data = None
    if faction:
        r_faction_data = await require_faction(faction)
        if not r_faction_data.ok: return await interaction.followup.send(embed=error_embed("Error", r_faction_data.error))
        faction_data = r_faction_data.data

    if designation and len(designation) > 25:
        await interaction.followup.send(embed=error_embed("Error", "Designation must be 25 characters or less."))
        return

    data = {
        'length': length, 'wingspan': wingspan, 'speed_mach': speed_mach,
        'vacuum_acceleration': vacuum_acceleration, 'vtol': vtol, 'helicopter': helicopter,
        'stealth': stealth, 'drone': drone, 'guns': guns, 'ordnance_kg': ordnance_kg,
        'shield': shield, 'cargo': cargo, 'systems': systems, 'other': other
    }

    costs = rate_aircraft(data)
    upkeep = costs['CS'] // 6

    vehicle_type = "Space" if vacuum_acceleration > 0 else "Air"
    embed = success_embed(title=f"Aircraft: {name}" if name else "Aircraft", description=f"**{vehicle_type}**")
    if faction_data:
        embed.color = hex_to_int(faction_data.color)

    embed.add_field(name="ER Cost", value=handle_return(costs['ER']), inline=True)
    embed.add_field(name="CM Cost", value=handle_return(costs['CM']), inline=True)
    embed.add_field(name="EL Cost", value=handle_return(costs['EL']), inline=True)
    embed.add_field(name="CS Cost", value=handle_return(costs['CS']), inline=True)
    embed.add_field(name="Upkeep", value=f"{handle_return(upkeep)} CS", inline=True)
    if designation:
        embed.add_field(name="Designation", value=designation, inline=True)

    specs = [f"Length: {length:g}m"]
    if wingspan: specs.append(f"Wingspan: {wingspan:g}m")
    if speed_mach: specs.append(f"Speed: Mach {speed_mach:g}")
    if vacuum_acceleration: specs.append(f"Vacuum Acceleration: {vacuum_acceleration:g} m/s2")
    if vtol: specs.append("VTOL")
    if helicopter: specs.append("Helicopter")
    if stealth: specs.append("Stealth")
    if drone: specs.append("Drone")
    if guns: specs.append(f"Guns: {guns}")
    if ordnance_kg: specs.append(f"Ordnance: {ordnance_kg:g}kg")
    if shield: specs.append("Shielded")
    if cargo: specs.append(f"Cargo: {cargo:g}")
    if systems: specs.append(f"Systems: {systems}")
    embed.add_field(name="Specifications", value=" | ".join(specs), inline=False)

    if faction_data and name:
        view = RegisterVehicleView(interaction.user.id, faction_data.id, faction_data.display_name, name, designation, vehicle_type, costs, data)
        await interaction.followup.send(embed=embed, view=view)
    else:
        await interaction.followup.send(embed=embed)


async def setup(bot):
    bot.tree.add_command(air_rate)
