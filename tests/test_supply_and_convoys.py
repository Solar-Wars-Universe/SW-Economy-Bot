# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from services import fleet_service, supply_service, transfer_service
from utils.economy_errors import InsufficientResources, economy_error


def source(world_id, days, **stock):
    return {
        'world_id': world_id, 'world_name': f"W{world_id}", 'travel_time': timedelta(days=days),
        'stock': {k: v for k, v in stock.items()},
    }


def test_single_world_covering_everything_wins():
    candidates = [source(1, 1, CM=60), source(2, 2, CM=60), source(3, 5, CM=100)]
    chosen = supply_service.choose_sources(candidates, {'CM': 100})
    assert [c['world_id'] for c in chosen] == [3]


def test_fewest_worlds_and_exact_amounts():
    candidates = [source(1, 1, CM=60), source(2, 2, CM=50), source(3, 3, CM=10, EL=5)]
    chosen = supply_service.choose_sources(candidates, {'CM': 100})
    assert [c['world_id'] for c in chosen] == [1, 2]
    shipments = supply_service.allocate_shipments(chosen, {'CM': 100})
    assert [s['resources'] for s in shipments] == [{'CM': 60}, {'CM': 40}]


def test_many_small_worlds_still_cover():
    candidates = [source(i, i, CM=20) for i in range(1, 7)]
    chosen = supply_service.choose_sources(candidates, {'CM': 100})
    assert len(chosen) == 5


def test_uncoverable_shortfall():
    assert supply_service.choose_sources([source(1, 1, CM=60)], {'CM': 100}) == []
    assert supply_service.choose_sources([source(1, 1, CM=600)], {'CM': 100, 'EL': 1}) == []


@pytest.fixture
def stocks(monkeypatch):
    ids = {'CM': 1, 'ER': 2}
    state = {'er': 1000, 'rows': [
        SimpleNamespace(world_id=10, resource_id=1, amount=30), SimpleNamespace(world_id=11, resource_id=1, amount=500),
    ]}

    async def local(faction_id, resource_ids):
        return state['rows']

    async def total(faction_id, resource_id):
        return state['er']

    async def incoming(faction_id, world_id):
        return state.get('incoming', [])

    async def travel(origin, destination, now):
        return timedelta(days=2)

    monkeypatch.setattr(supply_service.static_cache, 'get_resource_id', lambda name: ids.get(name))
    monkeypatch.setattr(supply_service.static_cache, 'get_world_by_id', lambda i: {'id': i, 'name': f"W{i}"})
    monkeypatch.setattr(supply_service.treasury_repo, 'get_local_amounts_for_resources', local)
    monkeypatch.setattr('repositories.econ_repo.get_global_resource_amount', total)
    monkeypatch.setattr(supply_service.transfer_repo, 'get_incoming_rows', incoming)
    monkeypatch.setattr(supply_service, 'calculate_travel_time', travel)
    return state


async def test_plan_only_sends_what_is_missing(stocks):
    plan = await supply_service.plan_supply(1, {'id': 10, 'name': 'W10'}, {'CM': 100, 'ER': 50})
    assert plan['missing'] == {'CM': 70}
    assert [(s['world_id'], s['resources']) for s in plan['shipments']] == [(11, {'CM': 70})]


async def test_no_plan_when_er_is_short(stocks):
    stocks['er'] = 10
    assert await supply_service.plan_supply(1, {'id': 10, 'name': 'W10'}, {'CM': 100, 'ER': 50}) is None


async def test_no_plan_when_nothing_is_missing(stocks):
    assert await supply_service.plan_supply(1, {'id': 11, 'name': 'W11'}, {'CM': 100}) is None


async def test_resources_on_the_way_are_not_sent_twice(stocks):
    soon = datetime(2026, 1, 1, tzinfo=timezone.utc)
    stocks['incoming'] = [{'name': 'CM', 'amount': 50, 'arrival_time': soon}]
    plan = await supply_service.plan_supply(1, {'id': 10, 'name': 'W10'}, {'CM': 100, 'ER': 50})
    assert plan['missing'] == {'CM': 20} and plan['arrival'] == soon


async def test_survey_names_what_the_nation_lacks(stocks):
    survey = await supply_service.survey_supply(1, {'id': 10, 'name': 'W10'}, {'CM': 1000, 'ER': 1500})
    assert survey['lacking'] == {'CM': 470, 'ER': 500}


