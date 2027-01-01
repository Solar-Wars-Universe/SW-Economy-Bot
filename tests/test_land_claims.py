# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import io
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
from PIL import Image

from commands.map import cancel_claim as cancel_command
from dtos.land_claim import LandClaim, LandPaint
from services import land_claim_service, land_claims, map_overlay_service, map_painter, map_service, web_announcements
from services.map_overlay_service import _hex_center, _parse_editor_overlay, _render_overlay_sync

WORLD = {'id': 5, 'name': 'Mars', 'hex_count': 1000}


def make_overlay(width=80, height=60, **extra):
    return {
        'width': width, 'height': height, 'hexes': [[None] * height for _ in range(width)],
        'factions': [{'id': 3, 'name': 'Hausterian Empire', 'abb': 'Hausteria', 'fill': 'd95000'}], **extra,
    }


def make_background():
    output = io.BytesIO()
    Image.new('RGB', (600, 500), (10, 20, 30)).save(output, format='PNG')
    return output.getvalue()


def make_claim(**extra):
    values = dict(
        id=7, faction_id=9, faction_name='Hausterian Empire', from_name=None, color='#d95000', world_name='Mars', hexes=2,
        cells=[[4, 5], [4, 6]], influence_cost=40, due_at=None,
    )
    return LandClaim(**{**values, **extra})


class FakeChannel:
    def __init__(self, can_attach=True):
        self.sent = []
        self.guild = SimpleNamespace(me=object())
        self.can_attach = can_attach

    def permissions_for(self, _):
        return SimpleNamespace(attach_files=self.can_attach)

    async def send(self, **kwargs):
        self.sent.append(kwargs)


def test_paint_uses_the_nation_already_on_the_map():
    overlay = make_overlay()
    assert map_painter.paint_cells(overlay, [[4, 5], [4, 6]], ['Hausterian Empire'], '#d95000') == 2
    assert overlay['hexes'][4][5] == overlay['hexes'][4][6] == 3
    assert len(overlay['factions']) == 1


def test_paint_adds_a_missing_nation():
    overlay = make_overlay()
    map_painter.paint_cells(overlay, [[0, 0]], ['Republic of Testing', 'Testing'], '#112233')
    added = overlay['factions'][-1]
    assert (added['id'], added['name'], added['abb'], added['fill']) == (4, 'Republic of Testing', 'Testing', '112233')
    assert overlay['hexes'][0][0] == 4


def test_paint_never_takes_painted_land():
    overlay = make_overlay()
    overlay['hexes'][4][5] = 8
    assert map_painter.paint_cells(overlay, [[4, 5], [4, 6], [500, 1]], ['Hausteria'], None) == 1
    assert overlay['hexes'][4][5] == 8


def test_conquest_repaints_only_what_the_loser_holds():
    overlay = make_overlay()
    overlay['factions'].append({'id': 8, 'name': 'Nexus', 'abb': 'Nexus', 'fill': '000000'})
    overlay['hexes'][4][5], overlay['hexes'][4][6] = 8, 1
    assert map_painter.paint_cells(overlay, [[4, 5], [4, 6], [4, 7]], ['Hausteria'], None, ['Nexus']) == 1
    assert overlay['hexes'][4][5:8] == [3, 1, None]


def test_unclaim_erases_only_own_land():
    overlay = make_overlay()
    overlay['hexes'][4][5], overlay['hexes'][4][6] = 3, 8
    assert map_painter.paint_cells(overlay, [[4, 5], [4, 6]], [], None, ['Hausteria']) == 1
    assert overlay['hexes'][4][5:7] == [None, 8]


def test_nothing_is_painted_when_the_former_holder_is_not_on_the_map():
    overlay = make_overlay()
    assert map_painter.paint_cells(overlay, [[4, 5]], ['Hausteria'], None, ['Nobody Known']) == 0
    assert overlay['hexes'][4][5] is None


@pytest.mark.parametrize('kind, has_coordinates', [('conquest', False), ('unclaim', False), ('annexation', True)])
def test_only_land_painted_by_hand_shows_coordinates_beside_the_image(kind, has_coordinates):
    data = {'faction': 'A', 'from': 'B', 'world': 'Mars', 'hexes': 1, 'cells': [[4, 5]], 'influence': 10}
    embed = web_announcements.build_embed(kind, data, has_image=True)
    assert any('column' in field.name for field in embed.fields) is has_coordinates


def test_paint_fills_short_columns():
    overlay = make_overlay(hexes=[[], None])
    assert map_painter.paint_cells(overlay, [[1, 2], [79, 59]], ['Hausteria'], None) == 2
    assert overlay['hexes'][79][59] == 3


@pytest.mark.parametrize('raw', ['{"client_email": "a"}', 'not base64!', '[]'])
def test_bad_service_account_is_refused_without_showing_it(raw):
    with pytest.raises(ValueError) as error:
        map_painter.set_service_account(raw)
    assert raw not in str(error.value)
    assert not map_painter.is_ready()


