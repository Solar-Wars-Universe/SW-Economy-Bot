# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import pytest
from services import fleet_service
from services.remote_build_service import factory_runs


@pytest.mark.parametrize("space, capacity, used, is_large, expected", [
    (100, 200, 0, False, 1),
    (300, 200, 0, False, 0),
    (100, 200, 200, False, 0),
    (0, 0, 0, False, 0),
    (3000, 1000, 0, True, 3),
    (3000, 1000, 1000, True, 0),
    (3000, 0, 0, True, 0),
])
def test_factory_runs(space, capacity, used, is_large, expected):
    assert factory_runs(space, capacity, used, is_large) == expected


@pytest.mark.parametrize("stored, asked", [("Navy", "Naval"), ("Naval", "Naval"), ("Army", "Ground"), ("Fleet", "Space")])
async def test_unit_type_matches_the_stored_name(fake_db, monkeypatch, stored, asked):
    from database.static_cache import static_cache
    monkeypatch.setattr(static_cache, "fleet_types", {stored.lower(): 7})
    await fleet_service.set_unit_type(3, asked)
    assert fake_db.executed[-1][2] == (7, 3)


async def test_unknown_unit_type_is_refused(fake_db, monkeypatch):
    from database.static_cache import static_cache
    monkeypatch.setattr(static_cache, "fleet_types", {})
    with pytest.raises(ValueError):
        await fleet_service.set_unit_type(3, "Naval")
