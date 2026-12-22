"""Reproducible Scikit-learn training, evaluation, and versioned artifact management.

Usage:
    python -m ml.train --csv path/to/labeled_flood_data.csv
    python -m ml.train --from-mysql

Refuses to fabricate metrics or save an unreliable model when labeled data is insufficient.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ml.features import MODEL_FEATURES, engineer_features

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
MANIFEST_PATH = ARTIFACTS_DIR / "active_model.json"

MIN_TRAINING_SAMPLES = 40
MIN_SAMPLES_PER_CLASS = 8
REQUIRED_TARGET = "flood_occurred"


def inspect_dataset(df: pd.DataFrame) -> dict[str, Any]:
    """Summarize row count, missing values, columns, and class balance."""
    summary: dict[str, Any] = {
        "row_count": int(len(df)),
        "columns": list(df.columns),
        "missing_values": {col: int(df[col].isna().sum()) for col in df.columns},
        "has_target": REQUIRED_TARGET in df.columns,
        "class_distribution": {},
        "sufficient_for_training": False,
        "issues": [],
    }
    if REQUIRED_TARGET not in df.columns:
        summary["issues"].append(f"Missing required binary label column '{REQUIRED_TARGET}' (0 or 1).")
        return summary

    labels = pd.to_numeric(df[REQUIRED_TARGET], errors="coerce").dropna().astype(int)
    valid_labels = labels[labels.isin([0, 1])]
    counts = valid_labels.value_counts().sort_index().to_dict()
    summary["class_distribution"] = {str(k): int(v) for k, v in counts.items()}

    if len(valid_labels) < MIN_TRAINING_SAMPLES:
        summary["issues"].append(
            f"Need at least {MIN_TRAINING_SAMPLES} labeled rows (found {len(valid_labels)})."
        )
    if len(counts) < 2:
        summary["issues"].append("Training requires both classes (0 = no flood, 1 = flood).")
    else:
        min_cls = min(counts.values())
        if min_cls < MIN_SAMPLES_PER_CLASS:
            summary["issues"].append(
                f"Minority class needs at least {MIN_SAMPLES_PER_CLASS} rows (found {min_cls})."
            )

    summary["sufficient_for_training"] = len(summary["issues"]) == 0
    return summary


def train_and_evaluate(
    df: pd.DataFrame,
    artifacts_dir: Path | None = None,
    dataset_source: str = "unspecified",
    version_tag: str | None = None,
    activate: bool = True,
    random_state: int = 42,
) -> dict[str, Any]:
    """Train RandomForestClassifier (+ LogisticRegression baseline), evaluate honestly, and save artifact."""
    target_dir = Path(artifacts_dir) if artifacts_dir is not None else ARTIFACTS_DIR
    report = inspect_dataset(df)
    if not report["sufficient_for_training"]:
        return {
            "status": "insufficient_data",
            "mode": "prototype",
            "saved": False,
            "dataset_inspection": report,
            "message": "Insufficient labeled training data; continuing in transparent prototype mode.",
        }

    clean = df.copy()
    clean[REQUIRED_TARGET] = pd.to_numeric(clean[REQUIRED_TARGET], errors="coerce")
    clean = clean.dropna(subset=[REQUIRED_TARGET])
    clean = clean[clean[REQUIRED_TARGET].isin([0, 1])].drop_duplicates()

    # Re-verify post-cleaning sufficiency
    report_clean = inspect_dataset(clean)
    if not report_clean["sufficient_for_training"]:
        return {
            "status": "insufficient_data",
            "mode": "prototype",
            "saved": False,
            "dataset_inspection": report_clean,
            "message": "Insufficient valid rows after deduplication/cleaning.",
        }

    X = engineer_features(clean)
    y = clean[REQUIRED_TARGET].astype(int).to_numpy()

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=random_state, stratify=y
    )

    rf_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            (
                "model",
                RandomForestClassifier(
                    n_estimators=200,
                    max_depth=10,
                    min_samples_leaf=2,
                    class_weight="balanced",
                    random_state=random_state,
                ),
            ),
        ]
    )
    lr_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=random_state)),
        ]
    )

    def _eval(pipe: Pipeline) -> dict[str, Any]:
        pipe.fit(X_train, y_train)
        preds = pipe.predict(X_test)
        proba = pipe.predict_proba(X_test)[:, 1]
        roc_auc = float(roc_auc_score(y_test, proba)) if len(np.unique(y_test)) == 2 else None
        return {
            "accuracy": round(float(accuracy_score(y_test, preds)), 4),
            "precision": round(float(precision_score(y_test, preds, zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, preds, zero_division=0)), 4),
            "f1": round(float(f1_score(y_test, preds, zero_division=0)), 4),
            "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
            "confusion_matrix": confusion_matrix(y_test, preds, labels=[0, 1]).tolist(),
        }

    rf_metrics = _eval(rf_pipeline)
    lr_metrics = _eval(lr_pipeline)

    rf_est: RandomForestClassifier = rf_pipeline.named_steps["model"]
    importances = {
        feat: round(float(imp), 4)
        for feat, imp in sorted(
            zip(MODEL_FEATURES, rf_est.feature_importances_),
            key=lambda pair: pair[1],
            reverse=True,
        )
    }

    now = datetime.now(timezone.utc)
    version = version_tag or f"rf-{now.strftime('%Y%m%d-%H%M%S')}"
    target_dir.mkdir(parents=True, exist_ok=True)
    model_path = target_dir / f"{version}.joblib"
    meta_path = target_dir / f"{version}.json"

    metadata: dict[str, Any] = {
        "version": version,
        "algorithm": "RandomForestClassifier",
        "trained_at": now.isoformat(),
        "dataset_source": dataset_source,
        "is_prototype": False,
        "features": MODEL_FEATURES,
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "class_distribution": report_clean["class_distribution"],
        "metrics": rf_metrics,
        "baseline_logistic_regression": lr_metrics,
        "feature_importances": importances,
        "model_file": model_path.name,
        "warnings": [
            "Evaluate metrics on independent seasonal holdout events before operational deployment."
        ],
    }

    joblib.dump(rf_pipeline, model_path)
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    if activate:
        (target_dir / "active_model.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return {
        "status": "trained",
        "mode": "ml_random_forest",
        "saved": True,
        "model_path": str(model_path),
        "metadata_path": str(meta_path),
        "metadata": metadata,
    }


def load_mysql_training_frame() -> pd.DataFrame:
    """Query paired rainfall/drainage/location/history observations from urban_flood_db."""
    from app import create_app

    flask_app = create_app()
    db = flask_app.extensions["db_manager"]
    sql = """
        SELECT
            l.id AS location_id,
            l.drainage_capacity_lps,
            r.rainfall_mm_hr AS rainfall_intensity,
            d.water_level_cm,
            d.flow_rate_lps,
            d.blockage_pct,
            d.blockage_status,
            (SELECT COUNT(*) FROM flood_history fh WHERE fh.location_id = l.id AND fh.event_date <= DATE(d.recorded_at)) AS historical_flood_count,
            CASE
                WHEN EXISTS (
                    SELECT 1 FROM flood_history fh2
                    WHERE fh2.location_id = l.id AND fh2.event_date = DATE(d.recorded_at)
                ) THEN 1
                ELSE 0
            END AS flood_occurred
        FROM drainage_data d
        JOIN locations l ON l.id = d.location_id
        LEFT JOIN rainfall_data r
            ON r.location_id = d.location_id
            AND ABS(TIMESTAMPDIFF(MINUTE, r.recorded_at, d.recorded_at)) <= 60
        ORDER BY d.recorded_at ASC
    """
    with db.cursor(dictionary=True) as cur:
        cur.execute(sql)
        rows = cur.fetchall()
    return pd.DataFrame(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Train versioned flood prediction ML model.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--csv", type=str, help="Path to labeled CSV containing flood_occurred column.")
    group.add_argument("--from-mysql", action="store_true", help="Load paired records from urban_flood_db.")
    parser.add_argument("--version", type=str, default=None, help="Optional version tag.")
    args = parser.parse_args()

    if args.csv:
        path = Path(args.csv)
        if not path.exists():
            print(f"ERROR: CSV file not found: {path}", file=sys.stderr)
            return 1
        df = pd.read_csv(path)
        source = f"csv:{path.name}"
    else:
        try:
            df = load_mysql_training_frame()
        except Exception as exc:
            print(f"ERROR: Could not load MySQL training data: {exc}", file=sys.stderr)
            return 1
        source = "mysql:urban_flood_db"

    result = train_and_evaluate(df, dataset_source=source, version_tag=args.version)
    print(json.dumps(result, indent=2))
    return 0 if result["saved"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
