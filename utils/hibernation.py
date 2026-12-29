# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from utils.faction_utils import get_faction

FACTION_ACTIONS = frozenset({
    'badge shop', 'badge progress',
    'battle end', 'battle result', 'battle answer', 'battle leave-battle',
    'blackmarket slots', 'blackmarket roulette', 'blackmarket chicken', 'blackmarket blackjack', 'blackmarket dice',
    'blockade start', 'blockade end',
    'pact create', 'pact join', 'pact decide', 'pact leave', 'pact end', 'pact remove-member',
    'buy', 'buy-building', 'ceres', 'vesta', 'debris salvage', 'destroy-building', 'upgrade',
    'interception start', 'interception seize', 'interception destroy', 'interception release',
    'population-limit', 'refund', 'refund-building',
    'map claim', 'map unclaim',
    'megaproject build', 'megaproject contribute', 'megaproject progress', 'megaproject build-lane',
    'megaproject port-access-set', 'megaproject port-access-clear',
    'military recruit', 'military dismiss', 'military transfer', 'military cancel',
    'script add', 'script edit', 'script delete', 'script trigger', 'script auto-econ',
    'unit create', 'unit delete', 'unit rename', 'unit move', 'unit status', 'unit repair', 'unit damage',
    'unit set-type', 'unit number',
    'vehicle buy', 'vehicle rename', 'vehicle deregister', 'vehicle transfer', 'vehicle set-type',
    'vehicle refit', 'vehicle number', 'vehicle refund',
    'faction details',
    'merry',
    'war create', 'war join', 'war end', 'war leave',
})
ACTING_PARAMS = {
    'transfer': 'from_faction',
    'trade begin': 'sender',
    'map conquer': 'my_faction',
    'faction rename': 'faction_id',
    **{name: 'faction' for name in FACTION_ACTIONS},
}


async def hibernating_actor(command_name: str, namespace):
    param = ACTING_PARAMS.get(command_name)
    value = getattr(namespace, param, None) if param else None
    if not value:
        return None
    faction = await get_faction(value)
    return faction if faction and faction.hibernated else None
