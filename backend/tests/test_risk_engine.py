"""AI risk model: feature construction, training and calibration."""
from __future__ import annotations

import numpy as np
import pytest

from app.models import RiskLevel
from app.services.risk_engine import (
    FEATURES,
    RiskContext,
    RiskModel,
    classify,
    generate_training_data,
    night_factor,
    roc_auc,
    speed_anomaly,
)


@pytest.fixture(scope="module")
def trained_model():
    model = RiskModel()
    X, y = generate_training_data(n_samples=4000, seed=11)
    model.train(X, y)
    return model


# ------------------------------------------------------------------ features
def test_night_factor_is_zero_during_the_day():
    for hour in range(6, 18):
        assert night_factor(hour) == 0.0


def test_night_factor_peaks_at_2am():
    assert night_factor(2) == pytest.approx(1.0)
    assert night_factor(20) < night_factor(23) < night_factor(1) <= night_factor(2)
    assert night_factor(4) < night_factor(2)


def test_night_factor_handles_hour_wraparound():
    assert night_factor(26) == night_factor(2)


def test_speed_anomaly_flags_stillness_and_extremes():
    assert speed_anomaly(0.0) > 0.5      # not moving at all
    assert speed_anomaly(4.0) == 0.0     # walking
    assert speed_anomaly(150.0) > speed_anomaly(50.0)


def test_feature_vector_is_normalised():
    ctx = RiskContext(
        zone_risk=5.0,                # deliberately out of range
        hour_local=2,
        nearest_service_m=100_000,
        speed_kmh=400,
        minutes_since_last_ping=999,
        itinerary_distance_m=100_000,
        battery_pct=0,
    )
    vector = ctx.to_vector()
    assert set(vector) == set(FEATURES)
    for name, value in vector.items():
        assert 0.0 <= value <= 1.0, f"{name} escaped [0,1]: {value}"


def test_missing_itinerary_contributes_no_deviation():
    ctx = RiskContext(itinerary_distance_m=None)
    assert ctx.to_vector()["route_deviation"] == 0.0


# ------------------------------------------------------------------ training
def test_training_recovers_the_latent_weights(trained_model):
    # zone_risk dominates the generator, so it must dominate the fit too.
    weights = trained_model.weights
    assert weights["zone_risk"] == max(weights.values())
    assert all(w > 0 for w in weights.values()), "every feature raises risk"
    assert trained_model.bias < 0, "baseline situation must be safe"


def test_model_discriminates_better_than_chance(trained_model):
    X, y = generate_training_data(n_samples=2000, seed=99)
    scores = np.array(
        [trained_model.predict_proba(dict(zip(FEATURES, row))) for row in X]
    )
    assert roc_auc(y, scores) > 0.7


def test_roc_auc_edge_cases():
    assert roc_auc(np.array([1, 1]), np.array([0.5, 0.6])) == 0.5   # no negatives
    assert roc_auc(np.array([0, 1]), np.array([0.1, 0.9])) == 1.0   # perfect
    assert roc_auc(np.array([0, 1]), np.array([0.9, 0.1])) == 0.0   # inverted


# ----------------------------------------------------------------- inference
def test_safe_daytime_walk_scores_low(trained_model):
    ctx = RiskContext(
        zone_risk=0.02, hour_local=14, nearest_service_m=300,
        speed_kmh=4.5, minutes_since_last_ping=1.0, battery_pct=90,
    )
    assessment = trained_model.assess(ctx)
    assert assessment.level == RiskLevel.SAFE
    assert assessment.safety_score > 80


def test_restricted_zone_at_night_scores_critical(trained_model):
    ctx = RiskContext(
        zone_risk=0.95, hour_local=2, nearest_service_m=4800,
        speed_kmh=0.0, minutes_since_last_ping=25,
        itinerary_distance_m=8000, battery_pct=5,
    )
    assessment = trained_model.assess(ctx)
    assert assessment.level == RiskLevel.CRITICAL
    assert assessment.safety_score < 20


def test_risk_increases_monotonically_with_zone_risk(trained_model):
    scores = [
        trained_model.assess(RiskContext(zone_risk=z, hour_local=12)).score
        for z in (0.0, 0.25, 0.5, 0.75, 1.0)
    ]
    assert scores == sorted(scores)


def test_contributions_sum_to_100_when_risk_present(trained_model):
    ctx = RiskContext(zone_risk=0.8, hour_local=23, nearest_service_m=4000)
    assessment = trained_model.assess(ctx)
    assert sum(assessment.contributions.values()) == pytest.approx(100.0, abs=0.5)


def test_top_factors_are_ranked_and_labelled(trained_model):
    ctx = RiskContext(zone_risk=0.9, hour_local=12, nearest_service_m=200)
    factors = trained_model.assess(ctx).top_factors(3)
    assert factors[0]["feature"] == "zone_risk"
    assert factors[0]["label"]
    contributions = [f["contribution_pct"] for f in factors]
    assert contributions == sorted(contributions, reverse=True)


def test_safety_score_is_the_inverse_of_risk(trained_model):
    assessment = trained_model.assess(RiskContext(zone_risk=0.5, hour_local=12))
    assert assessment.safety_score == int(round((1 - assessment.score) * 100))


# ------------------------------------------------------------ classification
def test_classify_thresholds():
    assert classify(0.0) == RiskLevel.SAFE
    assert classify(0.27) == RiskLevel.SAFE
    assert classify(0.28) == RiskLevel.CAUTION
    assert classify(0.49) == RiskLevel.CAUTION
    assert classify(0.50) == RiskLevel.HIGH
    assert classify(0.74) == RiskLevel.HIGH
    assert classify(0.75) == RiskLevel.CRITICAL
    assert classify(1.0) == RiskLevel.CRITICAL


# ---------------------------------------------------------------- persistence
def test_model_round_trips_through_disk(trained_model, tmp_path):
    path = tmp_path / "model.json"
    trained_model.save(path)
    reloaded = RiskModel.load(path)
    assert reloaded is not None
    assert reloaded.weights == trained_model.weights
    assert reloaded.bias == trained_model.bias

    ctx = RiskContext(zone_risk=0.6, hour_local=22)
    assert reloaded.assess(ctx).score == trained_model.assess(ctx).score


def test_load_rejects_a_stale_feature_set(trained_model, tmp_path):
    import json

    path = tmp_path / "stale.json"
    payload = trained_model.to_dict()
    payload["features"] = ["only_one_feature"]
    path.write_text(json.dumps(payload))
    assert RiskModel.load(path) is None, "a changed feature set must force a retrain"


def test_load_missing_file_returns_none(tmp_path):
    assert RiskModel.load(tmp_path / "does-not-exist.json") is None
