# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import discord
from discord import app_commands
from typing import Optional
from utils.autocomplete import faction_autocomplete
from utils.checks import require_access_level
from utils.embeds import success_embed, error_embed
from utils.faction_utils import get_faction_by_id, hex_to_int, is_faction_leader
from utils.views import OwnerOnlyView
from services.intelligence_service import get_user_faction_id
from services.pact_service import (
    get_all_pacts, get_faction_pacts, get_pact_member_faction_ids, transfer_pact_leadership,
)
from services.validation_service import require_faction

PACTS_PER_PAGE = 10
SELECT_LIMIT = 25


class NewLeaderView(OwnerOnlyView):
    def __init__(self, owner_id: int, pact, leader, members: list):
        super().__init__(owner_id)
        self.pact = pact
        self.leader = leader
        self.names = {str(m.id): m.display_name for m in members}
        self.select = discord.ui.Select(
            placeholder="Select the new leader...",
            options=[
                discord.SelectOption(label=name[:100], value=member_id)
                for member_id, name in list(self.names.items())[:SELECT_LIMIT]
            ],
        )
        self.select.callback = self.choose
        self.add_item(self.select)

    async def choose(self, interaction: discord.Interaction):
        new_leader_id = self.select.values[0]
        await interaction.response.defer()
        leader = await get_faction_by_id(self.leader.id)
        if not await is_faction_leader(interaction.user.id, leader):
            embed = error_embed("Access Denied", "You no longer lead this faction.")
        elif leader.hibernated:
            embed = error_embed("Faction Hibernating", f"This faction is under hibernation: **{leader.display_name}**.")
        else:
            try:
                await transfer_pact_leadership(self.pact.id, leader.id, int(new_leader_id))
                embed = success_embed(
                    "Leadership Transferred", f"**{self.names[new_leader_id]}** now leads **{self.pact.name}**."
                )
            except ValueError as e:
                embed = error_embed("Error", str(e))
        self.stop()
        await interaction.edit_original_response(embed=embed, view=None)


class PactListView(OwnerOnlyView):
    def __init__(self, owner_id: int, title: str, color: int, entries: list, leader=None, led_pacts: list = None):
        super().__init__(owner_id)
        self.title = title
        self.color = color
        self.entries = entries
        self.leader = leader
        self.led_pacts = {str(p.id): p for p in (led_pacts or [])[:SELECT_LIMIT]}
        self.page = 0
        self.total_pages = max(1, (len(entries) - 1) // PACTS_PER_PAGE + 1)
        if self.total_pages == 1:
            self.remove_item(self.previous_button)
            self.remove_item(self.next_button)
        if self.led_pacts:
            self.pact_select = discord.ui.Select(
                placeholder="Transfer leadership of a pact...",
                options=[
                    discord.SelectOption(label=p.name[:100], description=p.pact_type[:100], value=pact_id)
                    for pact_id, p in self.led_pacts.items()
                ],
            )
            self.pact_select.callback = self.choose_pact
            self.add_item(self.pact_select)

    def get_embed(self) -> discord.Embed:
        start = self.page * PACTS_PER_PAGE
        embed = discord.Embed(
            title=self.title,
            description=f"Page {self.page + 1}/{self.total_pages}, {len(self.entries)} total",
            color=self.color,
        )
        for pact, role in self.entries[start:start + PACTS_PER_PAGE]:
            embed.add_field(name=f"{pact.name} (ID: {pact.id})", value=f"Type: {pact.pact_type}\n{role}", inline=False)
        return embed

    async def choose_pact(self, interaction: discord.Interaction):
        pact = self.led_pacts[self.pact_select.values[0]]
        await interaction.response.defer()
        members = [
            await get_faction_by_id(faction_id)
            for faction_id in await get_pact_member_faction_ids(pact.id) if faction_id != self.leader.id
        ]
        members = [m for m in members if m]
        if not members:
            await interaction.followup.send(embed=error_embed("Error", "This pact has no other members."))
            return
        embed = discord.Embed(
            title="Transfer Leadership",
            description=f"**{self.leader.display_name}** will stay in **{pact.name}** as a member.",
            color=self.color,
        )
        await interaction.followup.send(embed=embed, view=NewLeaderView(self.owner_id, pact, self.leader, members))

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary, row=1)
    async def previous_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        self.page = (self.page - 1) % self.total_pages
        await interaction.response.edit_message(embed=self.get_embed(), view=self)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary, row=1)
    async def next_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        self.page = (self.page + 1) % self.total_pages
        await interaction.response.edit_message(embed=self.get_embed(), view=self)


@app_commands.command(name="list", description="View all pacts or those of one faction")
@app_commands.describe(faction="Faction name (default: every pact)")
@require_access_level(0)
async def pacts(interaction: discord.Interaction, faction: Optional[str] = None):
    await interaction.response.defer()

    if faction:
        r_faction_data = await require_faction(faction)
        if not r_faction_data.ok: return await interaction.followup.send(embed=error_embed("Error", r_faction_data.error))
        subject = r_faction_data.data
    else:
        own_id = await get_user_faction_id(interaction.user.id)
        subject = await get_faction_by_id(own_id) if own_id else None

    own_pacts = await get_faction_pacts(subject.id) if subject else {'led': [], 'member': []}
    can_transfer = subject is not None and await is_faction_leader(interaction.user.id, subject)

    if faction:
        entries = [(p, f"Leader, {p.member_count} members") for p in own_pacts['led']]
        entries += [(p, f"Member, led by {p.leader_name}") for p in own_pacts['member']]
        title = f"Pacts: {subject.display_name}"
        color = hex_to_int(subject.color)
        empty = f"{subject.display_name} is not part of any pacts."
    else:
        entries = [(p, f"Led by {p.leader_name}, {p.member_count} members") for p in await get_all_pacts()]
        title = "Pacts"
        color = 0x3498db
        empty = "No pacts exist yet."

    if not entries:
        await interaction.followup.send(embed=error_embed("No Pacts", empty))
        return

    view = PactListView(
        interaction.user.id, title, color, entries, subject, own_pacts['led'] if can_transfer else []
    )
    if view.children:
        await interaction.followup.send(embed=view.get_embed(), view=view)
    else:
        await interaction.followup.send(embed=view.get_embed())


async def setup(bot):
    pacts.autocomplete('faction')(faction_autocomplete)
    bot.tree.add_command(pacts)
