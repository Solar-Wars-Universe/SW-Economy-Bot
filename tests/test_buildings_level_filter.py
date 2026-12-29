# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import pytest
from services.building_service import get_faction_building_ids_at_level, get_building_ids_supporting_level


@pytest.mark.asyncio
async def test_faction_building_ids_at_level(fake_db):
    fake_db.fetch_queue.append([{"building_id": 3}, {"building_id": 7}])
    ids = await get_faction_building_ids_at_level(faction_id=1, level=2)
    assert ids == {3, 7}


@pytest.mark.asyncio
async def test_faction_building_ids_at_level_empty(fake_db):
    fake_db.fetch_queue.append([])
    ids = await get_faction_building_ids_at_level(faction_id=1, level=9)
    assert ids == set()


@pytest.mark.asyncio
async def test_building_ids_supporting_level(fake_db):
    fake_db.fetch_queue.append([{"building_id": 1}, {"building_id": 2}])
    ids = await get_building_ids_supporting_level(level=3)
    assert ids == {1, 2}


@pytest.mark.asyncio
async def test_building_ids_supporting_level_out_of_range(fake_db):
    assert await get_building_ids_supporting_level(level=11) == set()
    assert await get_building_ids_supporting_level(level=0) == set()
    assert fake_db.executed == []


def test_price_grows_with_level_and_buildings_owned(monkeypatch):
    from services import building_service
    monkeypatch.setattr(building_service, "is_mega_factory", lambda building_id: building_id == 2)
    assert building_service.price_building({"ER": 1000}, 1) == {"ER": 1000}
    assert building_service.price_building({"ER": 1000}, 1, level=3) == {"ER": 4000}
    assert building_service.price_building({"ER": 1000}, 1, level=1, owned=10) == {"ER": 1200}
    assert building_service.price_building({"ER": 1000}, 2, level=3, owned=10, owned_mega=1) == {"ER": 1375}
