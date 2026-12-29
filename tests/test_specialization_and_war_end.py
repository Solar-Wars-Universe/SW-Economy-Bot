# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from repositories.building_repo import get_faction_building_stats
from services import war_service
from services.building_efficiency_service import detect_specialization


def row(resource, building_type, weighted):
    return {
        'resource_name': resource, 'building_type': building_type,
        'unweighted': 1, 'actual': 1, 'weighted': weighted,
    }


async def specialization(fake_db, rows):
    fake_db.fetch_queue.append(rows)
    stats = await get_faction_building_stats(1)
    return await detect_specialization(1, stats=stats)


async def test_exact_half_specializes_despite_small_groups(fake_db):
    rows = [row('CM', 'extractor', Decimal('2.4'))] + [row(None, 'city', Decimal('0.6')) for _ in range(4)]
    is_specialized, name, _ = await specialization(fake_db, rows)
    assert is_specialized and name == 'CM'


async def test_just_below_half_does_not_specialize(fake_db):
    rows = [row('CM', 'extractor', Decimal('4.9')), row('EL', 'refinery', Decimal('2.6')), row('CS', 'farm', Decimal('2.5'))]
    is_specialized, _, _ = await specialization(fake_db, rows)
    assert not is_specialized


async def test_war_end_grants_scaled_spirits(monkeypatch):
    granted = {}

    def answer(value):
        async def run(*args):
            return value
        return run

    async def upsert(faction_id, spirit_type_id, value):
        granted[faction_id] = value

    repo = war_service.war_repo
    started = datetime.now(timezone.utc) - timedelta(days=25, hours=1)
    monkeypatch.setattr(repo, 'get_war_row', answer(SimpleNamespace(date_start=started)))
    monkeypatch.setattr(repo, 'get_war_participants', answer([{'side': 'A', 'faction_id': 1}, {'side': 'B', 'faction_id': 2}]))
    monkeypatch.setattr(repo, 'get_war_side_stats', answer([]))
    monkeypatch.setattr(repo, 'get_total_battles', answer({'count': 0}))
    monkeypatch.setattr(repo, 'get_victorious_recovering_spirit_types', answer([
        {'key': 'victorious', 'id': 1, 'fixed_value': Decimal('0.1')},
        {'key': 'recovering', 'id': 2, 'fixed_value': Decimal('0.05')},
    ]))
    monkeypatch.setattr(repo, 'upsert_national_spirit_ended', upsert)
    monkeypatch.setattr(repo, 'end_war_sp', answer(None))
    monkeypatch.setattr('services.occupation_service.end_war', answer([]))
    monkeypatch.setattr(war_service, 'revoke_war_spirits_if_not_at_war', answer(None))

    await war_service.end_war(1, 1, ['A'], ['B'])
    assert granted == {1: Decimal('0.05'), 2: Decimal('0.025')}
