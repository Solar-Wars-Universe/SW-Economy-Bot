# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import re
from typing import Optional

import discord
from discord import app_commands
from utils.checks import require_access_level
from utils.embeds import success_embed, error_embed
from utils.faction_utils import is_faction_leader
from services.engagement_service import answer_result, enter_result, get_result, list_units, withdraw_result
from services.validation_service import require_faction

ENTRY = re.compile(r"#?(\d+)\s*[:=]\s*(\d{1,3})%?")


async def _require_led_faction(interaction: discord.Interaction, faction: str):
    result = await require_faction(faction)
    if not result.ok:
        await interaction.followup.send(embed=error_embed("Error", result.error))
        return None
    if not await is_faction_leader(interaction.user.id, result.data):
        await interaction.followup.send(embed=error_embed("Access Denied", "You must be the faction leader or have admin privileges for this faction's battles."))
        return None
    return result.data


def _read_damage(text: str) -> dict:
    damage = {}
    for part in filter(None, (piece.strip() for piece in re.split(r"[,;\n]", text))):
        match = ENTRY.fullmatch(part)
        if not match:
            raise ValueError(f"Cannot read '{part}'. Write the unit ID and the health it loses, like `12:30, 15:100`.")
        damage[int(match[1])] = int(match[2])
    return damage


def _unit_lines(units: list, damage: dict) -> str:
    lines = []
    for unit in units:
        name = unit['name'] or f"Unit #{unit['faction_fleet_number']}"
        lost = damage.get(unit['fleet_id'], 0)
        health = f"{unit['health']}% to {max(0, unit['health'] - lost)}%" if lost else f"{unit['health']}%"
        lines.append(f"`{unit['fleet_id']}` Side {unit['side']}, **{name}** ({unit['faction_name']}): {health}")
    return "\n".join(lines)[:3500]


@app_commands.command(name="result", description="Enter how a battle ended, or view its units and the result entered")
@app_commands.describe(
    battle_id="ID of the battle",
    faction="Your faction name",
    damage="Health lost by unit ID, like 12:30, 15:100. Leave empty to view the battle",
    holder="Side that holds the ground",
)
@require_access_level(0)
async def battle_result_cmd(interaction: discord.Interaction, battle_id: int, faction: str, damage: Optional[str] = None, holder: Optional[str] = None):
    await interaction.response.defer()
    faction_data = await _require_led_faction(interaction, faction)
    if faction_data is None:
        return

    units = await list_units(battle_id)
    if not any(unit['faction_id'] == faction_data.id for unit in units):
        await interaction.followup.send(embed=error_embed("Error", "Your faction has no unit in this battle."))
        return

    if damage is None and holder is None:
        result = await get_result(battle_id)
        text = _unit_lines(units, result.damage if result else {})
        if result:
            ground = f"Side {result.holder_side} holds the ground." if result.holder_side else "Nobody gains ground."
            state = "Waiting for an answer"
            text += f"\n\n**{state}**, entered by {result.proposer_name}. {ground}"
        await interaction.followup.send(embed=success_embed(title=f"Battle #{battle_id}", description=text))
        return

    try:
        losses = _read_damage(damage or "")
        await enter_result(battle_id, faction_data.id, holder.strip().upper() if holder else None, losses)
    except (ValueError, LookupError, PermissionError) as e:
        await interaction.followup.send(embed=error_embed("Error", str(e)))
        return
    await interaction.followup.send(embed=success_embed(
        title="Result Entered",
        description=f"{_unit_lines(units, losses)}\n\nThe other side can accept or dispute it with `/battle answer`."
    ))


@app_commands.command(name="answer", description="Accept or dispute the result entered for a battle")
@app_commands.describe(battle_id="ID of the battle", faction="Your faction name", accept="Accept the result, or dispute it. False withdraws your own")
@require_access_level(0)
async def battle_answer_cmd(interaction: discord.Interaction, battle_id: int, faction: str, accept: bool):
    await interaction.response.defer()
    faction_data = await _require_led_faction(interaction, faction)
    if faction_data is None:
        return

    try:
        result = await get_result(battle_id)
        if result and result.proposer_id == faction_data.id and not accept:
            await withdraw_result(battle_id, faction_data.id)
            embed = success_embed(title="Result Withdrawn", description=f"Battle #{battle_id} goes on.")
        else:
            await answer_result(battle_id, faction_data.id, accept)
            embed = success_embed(title="Result Accepted", description=f"Battle #{battle_id} is over.") if accept else \
                success_embed(title="Result Disputed", description=f"Battle #{battle_id} goes on.")
    except (ValueError, LookupError, PermissionError) as e:
        embed = error_embed("Error", str(e))
    await interaction.followup.send(embed=embed)


async def setup(bot):
    pass
