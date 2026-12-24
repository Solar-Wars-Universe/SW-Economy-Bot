# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands
from utils.checks import require_access_level
from utils.embeds import error_embed
from utils.faction_utils import hex_to_int
from services.national_spirit_service import get_national_spirits
from services.building_efficiency_service import format_efficiency_pct
from services.validation_service import require_faction
from utils.season import format_season_day

EFFECT_LABELS = {
    'efficiency': "Efficiency",
    'efficiency_factory': "Factory Efficiency",
    'build_time': "Build Time",
    'recruitment_time': "Recruitment Time",
    'travel_time': "Travel Time",
    'time': "Build, Recruitment and Travel Time",
}


def _spirit_line(spirit) -> str:
    sign = "-" if spirit.modifier_value < 0 else "+"
    label = EFFECT_LABELS.get(spirit.effect_type, spirit.effect_type.title())
    until = f" until {format_season_day(spirit.season_end)}" if spirit.season_end else ""
    return f"**{spirit.display_name}:** {sign}{format_efficiency_pct(abs(spirit.modifier_value))}% {label}{until}"


@app_commands.command(name="national-spirits", description="View a faction's active national spirits")
@app_commands.describe(faction="Faction name")
@require_access_level(0)
async def national_spirits(interaction: discord.Interaction, faction: str):
    await interaction.response.defer()

    r_faction_data = await require_faction(faction)
    if not r_faction_data.ok: return await interaction.followup.send(embed=error_embed("Error", r_faction_data.error))
    faction_data = r_faction_data.data

    faction_color = hex_to_int(faction_data.color)

    spirits = await get_national_spirits(faction_data.id)

    if not spirits:
        description = "No active national spirits."
        has_persistent = False
    else:
        description = "\n".join(_spirit_line(s) for s in spirits)
        has_persistent = any(s.expires_at is None and not s.season_end for s in spirits)

    embed = discord.Embed(
        title=f"National Spirits: {faction_data.display_name}",
        description=description,
        color=faction_color,
    )
    if has_persistent:
        embed.set_footer(text="Persistent spirits remain active until their condition ends (e.g. end of war); others last until the next income cycle.")
    elif not spirits or any(s.expires_at for s in spirits):
        embed.set_footer(text="Active spirits last until and including the next income cycle.")
    await interaction.followup.send(embed=embed)


async def setup(bot):
    bot.tree.add_command(national_spirits)
