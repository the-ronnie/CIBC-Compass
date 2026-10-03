"""Drivers decomposition (L2-10): rate effect + mix effect equals the overall change exactly."""
import pandas as pd
import pytest

from insight.drivers import decompose, overall


def frames():
    a = pd.DataFrame({"queue": ["early", "late", "mid"], "rate": [50.0, 20.0, 35.0], "n": [600, 100, 300]})
    b = pd.DataFrame({"queue": ["early", "late", "mid"], "rate": [52.0, 18.0, 35.0], "n": [400, 300, 300]})
    return a, b


def test_effects_sum_to_overall_change():
    a, b = frames()
    t = decompose(a, b, "queue", "rate", "n")
    assert t["total_effect"].sum() == pytest.approx(overall(b, "rate", "n") - overall(a, "rate", "n"))
    assert t["rate_effect"].sum() + t["mix_effect"].sum() == pytest.approx(t["total_effect"].sum())


def test_pure_mix_shift_has_no_rate_effect():
    a = pd.DataFrame({"g": ["x", "y"], "r": [10.0, 30.0], "n": [50, 50]})
    b = pd.DataFrame({"g": ["x", "y"], "r": [10.0, 30.0], "n": [20, 80]})
    t = decompose(a, b, "g", "r", "n")
    assert t["rate_effect"].abs().sum() == pytest.approx(0)
    assert t["mix_effect"].sum() == pytest.approx(overall(b, "r", "n") - overall(a, "r", "n"))


def test_group_missing_in_one_period_is_handled():
    a = pd.DataFrame({"g": ["x", "y"], "r": [10.0, 30.0], "n": [50, 50]})
    b = pd.DataFrame({"g": ["x"], "r": [12.0], "n": [100]})
    t = decompose(a, b, "g", "r", "n")
    assert t["total_effect"].sum() == pytest.approx(12.0 - 20.0)
