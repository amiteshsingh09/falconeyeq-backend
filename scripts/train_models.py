"""
Train XGBoost + Isolation Forest on existing transaction data.
Saves models to app/ml/models/

Usage: python scripts/train_models.py

Requires at least a few hundred scored transactions in the DB.
"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

MODEL_DIR = Path(__file__).parent.parent / "app" / "ml" / "models"


async def train():
    import asyncpg
    import numpy as np
    import joblib
    from xgboost import XGBClassifier
    from sklearn.ensemble import IsolationForest
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import classification_report

    from app.config import settings
    from app.ml.features import compute_features

    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)

    print("Fetching scored transactions...")
    rows = await conn.fetch(
        """
        SELECT
            t.*,
            rs.risk_level AS scored_risk_level,
            rs.risk_flags
        FROM transactions t
        JOIN risk_scores rs ON rs.transaction_id = t.id
        WHERE t.risk_calculated_at IS NOT NULL
        LIMIT 200000
        """
    )

    if len(rows) < 100:
        print(f"Only {len(rows)} scored transactions found. Need at least 100 to train.")
        await conn.close()
        return

    print(f"Building features for {len(rows)} transactions...")
    X, y = [], []

    for row in rows:
        txn = dict(row)
        # Fetch mini history for features (last 10 txns only for speed)
        history = []
        if txn.get("sender_customer_id"):
            hist_rows = await conn.fetch(
                """
                SELECT settlement_amount, date_created, funding_source,
                       receiver_customer_id, receiver_first_name, receiver_last_name
                FROM transactions
                WHERE sender_customer_id = $1 AND id != $2
                ORDER BY date_created DESC LIMIT 10
                """,
                txn["sender_customer_id"], txn["id"],
            )
            history = [dict(h) for h in hist_rows]

        rule_hits = [
            {"rule_name": f, "severity": "HIGH"}
            for f in (txn.get("risk_flags") or [])
        ]

        try:
            feats = compute_features(txn, history, rule_hits)
            X.append(feats)
            # Label: HIGH=1, else=0
            label = 1 if txn.get("scored_risk_level") == "HIGH" else 0
            y.append(label)
        except Exception:
            pass

    await conn.close()

    X_arr = np.array(X)
    y_arr = np.array(y)

    print(f"Dataset: {len(X_arr)} samples, {y_arr.sum()} HIGH ({y_arr.mean()*100:.1f}%)")

    X_train, X_test, y_train, y_test = train_test_split(
        X_arr, y_arr, test_size=0.2, stratify=y_arr, random_state=42
    )

    # Train XGBoost
    print("Training XGBoost...")
    xgb = XGBClassifier(
        n_estimators=300,
        max_depth=6,
        learning_rate=0.05,
        scale_pos_weight=max(1, (y_arr == 0).sum() / max(1, y_arr.sum())),
        use_label_encoder=False,
        eval_metric="logloss",
        random_state=42,
    )
    xgb.fit(X_train, y_train, eval_set=[(X_test, y_test)], verbose=False)
    print(classification_report(y_test, xgb.predict(X_test)))

    # Train Isolation Forest
    print("Training Isolation Forest...")
    iso = IsolationForest(
        n_estimators=200,
        contamination=max(0.01, min(0.5, float(y_arr.mean()))),
        random_state=42,
    )
    iso.fit(X_arr)

    # Save
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(xgb, MODEL_DIR / "xgboost_v2.pkl")
    joblib.dump(iso, MODEL_DIR / "isolation_forest_v2.pkl")

    print(f"\nModels saved to {MODEL_DIR}")
    print("  xgboost_v2.pkl")
    print("  isolation_forest_v2.pkl")
    print("\nRestart the Celery worker to pick up the new models.")


if __name__ == "__main__":
    asyncio.run(train())
