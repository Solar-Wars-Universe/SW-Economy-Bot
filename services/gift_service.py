# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timezone
from functools import partial

import asyncpg
from repositories import gift_repo
from services.income_service import execute_income
from utils.season import format_season_day


async def claim_income_gift(gift_key: str, faction_id: int, user_id: int) -> dict:
    gift = await gift_repo.get_gift(gift_key, faction_id, datetime.now(timezone.utc))
    if not gift:
        raise ValueError("This gift does not exist.")
    if not gift['is_open']:
        raise ValueError(
            f"This gift can only be claimed from {format_season_day(gift['season_start'])} "
            f"to {format_season_day(gift['season_end'])} (UTC)."
        )
    if gift['is_claimed']:
        raise ValueError("This faction has already received this gift.")

    try:
        result = await execute_income(
            faction_id, penalties=False, apply_cycle=partial(gift_repo.claim_gift, gift_key, user_id)
        )
    except asyncpg.exceptions.RaiseError as e:
        raise ValueError(str(e)) from e

    totals = dict(result['resources_earned'])
    for name, lost in result['resources_capped'].items():
        totals[name] = totals.get(name, 0) - lost
    totals['Population'] = result['population_change']
    return {'title': gift['title'], 'totals': totals}
