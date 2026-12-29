import asyncio
import json
import logging
from itertools import groupby

import asyncpg
import discord

from database.db_manager import db
from services import notification_service
from utils.embeds import success_embed
from utils.faction_utils import hex_to_int

logger = logging.getLogger(__name__)

LAND_CLAIMS_CHANNEL_NAME = "land-claims"
POLL_SECONDS = 15
RETRY_SECONDS = 600
BATCH = 10
NOTIFICATION_BATCH = 20
MAX_FIELD = 1000

TITLES = {
    'claim': "Hexes Claimed", 'unclaim': "Hexes Given Up", 'conquest': "Conquest",
    'front': "New Front", 'annexation': "Land Handed Over",
}


def describe_cells(cells: list) -> str:
    """Runs of rows per column, as in '12: 3-7, 9', to find them on the map."""
    lines = []
    for column, group in groupby(sorted(map(tuple, cells)), key=lambda cell: cell[0]):
        runs = []
        for _, row in group:
            if runs and row == runs[-1][1] + 1:
                runs[-1][1] = row
            else:
                runs.append([row, row])
        lines.append(f"{column}: " + ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs))
    text = "\n".join(lines)
    return text if len(text) <= MAX_FIELD else text[:MAX_FIELD].rsplit("\n", 1)[0] + "\n…"


def build_embed(kind: str, data: dict) -> discord.Embed:
    nation, world, hexes = data['faction'], data['world'], data.get('hexes', 0)
    sentence = {
        'claim': f"**{nation}** claimed **{hexes:,}** hex(es) on **{world}**.",
        'unclaim': f"**{nation}** gave up **{hexes:,}** hex(es) on **{world}**.",
        'conquest': f"**{nation}** conquered **{hexes:,}** hex(es) from **{data.get('from')}** on **{world}**.",
        'front': f"**{nation}** crossed into the land of **{data.get('from')}** on **{world}**.",
        'annexation': f"The war is over. **{nation}** keeps **{hexes:,}** hex(es) of **{data.get('from')}** on **{world}**.",
    }.get(kind, f"**{nation}** gave an order on **{world}**.")
    embed = success_embed(title=TITLES.get(kind, "News"), description=sentence)
    if data.get('color'):
        embed.color = hex_to_int(data['color'])
    if data.get('influence') is not None:
        embed.add_field(name="Cost", value=f"{data['influence']:,} Influence", inline=True)
    if data.get('total') is not None:
        embed.add_field(name="Total Hexes", value=f"{data['total']:,}", inline=True)
    if data.get('cells'):
        embed.add_field(name="Hexes (column: rows)", value=describe_cells(data['cells']), inline=False)
    embed.set_footer(text="Ordered on the website")
    return embed


async def post_pending(channel: discord.TextChannel) -> None:
    rows = await db.fetch(
        "SELECT id, kind, payload FROM web_announcements WHERE posted_at IS NULL ORDER BY id LIMIT $1", BATCH
    )
    for row in rows:
        payload = row['payload']
        data = json.loads(payload) if isinstance(payload, str) else payload
        await channel.send(embed=build_embed(row['kind'], data), allowed_mentions=discord.AllowedMentions.none())
        await db.execute("DELETE FROM web_announcements WHERE id = $1", row['id'])


async def run(find_channel) -> None:
    """Posts what players did on the website where everybody else posts their land claims."""
    while True:
        delay = POLL_SECONDS
        try:
            channel = await find_channel(LAND_CLAIMS_CHANNEL_NAME)
            if channel:
                await post_pending(channel)
            else:
                logger.warning(f"Channel '{LAND_CLAIMS_CHANNEL_NAME}' not found, website claims wait")
                delay = RETRY_SECONDS
        except asyncpg.exceptions.UndefinedTableError:
            logger.warning("Table web_announcements is missing, website claims are off")
            delay = RETRY_SECONDS
        except Exception:
            logger.exception("Posting website claims failed")
            delay = RETRY_SECONDS
        await asyncio.sleep(delay)


async def run_notifications() -> None:
    """Sends the personal notifications for what others did on the website."""
    while True:
        delay = POLL_SECONDS
        try:
            await notification_service.send_web_notifications(NOTIFICATION_BATCH)
        except asyncpg.exceptions.UndefinedTableError:
            logger.warning("Table web_notifications is missing, website notifications are off")
            delay = RETRY_SECONDS
        except Exception:
            logger.exception("Sending website notifications failed")
        await asyncio.sleep(delay)
