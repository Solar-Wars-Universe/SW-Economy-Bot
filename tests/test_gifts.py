# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import json

import asyncpg
import pytest
from services import gift_service, income_executor, megaproject_service


@pytest.fixture
def gift(monkeypatch):
    state = {
        'row': {'title': "T", 'season_start': "12-24", 'season_end': "01-06", 'is_open': True, 'is_claimed': False},
        'applied': [], 'damaged': [], 'maintenance': [], 'treasury_trades': [],
    }
    preview = {
        'worlds': {1: {'final': {'CM': 500, 'CS': -30}, 'population_growth': 40},
                   2: {'final': {}, 'population_growth': -5}},
        'global': {'er': 1000, 'influence': -20},
        'transfers': [], 'treasury_trades': [{'id': 1}],
        '_storage_capacity_map': {1: {'CM': 600, 'CS': 100}},
        '_stock_map': {1: {'CM': 400, 'CS': 50}},
        '_world_cs_info': {1: {'pop_cap': 900}, 2: {'pop_cap': 900}},
        '_cs_deficit_by_system': {1: 999},
    }

    def record(name, result=None):
        async def run(*args, **kwargs):
            state[name].append((args, kwargs))
            return result
        return run

    async def value(result):
        return result

    monkeypatch.setattr(gift_service.gift_repo, "get_gift", lambda *a: value(state['row']))
    monkeypatch.setattr(gift_service.gift_repo, "claim_gift", record('applied'))
    monkeypatch.setattr(income_executor, "apply_income_cycle", record('applied'))
    monkeypatch.setattr(income_executor, "preview_income", lambda *a: value(preview))
    monkeypatch.setattr(income_executor, "fetch_resource_map", lambda: value({'CM': 1, 'CS': 2}))
    monkeypatch.setattr(income_executor, "process_fleet_cs_damage_by_system", record('damaged'))
    monkeypatch.setattr(income_executor, "_apply_treasury_trades", record('treasury_trades'))
    monkeypatch.setattr(megaproject_service, "has_active_recycling_center", lambda *a: value(False))
    monkeypatch.setattr(megaproject_service, "charge_megaproject_maintenance", record('maintenance'))
    return state


async def test_gift_applies_upkeep_and_trades_without_penalties(gift):
    result = await gift_service.claim_income_gift("any", 7, 99)
    (args, _), = gift['applied']
    assert args[:5] == ("any", 99, 7, 1000, -20)
    assert {d['resource_id']: d['amount'] for d in json.loads(args[5])} == {1: 500, 2: -30}
    assert [(d['world_id'], d['amount']) for d in json.loads(args[6])] == [(1, 40)]
    assert gift['damaged'] == []
    assert len(gift['treasury_trades']) == 1
    assert gift['maintenance'] == [((7,), {'disable_unpaid': False})]
    assert result['totals'] == {'CM': 200, 'CS': -30, 'ER': 1000, 'Influence': -20, 'Population': 40}


async def test_normal_income_keeps_penalties(gift):
    await income_executor.execute_income(7)
    (args, _), = gift['applied']
    assert args[0] == 7
    assert [(d['world_id'], d['amount']) for d in json.loads(args[4])] == [(1, 40), (2, -5)]
    assert len(gift['damaged']) == 1
    assert gift['maintenance'] == [((7,), {'disable_unpaid': True})]


async def test_unpaid_maintenance_only_disables_when_asked(monkeypatch):
    disabled = []

    async def broke(*args):
        raise ValueError("RESOURCE_INSUFFICIENT")

    async def set_active(project_id, active):
        disabled.append(project_id)
        return "UPDATE 1"

    monkeypatch.setattr(megaproject_service, "deduct_resources", broke)
    monkeypatch.setattr(megaproject_service.megaproject_repo, "set_active", set_active)
    await megaproject_service._charge_or_disable(1, None, 5, {}, 1, False)
    assert disabled == []
    await megaproject_service._charge_or_disable(1, None, 5, {}, 1)
    assert disabled == [5]


@pytest.mark.parametrize("change,message", [
    ({'is_open': False}, "from December 24 to January 6"),
    ({'is_claimed': True}, "already received"),
])
async def test_closed_or_claimed_gift_applies_nothing(gift, change, message):
    gift['row'].update(change)
    with pytest.raises(ValueError, match=message):
        await gift_service.claim_income_gift("any", 7, 1)
    assert gift['applied'] == []


async def test_refused_claim_stops_before_trades(gift, monkeypatch):
    async def refuse(*args):
        raise asyncpg.exceptions.RaiseError("GIFT_ALREADY_CLAIMED: taken")

    monkeypatch.setattr(gift_service.gift_repo, "claim_gift", refuse)
    with pytest.raises(ValueError, match="taken"):
        await gift_service.claim_income_gift("any", 7, 1)
    assert gift['treasury_trades'] == [] and gift['maintenance'] == []
