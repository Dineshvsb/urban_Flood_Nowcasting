# ML Model Training Guide

## Current Status

No labeled dataset currently exists in the repository and `.env` is unconfigured, so `ml/artifacts/` intentionally has **no** active `.joblib` artifact. The system runs transparently in **`prototype-coupling-v1`** mode (`is_prototype: true`, `metrics: null`).

## Input Features

Defined identically for training and inference in `ml/features.py`:
- Raw inputs: `rainfall_intensity`, `water_level_cm`, `flow_rate_lps`, `blockage_status` (`clear`/`partial`/`blocked`), `blockage_pct`, `drainage_capacity_lps`, `historical_flood_count`
- Engineered features: `blockage_score`, `utilization_ratio`, `rainfall_drainage_coupling`, `depth_flow_ratio`, `historical_risk_prior`

## Required Dataset Schema (CSV)

Must contain binary target column **`flood_occurred`** (`0` = no flood, `1` = flood event):
- Minimum **40** valid deduplicated labeled rows
- Minimum **8** rows in the minority class (required for stratified train/test splitting)

## Running Training

From a labeled CSV:

```powershell
python -m ml.train --csv data\labeled_flood_events.csv --version rf-coimbatore-v1
```

From paired MySQL telemetry + `flood_history` records (once `.env` is configured):

```powershell
python -m ml.train --from-mysql
```

## What `ml/train.py` Produces

1. Cleans, deduplicates, coerces types, and engineers coupling features.
2. Performs a stratified 75/25 train/test split.
3. Fits `Pipeline(SimpleImputer(median) + RandomForestClassifier(n_estimators=200, class_weight='balanced'))`.
4. Fits a `LogisticRegression` baseline on the identical split for honest comparison.
5. Records real `accuracy`, `precision`, `recall`, `f1`, `roc_auc`, `confusion_matrix`, and `feature_importances`.
6. Saves versioned `<version>.joblib`, `<version>.json`, and activates `active_model.json` in `ml/artifacts/`.
7. Reloading `/api/v1/predictions/model-info` automatically switches from prototype mode to the trained model.

## Validation Note

Evaluate on independent seasonal holdout storms before using risk bands (`0–34` Low, `35–69` Medium, `70–100` High) for operational emergency decisions. Thresholds can be tuned in **Admin → Thresholds** (`ml_low_max_pct`, `ml_medium_max_pct`).