async def test_send_reports_failures_and_blockades(monkeypatch):
    async def presence(world_id, faction_id):
        return None

    async def execute(from_faction, to_faction, from_world, to_world, *rest):
        if from_world == 2:
            raise ValueError('RESOURCE_INSUFFICIENT')
        return {'transfer_id': 7, 'arrival_time': None}

    async def intercept(*args):
        return {'fleet_id': 3, 'world_id': 1}

    monkeypatch.setattr(transfer_service, 'ensure_world_presence', presence)
    monkeypatch.setattr(transfer_service, 'execute_physical_transfer', execute)
    monkeypatch.setattr(transfer_service, 'apply_blockade_interception', intercept)
    shipments = supply_service.allocate_shipments([source(1, 1, CM=5), source(2, 1, CM=5)], {'CM': 10})
    result = await supply_service.send_supply(1, {'id': 9, 'name': 'W9'}, {'shipments': shipments})
    assert [s['world_id'] for s in result['sent']] == [1]
    assert result['sent'][0]['intercepted']
    assert [s['world_id'] for s in result['failed']] == [2]


def test_only_shortfalls_carry_costs():
    error = economy_error(Exception('RESOURCE_INSUFFICIENT: Insufficient CM'), {'CM': 5})
    assert isinstance(error, InsufficientResources) and error.costs == {'CM': 5}
    assert not isinstance(economy_error(Exception('FACTORY_FULL'), {'CM': 5}), InsufficientResources)


def unit(unit_id, position, status='Idle'):
    return {
        'id': unit_id, 'faction_id': 1, 'name': f"Unit {unit_id}", 'faction_fleet_number': unit_id,
        'position': position, 'world_name': f"W{position}", 'status_name': status,
    }


@pytest.fixture
def convoy_calls(monkeypatch):
    calls = []

    def record(name, result=None):
        async def run(*args, **kwargs):
            calls.append((name, args))
            return result
        return run

    async def travel(*args):
        return timedelta(days=1)

    monkeypatch.setattr(fleet_service, 'create_fleet', record('create', {'id': 50, 'faction_fleet_number': 9}))
    monkeypatch.setattr(fleet_service, 'transfer_vehicle', record('load'))
    monkeypatch.setattr(fleet_service, 'move_fleet', record('move'))
    monkeypatch.setattr(fleet_service.fleet_repo, 'set_merge_target', record('target'))
    monkeypatch.setattr(fleet_service.fleet_repo, 'delete_fleet', record('delete'))
    monkeypatch.setattr('services.travel_time_service.calculate_travel_time', travel)
    monkeypatch.setattr('services.event_queue.event_queue.push', record('push'))
    return calls


async def test_convoy_is_loaded_then_sent(convoy_calls):
    result = await fleet_service.dispatch_convoy(unit(1, 10), unit(2, 20), 5, 3)
    assert [name for name, _ in convoy_calls] == ['create', 'load', 'target', 'move', 'push']
    assert ('load', (1, 50, 5, 3)) in convoy_calls
    assert result['number'] == 9


async def test_failed_departure_returns_the_vehicles(convoy_calls, monkeypatch):
    async def fail(*args, **kwargs):
        raise ValueError('no')

    monkeypatch.setattr(fleet_service, 'move_fleet', fail)
    with pytest.raises(ValueError):
        await fleet_service.dispatch_convoy(unit(1, 10), unit(2, 20), 5, 3)
    assert ('load', (50, 1, 5, 3)) in convoy_calls
    assert convoy_calls[-1] == ('delete', (50,))


@pytest.mark.parametrize("origin,target", [('In Combat', 'Idle'), ('Idle', 'Travelling')])
async def test_convoy_rejects_unavailable_units(convoy_calls, origin, target):
    with pytest.raises(ValueError):
        await fleet_service.dispatch_convoy(unit(1, 10, origin), unit(2, 20, target), 5, 3)
    assert convoy_calls == []


async def test_debris_resolution(monkeypatch):
    rows = [
        {'id': 100, 'faction_fleet_number': 3, 'name': None, 'faction_id': 1},
        {'id': 200, 'faction_fleet_number': 3, 'name': 'Old Guard', 'faction_id': 2},
    ]

    async def debris(faction_id=None, world_id=None):
        return [r for r in rows if faction_id in (None, r['faction_id'])]

    monkeypatch.setattr(fleet_service, 'list_debris_fleets', debris)
    assert (await fleet_service.resolve_debris('3', 2))['id'] == 200
    assert (await fleet_service.resolve_debris('id:100'))['id'] == 100
    assert (await fleet_service.resolve_debris('old guard'))['id'] == 200
    with pytest.raises(ValueError):
        await fleet_service.resolve_debris('3')
    with pytest.raises(ValueError):
        await fleet_service.resolve_debris('100')
