# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from discord import app_commands
from dtos.user import User
from repositories import fleet_repo, pact_repo
from services import faction_service, pact_service, refit_service, user_service
from services.building_efficiency_service import calculate_effective_efficiency
from services.income_calculator import apply_world_population_limits
from utils import checks, hibernation
from utils.economy_errors import InsufficientResources


def faction(faction_id=1, hibernated=True):
    return SimpleNamespace(id=faction_id, display_name='Corelli', hibernated=hibernated)


@pytest.fixture
def lookup(monkeypatch):
    state = {'faction': faction()}

    async def get(identifier):
        return state['faction']

    monkeypatch.setattr(hibernation, 'get_faction', get)
    return state


async def test_actions_blocked_and_views_allowed(lookup):
    acting = SimpleNamespace(faction='Corelli')
    assert await hibernation.hibernating_actor('unit move', acting) is not None
    assert await hibernation.hibernating_actor('unit list', acting) is None
    assert await hibernation.hibernating_actor('transfer', SimpleNamespace(from_faction='Corelli')) is not None
    lookup['faction'] = faction(hibernated=False)
    assert await hibernation.hibernating_actor('unit move', acting) is None


async def test_gate_raises_hibernating(lookup, monkeypatch):
    async def level(user_id):
        return 5

    monkeypatch.setattr(checks, 'get_user_access_level', level)

    @app_commands.command(name='buy')
    @checks.require_access_level(0)
    async def buy(interaction, faction: str):
        pass

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=1), command=buy, namespace=SimpleNamespace(faction='Corelli')
    )
    with pytest.raises(checks.FactionHibernating):
        await buy.checks[0](interaction)


async def test_owner_still_sees_hibernated_rows(monkeypatch):
    async def hibernated():
        return [faction(1), faction(2)]

    monkeypatch.setattr(faction_service.faction_repo, 'list_hibernated_factions', hibernated)
    rows = [{'f': 1}, {'f': 2}, {'f': 3}]
    assert await faction_service.hide_hibernated(rows, lambda r: r['f'], 1) == [{'f': 1}, {'f': 3}]
    assert await faction_service.hide_hibernated(rows, lambda r: r['f'], None) == [{'f': 3}]


def test_world_limit_caps_growth_only():
    worlds = {1: {'population_growth': 50}, 2: {'population_growth': 50}, 3: {'population_growth': -5}, 4: {'population_growth': 9}}
    info = {i: {'population': 100} for i in worlds}
    apply_world_population_limits(worlds, info, {1: 120, 2: 80, 3: 10, 99: 5})
    assert [worlds[i]['population_growth'] for i in (1, 2, 3, 4)] == [20, 0, -5, 9]


async def test_settings_default_to_off_before_migration():
    row = {'id': 1, 'access_level': 0, 'ephemeral_commands': False, 'allegiance': None, 'treatment': None}
    user = User.from_row(row)
    assert user.auto_transfer is False and user.auto_convoy is False


async def test_setting_requires_registered_user(fake_db):
    with pytest.raises(ValueError):
        await user_service.set_user_auto_transfer(1, True)


async def test_empty_unit_move_reports_result(fake_db):
    fake_db.fetchrow_queue = [{'id': 4}]
    assert await fleet_repo.relocate_empty_fleet(4, 9) is True
    assert await fleet_repo.relocate_empty_fleet(4, 9) is False


async def test_leadership_only_moves_to_members(monkeypatch):
    async def update(pact_id, leader_id, new_leader_id):
        return new_leader_id == 2

    monkeypatch.setattr(pact_repo, 'update_pact_leader', update)
    await pact_service.transfer_pact_leadership(1, 1, 2)
    with pytest.raises(ValueError):
        await pact_service.transfer_pact_leadership(1, 1, 3)
    with pytest.raises(ValueError):
        await pact_service.transfer_pact_leadership(1, 1, 1)


async def test_general_spirit_reaches_other_buildings(monkeypatch):
    module = 'services.building_efficiency_service.'

    async def base(faction_id):
        return 0.8

    async def spirit(faction_id):
        return 0.1

    async def none(*args, **kwargs):
        return False, '', 0.0

    monkeypatch.setattr(module + 'calculate_efficiency', base)
    monkeypatch.setattr(module + 'get_active_efficiency_bonus', spirit)
    monkeypatch.setattr(module + 'detect_specialization', none)
    assert await calculate_effective_efficiency(1, 'storage') == pytest.approx(0.9)


async def test_refit_all_skips_busy_and_unpaid(monkeypatch):
    async def refit(faction_id, fleet_id, *rest):
        if fleet_id == 2:
            raise InsufficientResources('RESOURCE_INSUFFICIENT: Insufficient CM', {'CM': 1})
        return {'completion': datetime.now(timezone.utc)}

    monkeypatch.setattr(refit_service, 'order_refit', refit)

    def entry(i):
        return {'id': i, 'name': f"U{i}", 'world_name': 'W', 'status': 'Travelling', 'amount': 2}

    plan = {
        'faction_id': 1, 'vehicle_id': 5, 'ready': [entry(1), entry(2)], 'busy': [entry(3)],
    }
    result = await refit_service.execute_refit_all(plan)
    assert [u['id'] for u in result['ordered']] == [1]
    assert [s['unit']['id'] for s in result['skipped']] == [3, 2]