async def test_paint_retries_when_the_map_changed_and_writes_only_the_overlay(monkeypatch):
    patches = []

    def respond(request):
        if request.method == 'GET':
            stored = {'overlay': {'stringValue': json.dumps(make_overlay())}, 'background': {'stringValue': 'x'}}
            return httpx.Response(200, json={'updateTime': f't{len(patches)}', 'fields': {'Mars': {'mapValue': {'fields': stored}}}})
        patches.append(request)
        if len(patches) == 1:
            return httpx.Response(400, json={'error': {'status': 'FAILED_PRECONDITION'}})
        return httpx.Response(200, json={})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(map_painter.httpx, 'AsyncClient', lambda **_: real_client(transport=httpx.MockTransport(respond)))

    async def token(_):
        return 'token'

    async def no_sleep(_):
        return None

    monkeypatch.setattr(map_painter, '_access_token', token)
    monkeypatch.setattr(map_painter.asyncio, 'sleep', no_sleep)

    assert await map_painter.paint('mars', [[4, 5]], ['Hausteria'], None) == 1
    assert len(patches) == 2
    query = patches[1].url.params
    assert query['updateMask.fieldPaths'] == '`Mars`.overlay'
    assert query['currentDocument.updateTime'] == 't1'
    written = json.loads(patches[1].content)['fields']['Mars']['mapValue']['fields']
    assert list(written) == ['overlay']
    assert json.loads(written['overlay']['stringValue'])['hexes'][4][5] == 3


def test_highlight_is_cropped_around_the_cells():
    parsed = _parse_editor_overlay(make_overlay())
    image = Image.open(io.BytesIO(_render_overlay_sync(make_background(), parsed, {'cells': [[40, 30]], 'color': '#ff0000'})))
    assert image.size == (700, 700)
    red, green, blue, _ = image.convert('RGBA').getpixel((350, 350))
    assert red > 200 and green < 40 and blue < 40


def test_highlight_in_a_corner_stays_on_the_map():
    parsed = _parse_editor_overlay(make_overlay())
    image = Image.open(io.BytesIO(_render_overlay_sync(make_background(), parsed, {'cells': [[1, 1]], 'color': '#ff0000'})))
    x, y = _hex_center(1, 1)
    assert image.convert('RGBA').getpixel((int(x), int(y)))[0] > 200


def test_map_without_highlight_is_not_cropped():
    overlay = make_overlay()
    overlay['hexes'][4][5] = 3
    image = Image.open(io.BytesIO(_render_overlay_sync(make_background(), _parse_editor_overlay(overlay))))
    assert image.width > 2900


async def test_claim_is_posted_with_image_and_then_gets_its_deadline(monkeypatch):
    channel, marked = FakeChannel(), []

    async def unposted(_):
        return [make_claim()]

    async def mark(claim_id, due_at):
        assert channel.sent
        marked.append((claim_id, due_at))

    async def image(_):
        return b'png'

    monkeypatch.setattr(land_claim_service, 'get_unposted_claims', unposted)
    monkeypatch.setattr(land_claim_service, 'mark_claim_posted', mark)
    monkeypatch.setattr(web_announcements, 'render_land', image)
    await web_announcements.post_claims(channel)

    sent = channel.sent[0]
    names = [field.name for field in sent['embed'].fields]
    assert sent['file'].filename == 'land.png'
    assert sent['embed'].image.url == 'attachment://land.png'
    assert not any('column' in name for name in names)
    assert 'claim 7' in next(field.value for field in sent['embed'].fields if field.name == 'Cancel')
    hours = (marked[0][1] - datetime.now(timezone.utc)).total_seconds() / 3600
    assert marked[0][0] == 7 and 23.9 < hours <= 24


@pytest.mark.parametrize('can_attach', [True, False])
async def test_coordinates_are_posted_when_there_is_no_image(monkeypatch, can_attach):
    async def broken(_):
        raise RuntimeError('offline')

    monkeypatch.setattr(map_overlay_service, 'fetch_world_map_config', broken)
    channel = FakeChannel(can_attach)
    await web_announcements.send_land(channel, 'unclaim', {'faction': 'A', 'world': 'Mars', 'hexes': 1, 'cells': [[4, 5]]})
    assert 'file' not in channel.sent[0]
    assert channel.sent[0]['embed'].fields[-1].value == '4: 5'


async def test_request_claim_reserves_without_adding_land(fake_db, monkeypatch):
    async def price(*_):
        return {'influence_cost': 40, 'held': 3, 'off_capital_system': False}

    monkeypatch.setattr(map_service, 'price_claim', price)
    fake_db.fetchval_queue.append(7)
    result = await land_claim_service.request_claim(9, WORLD, 2, [[4, 5], [4, 6]])
    assert result == {'claim_id': 7, 'influence_cost': 40, 'hours': 24}
    assert len(fake_db.executed) == 1
    assert 'sp_request_land_claim' in fake_db.executed[0][1]
    assert fake_db.executed[0][2] == (9, 5, 2, '[[4, 5], [4, 6]]', 40)


