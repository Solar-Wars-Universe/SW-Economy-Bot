# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import pytest
from services.ratings.air_rating_service import rate_aircraft


def reference(mach, vtol, helo, stealth, length, wingspan, guns, capacity, vaccel, shield, cargo, systems, other, drone):
    meters = max(length, wingspan)
    hardpoints = (capacity / (5 * meters)) + ((10 ** -9) * ((capacity / (3 * meters)) ** 5))
    typmod = 1.5 if vaccel and mach else 1.25 if vaccel else 1
    thrust = (vaccel ** 2) / 10

    sclmod = (1.1 ** mach) + (0.25 if vtol and not helo else 0) + (0.25 if stealth else 0)
    er = ((sclmod * meters) + guns + hardpoints + thrust + (50 if shield else 0) + cargo + systems * 10 + other) * typmod
    cm = ((sclmod * 10 * meters) + guns + hardpoints + thrust + (50 if shield else 0) + cargo * 10 + systems * 10 + other) * typmod
    sclmod = (1.1 ** mach) + (0.5 if vtol and not helo else 0) + (0.5 if stealth else 0)
    el = ((sclmod * 10 * meters) + guns / 2 + hardpoints + thrust + (100 if shield else 0) + cargo * 5 + systems * 15 + other) * typmod
    sclmod = (1.1 ** mach) + (0.1 if vtol and not helo else 0) + (0.1 if stealth else 0)
    cs = ((sclmod * meters) + guns + hardpoints + thrust + systems * 15 + other) * typmod
    return {
        'ER': er * 1000000, 'CM': (0.9 if drone else 1) * cm,
        'EL': (1.5 if drone else 1) * el, 'CS': (0.5 if drone else 1) * cs,
    }


@pytest.mark.parametrize("values", [
    (0, False, False, False, 20, 0, 0, 0, 0, False, 0, 0, 0, False),
    (2, True, False, True, 15, 22, 4, 8000, 0, False, 3, 2, 1.5, False),
    (0.3, True, True, False, 18, 16, 2, 1500, 0, False, 10, 1, 0, False),
    (0, False, False, True, 60, 40, 12, 50000, 45, True, 20, 5, 7, False),
    (3, True, False, True, 30, 30, 6, 20000, 20, True, 5, 3, 2, True),
])
def test_matches_reference_formula(values):
    keys = ('speed_mach', 'vtol', 'helicopter', 'stealth', 'length', 'wingspan', 'guns', 'ordnance_kg',
            'vacuum_acceleration', 'shield', 'cargo', 'systems', 'other', 'drone')
    result = rate_aircraft(dict(zip(keys, values)))
    for name, expected in reference(*values).items():
        assert result[name] == pytest.approx(expected, abs=1)


def test_drone_scales_costs_instead_of_replacing_them():
    crewed = rate_aircraft({'length': 20})
    drone = rate_aircraft({'length': 20, 'drone': True})
    assert (drone['CM'], drone['EL'], drone['CS']) == (180, 300, 10)
    assert drone['ER'] == crewed['ER']


def test_old_stealth_labels():
    plain = rate_aircraft({'length': 20})
    assert rate_aircraft({'length': 20, 'stealth': 'none'}) == plain
    assert rate_aircraft({'length': 20, 'stealth': 'yes'}) == rate_aircraft({'length': 20, 'stealth': True})


def test_zero_size_is_rejected():
    with pytest.raises(ValueError):
        rate_aircraft({'length': 0})
