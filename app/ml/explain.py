"""
SHAP TreeExplainer — generates top reasons per transaction.
"""
from functools import lru_cache

import numpy as np

FEATURE_NAMES = [
    "log_amount", "hour_of_day", "is_cross_border", "is_fatf_receiver",
    "rule_hit_count", "has_critical_rule", "z_score", "txn_count_24h",
    "txn_count_1h", "volume_7d", "avg_amount_hist", "is_sanctioned",
    "is_cash", "is_pep", "amount_ratio_to_avg",
]


@lru_cache(maxsize=1)
def _load_explainer():
    try:
        import shap
        from app.ml.predict import _load_models
        xgb_model, _ = _load_models()
        if xgb_model is None:
            return None
        return shap.TreeExplainer(xgb_model)
    except Exception:
        return None


def generate_shap(features: list[float], xgb_model=None) -> dict:
    """Return SHAP breakdown dict suitable for JSONB storage."""
    explainer = _load_explainer()
    if explainer is None:
        return _rule_based_explanation(features)

    try:
        import shap
        feat_arr = np.array([features])
        shap_values = explainer.shap_values(feat_arr)

        if isinstance(shap_values, list):
            vals = shap_values[1][0]
        else:
            vals = shap_values[0]

        top_idx = sorted(range(len(vals)), key=lambda i: abs(vals[i]), reverse=True)[:5]
        top_reasons = [
            {
                "feature": FEATURE_NAMES[i],
                "impact": round(float(vals[i]), 4),
                "value": round(float(features[i]), 4),
            }
            for i in top_idx
        ]

        return {
            "top_reasons": top_reasons,
            "base_value": round(float(explainer.expected_value if isinstance(explainer.expected_value, float) else explainer.expected_value[1]), 4),
            "output_value": round(float(sum(vals)), 4),
        }
    except Exception:
        return _rule_based_explanation(features)


def _rule_based_explanation(features: list[float]) -> dict:
    """Fallback explanation when SHAP is unavailable."""
    top_reasons = []
    pairs = sorted(zip(FEATURE_NAMES, features), key=lambda x: abs(x[1]), reverse=True)[:5]
    for name, val in pairs:
        top_reasons.append({"feature": name, "impact": round(val * 0.1, 4), "value": round(val, 4)})
    return {"top_reasons": top_reasons, "base_value": 0.0, "output_value": 0.0}
