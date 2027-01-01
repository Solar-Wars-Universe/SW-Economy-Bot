# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import asyncio
import logging

import asyncpg

from services import land_claim_service, map_painter

logger = logging.getLogger(__name__)

CHECK_SECONDS = 60
RETRY_SECONDS = 600
PAINT_BATCH = 20


async def paint_finished_claims() -> bool:
    paints = await land_claim_service.get_paints(PAINT_BATCH)
    if not paints:
        return True
    if not map_painter.is_ready():
        logger.warning(f"{len(paints)} land change(s) wait for the map, no map service account is set")
        return False
    failed_worlds = set()
    for paint in paints:
        if paint.world_name in failed_worlds:
            continue
        nation = (paint.names or paint.from_names)[0]
        try:
            painted = await map_painter.paint(paint.world_name, paint.cells, paint.names, paint.color, paint.from_names)
            if painted < len(paint.cells):
                logger.warning(f"{nation}: {len(paint.cells) - painted} hex(es) on {paint.world_name} had another holder on the map and were left alone")
        except map_painter.MapMissing as e:
            logger.warning(f"{nation}: land not painted, {e}")
        except Exception:
            logger.exception(f"Painting the land of {nation} on {paint.world_name} failed")
            failed_worlds.add(paint.world_name)
            continue
        await land_claim_service.finish_paint(paint.id)
    return not failed_worlds


async def run() -> None:
    next_paint = 0.0
    loop = asyncio.get_running_loop()
    while True:
        delay = CHECK_SECONDS
        try:
            await land_claim_service.complete_due_claims()
            if loop.time() >= next_paint and not await paint_finished_claims():
                next_paint = loop.time() + RETRY_SECONDS
        except (asyncpg.exceptions.UndefinedTableError, asyncpg.exceptions.UndefinedFunctionError):
            logger.warning("The land claim tables are missing, website claims are not completed")
            delay = RETRY_SECONDS
        except Exception:
            logger.exception("Completing land claims failed")
        await asyncio.sleep(delay)
