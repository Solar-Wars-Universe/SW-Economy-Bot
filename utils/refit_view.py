# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from services.refit_service import execute_refit_all
from utils.currency import handle_return
from utils.embeds import stamp
from utils.views import OwnerOnlyView


def _amounts(resources: dict) -> str:
    return ", ".join(f"{handle_return(amount)} {name}" for name, amount in resources.items()) or "None"


def _lines(lines: list) -> str:
    shown = []
    size = 0
    for index, line in enumerate(lines):
        if size + len(line) > 900:
            shown.append(f"and {len(lines) - index} more")
            break
        shown.append(line)
        size += len(line) + 1
    return "\n".join(shown)


def refit_offer_embed(plan: dict, vehicle_name: str) -> discord.Embed:
    embed = discord.Embed(
        title="Refit Existing Vehicles?",
        description=(
            f"**{plan['vehicle_count']:,}x {vehicle_name}** in {len(plan['ready'])} units still use the old design. "
            f"Each unit pays on its current world and its vehicles are away for {plan['days']:.1f} days."
        ),
        color=0x3498db,
    )
    embed.add_field(name="Total Cost", value=_amounts(plan['charged']), inline=False)
    embed.add_field(name="Total Credit", value=_amounts(plan['credited']), inline=False)
    if plan['unpriced']:
        embed.add_field(
            name="No Price On Record", value=f"{plan['unpriced']:,} vehicles. Ask staff to refit them.", inline=False
        )
    if plan['busy']:
        embed.add_field(name="Busy, Will Be Skipped", value=_lines([u['name'] for u in plan['busy']]), inline=False)
    return embed


class RefitAllView(OwnerOnlyView):
    def __init__(self, owner_id: int, plan: dict, vehicle_name: str):
        super().__init__(owner_id)
        self.plan = plan
        self.vehicle_name = vehicle_name
        self.used = False

    @discord.ui.button(label="Refit All", style=discord.ButtonStyle.success)
    async def refit_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        await interaction.response.defer()
        if self.used:
            return
        self.used = True
        self.stop()
        result = await execute_refit_all(self.plan)
        embed = discord.Embed(
            title="Refit Ordered" if result['ordered'] else "No Units Refit",
            description=f"**{sum(u['amount'] for u in result['ordered']):,}x {self.vehicle_name}** are being refit.",
            color=0x2ecc71 if result['ordered'] else 0xe74c3c,
        )
        if result['ordered']:
            embed.add_field(name="Completion", value=stamp(result['completion'], 'R'), inline=False)
            embed.add_field(
                name="Units",
                value=_lines([f"{u['amount']:,}x in {u['name']} at {u['world_name']}" for u in result['ordered']]),
                inline=False,
            )
        if result['skipped']:
            embed.add_field(
                name="Skipped",
                value=_lines([f"{s['unit']['name']}: {s['reason']}" for s in result['skipped']]),
                inline=False,
            )
        await interaction.edit_original_response(embed=embed, view=None)

    @discord.ui.button(label="Not Now", style=discord.ButtonStyle.secondary)
    async def skip_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        self.stop()
        embed = discord.Embed(title="Refit Skipped", description="Existing vehicles were left as they are.", color=0x95a5a6)
        await interaction.response.edit_message(embed=embed, view=None)
