"""
XGBoost + Isolation Forest model loading and inference.
Models are loaded once at worker startup and reused.
"""
import os
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

MODEL_DIR = Path(__file__).parent / "models"


@lru_cache(maxsize=1)
def _load_models():
    xgb_path = MODEL_DIR / "xgboost_v2.pkl"
    iso_path = MODEL_DIR / "isolation_forest_v2.pkl"

    xgb_model = joblib.load(xgb_path) if xgb_path.exists() else None
    iso_model = joblib.load(iso_path) if iso_path.exists() else None
    return xgb_model, iso_model


def _normalize_if(score: float) -> float:
    """Normalize Isolation Forest score from (-inf, 0] to [0, 1]."""
    # IF scores are negative; more negative = more anomalous
    # Map [-0.5, 0] → [1, 0]
    clamped = max(-0.5, min(0.0, score))
    return 1.0 - (clamped / -0.5)


def score_features(features: list[float]) -> tuple[float, float, float]:
    """
    Returns (risk_score 0-100, xgb_score 0-1, if_score raw).
    Falls back to rule-based scoring if models not loaded.
    """
    xgb_model, iso_model = _load_models()
    feat_arr = np.array([features])

    if xgb_model is None or iso_model is None:
        # Fallback: use rule hit count and z-score
        rule_hits = features[4]  # F5
        zscore = abs(features[6])  # F7
        raw = min(1.0, (rule_hits * 0.15) + (zscore * 0.05))
        return round(raw * 100, 2), raw, -0.1

    xgb_prob = float(xgb_model.predict_proba(feat_arr)[0][1])
    if_score = float(iso_model.score_samples(feat_arr)[0])
    if_norm = _normalize_if(if_score)

    # Ensemble: 70% XGBoost + 30% Isolation Forest
    risk_score = round((xgb_prob * 0.70 + if_norm * 0.30) * 100, 2)
    return risk_score, xgb_prob, if_score
