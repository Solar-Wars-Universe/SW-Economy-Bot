import asyncio
import io
import json
import logging
from itertools import groupby

import asyncpg
import discord

from database.db_manager import db
from services import land_claim_service, notification_service
from utils.embeds import success_embed
from utils.faction_utils import hex_to_int

logger = logging.getLogger(__name__)

LAND_CLAIMS_CHANNEL_NAME = "land-trade-channel"
POLL_SECONDS = 15
RETRY_SECONDS = 600
BATCH = 10
IMAGE_NAME = "land.png"
NOTIFICATION_BATCH = 20
MAX_FIELD = 1000
HAND_PAINTED = {'annexation'}

TITLES = {
    'claim': "Hexes Claimed", 'unclaim': "Hexes Given Up", 'conquest': "Conquest",
    'front': "New Front", 'annexation': "Land Handed Over", 'claim_cancelled': "Claim Cancelled",
    'conquest_cancelled': "Conquest Cancelled",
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


def build_embed(kind: str, data: dict, has_image: bool = False) -> discord.Embed:
    nation, world, hexes = data['faction'], data['world'], data.get('hexes', 0)
    sentence = {
        'claim': f"**{nation}** claimed **{hexes:,}** hex(es) on **{world}**.",
        'unclaim': f"**{nation}** gave up **{hexes:,}** hex(es) on **{world}**.",
        'conquest': f"**{nation}** conquered **{hexes:,}** hex(es) from **{data.get('from')}** on **{world}**.",
        'front': f"**{nation}** crossed into the land of **{data.get('from')}** on **{world}**.",
        'annexation': f"The war is over. **{nation}** keeps **{hexes:,}** hex(es) of **{data.get('from')}** on **{world}**.",
        'claim_cancelled': f"The claim of **{nation}** to **{hexes:,}** hex(es) on **{world}** was cancelled.",
        'conquest_cancelled': f"The conquest of **{hexes:,}** hex(es) of **{data.get('from')}** on **{world}** by **{nation}** was cancelled.",
    }.get(kind, f"**{nation}** gave an order on **{world}**.")
    if kind == 'conquest' and data.get('due') is not None:
        sentence = f"**{nation}** is conquering **{hexes:,}** hex(es) from **{data['from']}** on **{world}**."
    if data.get('reason'):
        sentence += f" {data['reason']}"
    embed = success_embed(title=TITLES.get(kind, "News"), description=sentence)
    if data.get('color'):
        embed.color = hex_to_int(data['color'])
    if data.get('influence') is not None:
        embed.add_field(name="Cost", value=f"{data['influence']:,} Influence", inline=True)
    if data.get('total') is not None:
        embed.add_field(name="Total Hexes", value=f"{data['total']:,}", inline=True)
    if data.get('refund') is not None:
        embed.add_field(name="Refund", value=f"{data['refund']:,} Influence", inline=True)
    if data.get('claim') is not None:
        embed.add_field(name="Claim", value=str(data['claim']), inline=True)
    if data.get('due') is not None:
        embed.add_field(name="Joins the Map", value=f"<t:{data['due']}:R>", inline=True)
        embed.add_field(name="Cancel", value=f"Use `/map cancel-claim` with claim {data['claim']} before then.", inline=False)
    if has_image:
        embed.set_image(url=f"attachment://{IMAGE_NAME}")
    if data.get('cells') and (not has_image or kind in HAND_PAINTED):
        embed.add_field(name="Hexes (column: rows)", value=describe_cells(data['cells']), inline=False)
    embed.set_footer(text="Ordered on the website")
    return embed


async def render_land(data: dict) -> bytes | None:
    if not data.get('cells'):
        return None
    from services.map_overlay_service import fetch_world_map_config, render_world_overlay_image
    try:
        config = await fetch_world_map_config(data['world'])
        if not config or not config.get('background') or config.get('overlay') is None:
            return None
        return await render_world_overlay_image(
            config['background'], config['overlay'], defaults=config.get('_hmg_defaults'), world_name=data['world'],
            highlight={'cells': data['cells'], 'color': data.get('color')},
        )
    except Exception as e:
        logger.warning(f"Land image of {data['world']} failed, posting the hexes as text: {e}")
        return None


async def send_land(channel: discord.TextChannel, kind: str, data: dict) -> None:
    can_attach = channel.permissions_for(channel.guild.me).attach_files
    image = await render_land(data) if can_attach else None
    options = {'file': discord.File(io.BytesIO(image), filename=IMAGE_NAME)} if image else {}
    await channel.send(
        embed=build_embed(kind, data, has_image=image is not None),
        allowed_mentions=discord.AllowedMentions.none(), **options,
    )


async def post_claims(channel: discord.TextChannel) -> None:
    for claim in await land_claim_service.get_unposted_claims(BATCH):
        due_at = land_claim_service.next_deadline()
        await send_land(channel, 'conquest' if claim.from_name else 'claim', {
            'faction': claim.faction_name, 'from': claim.from_name, 'color': claim.color, 'world': claim.world_name, 'hexes': claim.hexes,
            'cells': claim.cells, 'influence': claim.influence_cost, 'claim': claim.id, 'due': int(due_at.timestamp()),
        })
        await land_claim_service.mark_claim_posted(claim.id, due_at)


async def post_pending(channel: discord.TextChannel) -> None:
    rows = await db.fetch(
        "SELECT id, kind, payload FROM web_announcements WHERE posted_at IS NULL ORDER BY id LIMIT $1", BATCH
    )
    for row in rows:
        payload = row['payload']
        data = json.loads(payload) if isinstance(payload, str) else payload
        await send_land(channel, row['kind'], data)
        await db.execute("DELETE FROM web_announcements WHERE id = $1", row['id'])


async def run(find_channel) -> None:
    """Posts what players did on the website where everybody else posts their land claims."""
    while True:
        delay = POLL_SECONDS
        try:
            channel = await find_channel(LAND_CLAIMS_CHANNEL_NAME)
            if channel:
                await post_pending(channel)
                await post_claims(channel)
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
