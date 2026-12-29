# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import pytest
from dtos.refit import VehicleBatch
from services.refit_service import plan_refit
from services.vehicle_service import compute_refit, build_days


def test_cheaper_refit_credits_difference():
    deltas, ratio = compute_refit({"CM": 500, "ER": 999}, {"CM": 1000, "ER": 1})
    by_name = {d["name"]: d["amount"] for d in deltas}
    assert by_name["CM"] == -500
    assert ratio == pytest.approx(0.5)


def test_pricier_refit_charges_difference():
    deltas, ratio = compute_refit({"CM": 2000}, {"CM": 1000})
    by_name = {d["name"]: d["amount"] for d in deltas}
    assert by_name["CM"] == 1000
    assert ratio == pytest.approx(2.0)


def test_ratio_ignores_er_in_totals():
    deltas, ratio = compute_refit({"CM": 1000, "ER": 1_000_000}, {"CM": 1000, "ER": 1})
    by_name = {d["name"]: d["amount"] for d in deltas}
    assert by_name["ER"] == 999_999
    assert "CM" not in by_name
    assert ratio == pytest.approx(1.0)


def test_ratio_clamps_low():
    _, ratio = compute_refit({"CM": 10}, {"CM": 10000})
    assert ratio == pytest.approx(0.1)


def test_ratio_clamps_high():
    _, ratio = compute_refit({"CM": 100000}, {"CM": 10})
    assert ratio == pytest.approx(4.0)


def test_ratio_defaults_to_max_when_old_cost_zero():
    _, ratio = compute_refit({"CM": 100}, {})
    assert ratio == pytest.approx(4.0)


def test_zero_delta_resources_are_omitted():
    deltas, _ = compute_refit({"CM": 1000, "EL": 500}, {"CM": 1000, "EL": 200})
    names = {d["name"] for d in deltas}
    assert "CM" not in names
    assert "EL" in names


def test_full_refit_time_formula():
    deltas, ratio = compute_refit({"CM": 2000}, {"CM": 1000})
    days = build_days(250) * 0.75 * ratio
    assert days == pytest.approx(7.0 * 0.75 * 2.0)


NOW = {"CM": 200}


def test_mixed_batches_are_charged_by_their_own_price():
    plan = plan_refit(10, [VehicleBatch({"CM": 100}, 3), VehicleBatch({"CM": 250}, 2), VehicleBatch(NOW, 5)], NOW, 4.0)
    assert (plan.outdated, plan.unpriced, plan.amount) == (5, 0, 5)
    assert plan.charged == {"CM": 300}
    assert plan.credited == {"CM": 100}


def test_vehicles_at_the_current_price_give_nothing():
    plan = plan_refit(5, [VehicleBatch(NOW, 5)], NOW, 4.0)
    assert plan.lots == []
    with pytest.raises(ValueError):
        plan_refit(5, [VehicleBatch(NOW, 5)], NOW, 4.0, amount=1)


def test_vehicles_without_a_price_need_staff():
    with pytest.raises(ValueError, match="staff"):
        plan_refit(5, [], NOW, 4.0, amount=1)
    plan = plan_refit(5, [VehicleBatch({"CM": 100}, 2)], NOW, 4.0, typed_costs={"CM": 150})
    assert plan.amount == 3
    assert plan.charged == {"CM": 150}
    assert plan.lots[0].old_costs is None


def test_a_design_without_price_cannot_be_refitted():
    with pytest.raises(ValueError):
        plan_refit(5, [VehicleBatch({"CM": 100}, 5)], {}, 4.0)
