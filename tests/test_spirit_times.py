# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timedelta, timezone

import pytest
from dtos.national_spirit import NationalSpirit
from services import event_queue as queue_module, national_spirit_service, port_service, travel_time_service
from commands.econ.national_spirits import _spirit_line

NOW = datetime(2026, 5, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize("modifiers,expected", [
    ({}, 1.0),
    ({'time': -0.5}, 0.5),
    ({'travel_time': 0.25}, 1.25),
    ({'time': -0.5, 'travel_time': 0.25}, 0.75),
    ({'build_time': -0.5}, 1.0),
    ({'time': -3}, 0.1),
])
async def test_travel_factor(spirit_modifiers, modifiers, expected):
    spirit_modifiers.update(modifiers)
    assert await national_spirit_service.get_time_factor(1, 'travel_time') == pytest.approx(expected)


async def test_faction_travel_time_scales_base(spirit_modifiers):
    spirit_modifiers['travel_time'] = -0.5
    assert await travel_time_service.calculate_faction_travel_time("Earth", "Earth", 1) == timedelta(minutes=7.5)
    assert await travel_time_service.calculate_travel_time("Earth", "Earth") == timedelta(minutes=15)


async def test_route_applies_factor_once(spirit_modifiers, monkeypatch):
    async def base(*args):
        return timedelta(hours=10)

    async def no_lanes(*args):
        return {}

    monkeypatch.setattr(port_service, "calculate_travel_time", base)
    monkeypatch.setattr(port_service, "_build_lane_edges", no_lanes)
    spirit_modifiers['time'] = -0.5
    route = await port_service.calculate_best_route(1, "A", 2, "B", 9, port_service.TRAFFIC_UNITS)
    assert route['duration'] == timedelta(hours=5)


async def test_stored_arrival_wins_over_recalculation(spirit_modifiers):
    stored = NOW + timedelta(hours=3)
    assert await travel_time_service.resolve_arrival("Earth", "Earth", NOW, stored, 1) == stored
    spirit_modifiers['time'] = -0.5
    assert await travel_time_service.resolve_arrival("Earth", "Earth", NOW, None, 1) == NOW + timedelta(minutes=7.5)


async def test_queue_reload_uses_stored_arrival(monkeypatch):
    from repositories import event_queue_repo
    arrival = datetime.now(timezone.utc) + timedelta(minutes=30)
    pushed = []

    async def empty(*args):
        return []

    async def fleets():
        return [{'id': 1, 'faction_id': 3, 'from_world': 'A', 'to_world': 'B', 'moving_to': 2,
                 'moving_since': NOW, 'arrival_time': arrival}]

    async def push(when, kind, payload):
        pushed.append((when, kind))

    for name in ('get_due_transfers', 'get_due_constructions', 'get_due_recruitments'):
        monkeypatch.setattr(event_queue_repo, name, empty)
    monkeypatch.setattr(event_queue_repo, "get_moving_fleets", fleets)
    queue = type(queue_module.event_queue)()
    monkeypatch.setattr(queue, "push_income_event", empty)
    monkeypatch.setattr(queue, "push", push)
    await queue.load_window()
    assert pushed == [(arrival, 'fleet_arrival')]


def test_spirit_lines():
    seasonal = NationalSpirit("Frost", "time", -0.5, None, None, "01-06")
    granted = NationalSpirit("War Effort", "efficiency", 0.05, NOW, None)
    assert _spirit_line(seasonal) == "**Frost:** -50% Build, Recruitment and Travel Time until January 6"
    assert _spirit_line(granted) == "**War Effort:** +5% Efficiency"
