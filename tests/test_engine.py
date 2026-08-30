import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.engine import (
    compute_drift,
    concentration_flags,
    load_config,
    risk_tier,
    target_allocation,
)

CONFIG = load_config()


def test_target_allocation_matches_anchor_points_exactly():
    for anchor in CONFIG["riskCurve"]:
        result = target_allocation(anchor["score"], CONFIG)
        assert result["equities"] == anchor["equities"]
        assert result["bonds"] == anchor["bonds"]
        assert result["cash"] == anchor["cash"]


def test_target_allocation_interpolates_between_anchors():
    at_0 = target_allocation(0, CONFIG)
    at_25 = target_allocation(25, CONFIG)
    at_12_5 = target_allocation(12.5, CONFIG)
    # el punto medio debe caer exactamente entre los dos anclajes
    assert at_12_5["equities"] == round((at_0["equities"] + at_25["equities"]) / 2, 10)


def test_target_allocation_is_monotonic_in_equities():
    scores = list(range(0, 101, 5))
    equities = [target_allocation(s, CONFIG)["equities"] for s in scores]
    assert equities == sorted(equities)


def test_target_allocation_clamps_out_of_range_scores():
    below = target_allocation(-50, CONFIG)
    above = target_allocation(500, CONFIG)
    assert below == target_allocation(0, CONFIG)
    assert above == target_allocation(100, CONFIG)


def test_risk_tier_boundaries():
    assert risk_tier(33, CONFIG) == "conservador"
    assert risk_tier(34, CONFIG) == "moderado"
    assert risk_tier(66, CONFIG) == "moderado"
    assert risk_tier(67, CONFIG) == "arriesgado"


def test_compute_drift_flags_only_beyond_threshold():
    target = {"equities": 0.50, "bonds": 0.40, "cash": 0.10}
    actual = {"equities": 0.58, "bonds": 0.32, "cash": 0.10}
    drift = compute_drift(target, actual, threshold_pct=10)
    by_class = {d["asset_class"]: d for d in drift}
    assert by_class["equities"]["delta_pct"] == 8.0
    assert by_class["equities"]["is_drifted"] is False
    assert by_class["bonds"]["delta_pct"] == -8.0
    assert by_class["cash"]["delta_pct"] == 0.0


def test_compute_drift_flags_beyond_threshold():
    target = {"equities": 0.50, "bonds": 0.40, "cash": 0.10}
    actual = {"equities": 0.70, "bonds": 0.20, "cash": 0.10}
    drift = compute_drift(target, actual, threshold_pct=10)
    by_class = {d["asset_class"]: d for d in drift}
    assert by_class["equities"]["is_drifted"] is True
    assert by_class["bonds"]["is_drifted"] is True


def test_compute_drift_handles_asset_class_absent_from_target():
    # cliente con tramo opcional (real_estate) que la curva base no reserva
    target = {"equities": 0.50, "bonds": 0.40, "cash": 0.10}
    actual = {"equities": 0.45, "bonds": 0.35, "cash": 0.10, "real_estate": 0.10}
    drift = compute_drift(target, actual, threshold_pct=10)
    by_class = {d["asset_class"]: d for d in drift}
    assert by_class["real_estate"]["target_pct"] == 0.0
    assert by_class["real_estate"]["delta_pct"] == 10.0


def test_concentration_flags_only_above_threshold():
    holdings = {"QQQ": 0.30, "SPY": 0.20, "GOVT": 0.50}
    flags = concentration_flags(holdings, threshold_pct=25)
    tickers = [f["ticker"] for f in flags]
    assert tickers == ["GOVT", "QQQ"]


def test_concentration_flags_sorted_descending():
    holdings = {"A": 0.30, "B": 0.60, "C": 0.10}
    flags = concentration_flags(holdings, threshold_pct=25)
    assert [f["ticker"] for f in flags] == ["B", "A"]