async def test_conquest_waits_too_and_costs_ten_influence_a_hex(fake_db):
    fake_db.fetchval_queue.append(8)
    result = await land_claim_service.request_conquest(9, 4, 5, 2, [[4, 5], [4, 6]])
    assert result == {'claim_id': 8, 'influence_cost': 20, 'hours': 24}
    assert len(fake_db.executed) == 1 and 'sp_request_land_conquest' in fake_db.executed[0][1]


def test_pending_conquest_names_both_nations_and_how_to_cancel():
    data = {'faction': 'A', 'from': 'B', 'world': 'Mars', 'hexes': 2, 'cells': [[1, 1]], 'influence': 20, 'claim': 8, 'due': 1}
    embed = web_announcements.build_embed('conquest', data, has_image=True)
    assert embed.description == '**A** is conquering **2** hex(es) from **B** on **Mars**.'
    assert 'claim 8' in next(field.value for field in embed.fields if field.name == 'Cancel')


async def test_land_being_conquered_cannot_be_given_up(fake_db):
    fake_db.fetchrow_queue.append({'territory': 10})
    fake_db.fetchval_queue.append(4)
    with pytest.raises(ValueError, match='being conquered'):
        await map_service.unclaim_hex(9, 5, 'Mars', 7)


async def test_cancel_passes_on_why_it_failed(monkeypatch):
    async def gone(_):
        raise asyncpg.exceptions.RaiseError('This claim is no longer pending.')

    monkeypatch.setattr(land_claim_service.land_claim_repo, 'cancel_claim', gone)
    with pytest.raises(ValueError, match='no longer pending'):
        await land_claim_service.cancel_claim(7)


@pytest.mark.parametrize('user_id, level, is_cancelled', [(1, 0, True), (2, 4, True), (2, 3, False)])
async def test_only_leader_or_staff_cancels(monkeypatch, user_id, level, is_cancelled):
    from services import user_service
    cancelled, replies = [], []

    async def claim(_):
        return make_claim()

    async def faction(_):
        return SimpleNamespace(leader_id=1)

    async def access(_):
        return level

    async def cancel(claim_id):
        cancelled.append(claim_id)
        return 40

    async def reply(**kwargs):
        replies.append(kwargs)

    monkeypatch.setattr(cancel_command, 'get_claim', claim)
    monkeypatch.setattr(cancel_command, 'get_faction_by_id', faction)
    monkeypatch.setattr(cancel_command, 'cancel_claim_service', cancel)
    monkeypatch.setattr(user_service, 'get_user_access_level', access)
    interaction = SimpleNamespace(
        user=SimpleNamespace(id=user_id), response=SimpleNamespace(defer=lambda **_: reply()), followup=SimpleNamespace(send=reply),
    )
    await cancel_command.cancel_claim.callback(interaction, 7)
    assert cancelled == ([7] if is_cancelled else [])


async def test_failed_paint_is_kept_and_others_go_on(monkeypatch):
    finished, tries = [], []

    async def paints(_):
        return [LandPaint(n, ['A'], [], None, world, [[1, 1]]) for n, world in enumerate(['Broken', 'Missing', 'Mars', 'Broken'])]

    async def paint(world_name, *_):
        if world_name == 'Broken':
            tries.append(world_name)
            raise RuntimeError('offline')
        if world_name == 'Missing':
            raise map_painter.MapMissing('no map')
        return 1

    async def finish(paint_id):
        finished.append(paint_id)

    monkeypatch.setattr(land_claim_service, 'get_paints', paints)
    monkeypatch.setattr(land_claim_service, 'finish_paint', finish)
    monkeypatch.setattr(map_painter, 'paint', paint)
    monkeypatch.setattr(map_painter, 'is_ready', lambda: True)
    assert await land_claims.paint_finished_claims() is False
    assert finished == [1, 2]
    assert len(tries) == 1


async def test_war_end_gives_occupied_land_back(monkeypatch):
    from contextlib import asynccontextmanager
    from database.db_manager import db
    from services import occupation_service
    queries = []

    class Connection:
        @asynccontextmanager
        async def transaction(self):
            yield

        async def fetchval(self, query, *args):
            return 1

        async def execute(self, query, *args):
            queries.append((query, args))

    @asynccontextmanager
    async def connection():
        yield Connection()

    async def connected():
        return None

    monkeypatch.setattr(db, '_ensure_connected', connected)
    monkeypatch.setattr(db, 'get_connection', connection)
    await occupation_service.end_war(3, 9)
    assert [args for _, args in queries] == [(3,), (3, 9)]
    assert 'DELETE FROM war_occupations' in queries[0][0]
    assert 'sp_end_war' in queries[1][0]
