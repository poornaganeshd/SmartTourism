"""AI risk-prediction engine.

A logistic-regression classifier estimates the probability that a tourist's
current situation will escalate into a safety incident. The model is trained by
batch gradient descent on a synthetic, rule-generated incident corpus (see
`generate_training_data`) and its weights are persisted as JSON so the API can
load them instantly at start-up and retrain on demand.

Every feature is normalised to [0, 1] and carries a plain-English label, which
makes the prediction explainable — the API returns the per-feature contribution
alongside the score so a tourist (or an officer) can see *why* a risk was raised.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ..config import settings
from ..models import RiskLevel

FEATURES: list[str] = [
    "zone_risk",
    "night_factor",
    "isolation",
    "speed_anomaly",
    "inactivity",
    "route_deviation",
    "battery_risk",
]

FEATURE_LABELS: dict[str, str] = {
    "zone_risk": "Risk level of the zone the tourist is currently inside",
    "night_factor": "How deep into night-time hours the reading was taken",
    "isolation": "Distance from the nearest hospital / police / help desk",
    "speed_anomaly": "Movement speed deviating from normal tourist travel",
    "inactivity": "Time elapsed since the previous location update",
    "route_deviation": "Distance strayed from the planned itinerary",
    "battery_risk": "Risk of losing contact due to a low device battery",
}

# Latent weights used only to *generate* the synthetic corpus. The trained model
# has to rediscover something close to these from the labelled samples.
_GROUND_TRUTH = {
    "zone_risk": 3.1,
    "night_factor": 1.5,
    "isolation": 1.4,
    "speed_anomaly": 1.1,
    "inactivity": 1.8,
    "route_deviation": 1.6,
    "battery_risk": 0.8,
}
_GROUND_TRUTH_BIAS = -3.6

MODEL_VERSION = "1.0.0"


# --------------------------------------------------------------------- features
@dataclass
class RiskContext:
    """Raw signals collected for one location ping, before normalisation."""

    zone_risk: float = 0.0           # 0-1, max risk weight of containing fences
    hour_local: int = 12             # 0-23
    nearest_service_m: float = 500.0  # metres to closest emergency service
    speed_kmh: float = 4.0
    minutes_since_last_ping: float = 1.0
    itinerary_distance_m: float | None = None  # None => no plan filed
    battery_pct: float = 100.0

    def to_vector(self) -> dict[str, float]:
        return {
            "zone_risk": _clamp(self.zone_risk),
            "night_factor": night_factor(self.hour_local),
            "isolation": _clamp(self.nearest_service_m / 5000.0),
            "speed_anomaly": speed_anomaly(self.speed_kmh),
            "inactivity": _clamp(self.minutes_since_last_ping / 30.0),
            "route_deviation": (
                0.0
                if self.itinerary_distance_m is None
                else _clamp(self.itinerary_distance_m / settings.route_deviation_metres)
            ),
            "battery_risk": _clamp((100.0 - self.battery_pct) / 100.0) ** 2,
        }


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def night_factor(hour: int) -> float:
    """Zero through the day, ramping across the evening to a peak at 02:00."""
    hour = hour % 24
    if 6 <= hour < 18:
        return 0.0
    # Hours elapsed into the night window: 0 at 18:00, 8 at 02:00, 12 at 06:00.
    t = hour - 18 if hour >= 18 else hour + 6
    if t <= 8:
        return round((t / 8.0) ** 1.6, 4)
    return round((1.0 - (t - 8) / 4.0) ** 0.8, 4)


def speed_anomaly(speed_kmh: float) -> float:
    """Walking pace is normal; being motionless or unusually fast is not."""
    if speed_kmh < 0.3:
        return 0.55                      # stationary for a whole sampling window
    if speed_kmh <= 8.0:
        return 0.0                       # walking / jogging
    if speed_kmh <= 60.0:
        return _clamp((speed_kmh - 8.0) / 120.0)   # ordinary vehicle travel
    return _clamp(0.45 + (speed_kmh - 60.0) / 100.0)


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -60, 60)))


# ------------------------------------------------------------------------ model
@dataclass
class RiskModel:
    weights: dict[str, float] = field(default_factory=dict)
    bias: float = 0.0
    trained_at: str = ""
    training_samples: int = 0
    accuracy: float = 0.0
    auc: float = 0.0
    version: str = MODEL_VERSION

    # ---------------------------------------------------------------- inference
    def predict_proba(self, vector: dict[str, float]) -> float:
        z = self.bias + sum(self.weights.get(f, 0.0) * vector.get(f, 0.0) for f in FEATURES)
        return float(sigmoid(z))

    def contributions(self, vector: dict[str, float]) -> dict[str, float]:
        """Per-feature share of the positive evidence, as a percentage."""
        raw = {f: self.weights.get(f, 0.0) * vector.get(f, 0.0) for f in FEATURES}
        positive = {f: v for f, v in raw.items() if v > 0}
        total = sum(positive.values())
        if total <= 0:
            return {f: 0.0 for f in FEATURES}
        return {f: round(100.0 * positive.get(f, 0.0) / total, 1) for f in FEATURES}

    def assess(self, ctx: RiskContext) -> "RiskAssessment":
        vector = ctx.to_vector()
        score = self.predict_proba(vector)
        return RiskAssessment(
            score=round(score, 4),
            level=classify(score),
            features=vector,
            contributions=self.contributions(vector),
            model_version=self.version,
        )

    # ---------------------------------------------------------------- training
    def train(self, X: np.ndarray, y: np.ndarray, epochs: int = 4000, lr: float = 0.5) -> float:
        n_samples, n_features = X.shape
        w = np.zeros(n_features)
        b = 0.0
        l2 = 1e-4

        for _ in range(epochs):
            preds = sigmoid(X @ w + b)
            error = preds - y
            grad_w = (X.T @ error) / n_samples + l2 * w
            grad_b = float(np.mean(error))
            w -= lr * grad_w
            b -= lr * grad_b

        self.weights = {f: round(float(w[i]), 5) for i, f in enumerate(FEATURES)}
        self.bias = round(b, 5)
        self.training_samples = int(n_samples)
        self.trained_at = datetime.now(timezone.utc).isoformat()
        self.version = MODEL_VERSION

        scores = sigmoid(X @ w + b)
        self.accuracy = round(float(np.mean((scores >= 0.5).astype(int) == y)), 4)
        self.auc = round(roc_auc(y, scores), 4)
        return self.accuracy

    # ------------------------------------------------------------ persistence
    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "features": FEATURES,
            "weights": self.weights,
            "bias": self.bias,
            "trained_at": self.trained_at,
            "training_samples": self.training_samples,
            "accuracy": self.accuracy,
            "auc": self.auc,
        }

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "RiskModel | None":
        path = Path(path)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        if set(data.get("features", [])) != set(FEATURES):
            return None  # feature set changed — force a retrain
        return cls(
            weights=data.get("weights", {}),
            bias=float(data.get("bias", 0.0)),
            trained_at=data.get("trained_at", ""),
            training_samples=int(data.get("training_samples", 0)),
            accuracy=float(data.get("accuracy", 0.0)),
            auc=float(data.get("auc", 0.0)),
            version=data.get("version", MODEL_VERSION),
        )


@dataclass
class RiskAssessment:
    score: float
    level: RiskLevel
    features: dict[str, float]
    contributions: dict[str, float]
    model_version: str

    @property
    def safety_score(self) -> int:
        """Inverse of risk, on the 0-100 scale shown in the app."""
        return int(round((1.0 - self.score) * 100))

    def top_factors(self, limit: int = 3) -> list[dict]:
        ranked = sorted(self.contributions.items(), key=lambda kv: kv[1], reverse=True)
        return [
            {
                "feature": name,
                "label": FEATURE_LABELS[name],
                "value": round(self.features.get(name, 0.0), 3),
                "contribution_pct": pct,
            }
            for name, pct in ranked
            if pct > 0
        ][:limit]

    def as_dict(self) -> dict:
        return {
            "score": self.score,
            "level": self.level.value,
            "safety_score": self.safety_score,
            "features": self.features,
            "contributions": self.contributions,
            "top_factors": self.top_factors(),
            "model_version": self.model_version,
        }


def classify(score: float) -> RiskLevel:
    if score >= 0.75:
        return RiskLevel.CRITICAL
    if score >= 0.50:
        return RiskLevel.HIGH
    if score >= 0.28:
        return RiskLevel.CAUTION
    return RiskLevel.SAFE


# ----------------------------------------------------------- synthetic corpus
def generate_training_data(n_samples: int = 6000, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Build a labelled corpus of tourist-situation feature vectors.

    Samples are drawn from distributions that mimic real patrol data (most
    readings are safe daytime walks; a minority are night-time, isolated or
    inside a restricted fence). Labels come from a latent hazard function plus
    Bernoulli noise, so the classifier has to generalise rather than memorise.
    """
    rng = np.random.default_rng(seed)

    zone_risk = np.clip(rng.beta(1.6, 5.0, n_samples), 0, 1)
    hours = rng.integers(0, 24, n_samples)
    night = np.array([night_factor(int(h)) for h in hours])
    isolation = np.clip(rng.beta(2.0, 4.0, n_samples), 0, 1)
    speeds = np.abs(rng.normal(4.5, 12.0, n_samples))
    speed_anom = np.array([speed_anomaly(float(s)) for s in speeds])
    inactivity = np.clip(rng.exponential(0.18, n_samples), 0, 1)
    deviation = np.clip(rng.beta(1.4, 6.0, n_samples), 0, 1)
    battery = np.clip(rng.beta(2.0, 5.0, n_samples), 0, 1) ** 2

    X = np.column_stack(
        [zone_risk, night, isolation, speed_anom, inactivity, deviation, battery]
    )

    logits = _GROUND_TRUTH_BIAS + X @ np.array([_GROUND_TRUTH[f] for f in FEATURES])
    # Interaction: being isolated at night is worse than either signal alone.
    # The linear model cannot represent it, so it stays as irreducible error.
    logits += 1.2 * night * isolation
    # Unobserved situational factors (weather, crowd density, local reporting).
    logits += rng.normal(0, 0.35, n_samples)
    # Bernoulli draw, not a hard threshold: incidents are probabilistic, and
    # sampling this way keeps the fitted model calibrated so the score can be
    # shown to users as a real likelihood rather than a saturated 0/1 verdict.
    y = (rng.random(n_samples) < sigmoid(logits)).astype(int)
    return X, y


def roc_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    """Rank-based AUC — the discrimination metric that suits a graded score."""
    pos = scores[y_true == 1]
    neg = scores[y_true == 0]
    if pos.size == 0 or neg.size == 0:
        return 0.5
    order = np.argsort(scores)
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(1, scores.size + 1)
    # Average ranks within ties so the statistic stays unbiased.
    _, inverse, counts = np.unique(scores, return_inverse=True, return_counts=True)
    tie_sums = np.bincount(inverse, weights=ranks)
    ranks = (tie_sums / counts)[inverse]
    n_pos, n_neg = pos.size, neg.size
    return float((ranks[y_true == 1].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


# ------------------------------------------------------------------- singleton
_model: RiskModel | None = None


def get_model(force_retrain: bool = False) -> RiskModel:
    """Return the process-wide model, training and persisting it on first use."""
    global _model
    if _model is not None and not force_retrain:
        return _model

    if not force_retrain:
        cached = RiskModel.load(settings.model_path)
        if cached and cached.weights:
            _model = cached
            return _model

    model = RiskModel()
    X, y = generate_training_data()
    model.train(X, y)
    try:
        model.save(settings.model_path)
    except OSError:  # read-only deployment — keep the in-memory model
        pass
    _model = model
    return _model


def reset_model_cache() -> None:
    global _model
    _model = None


def train_and_save(model_path: str | None = None) -> RiskModel:
    """CLI/entrypoint helper: retrain from scratch and write the weights out."""
    model = RiskModel()
    X, y = generate_training_data()
    model.train(X, y)
    model.save(model_path or settings.model_path)
    reset_model_cache()
    return model


if __name__ == "__main__":  # pragma: no cover - manual training entrypoint
    trained = train_and_save(os.environ.get("STS_MODEL_PATH"))
    print(json.dumps(trained.to_dict(), indent=2))
