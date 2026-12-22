"""Shared preprocessing and feature engineering contract for training and inference."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

BLOCKAGE_MAP: dict[str, float] = {
    "clear": 0.0,
    "partial": 0.5,
    "blocked": 1.0,
}

RAW_INPUT_COLUMNS: tuple[str, ...] = (
    "rainfall_intensity",
    "water_level_cm",
    "flow_rate_lps",
    "blockage_status",
    "blockage_pct",
    "drainage_capacity_lps",
    "historical_flood_count",
)

MODEL_FEATURES: list[str] = [
    "rainfall_intensity",
    "water_level_cm",
    "flow_rate_lps",
    "blockage_score",
    "blockage_pct",
    "historical_flood_count",
    "utilization_ratio",
    "rainfall_drainage_coupling",
    "depth_flow_ratio",
    "historical_risk_prior",
]

FEATURE_LABELS: dict[str, str] = {
    "rainfall_intensity": "Rainfall Intensity (mm/h)",
    "water_level_cm": "Drainage Water Level (cm)",
    "flow_rate_lps": "Drainage Flow Rate (L/s)",
    "blockage_score": "Blockage Status",
    "blockage_pct": "Blockage Percentage (%)",
    "historical_flood_count": "Historical Flood Events",
    "utilization_ratio": "Drainage Capacity Utilization",
    "rainfall_drainage_coupling": "Rainfall-Drainage Coupling Index",
    "depth_flow_ratio": "Depth-to-Flow Surcharge Ratio",
    "historical_risk_prior": "Historical Flood Prior (log)",
}


def encode_blockage_status(value: Any, blockage_pct: float | None = None) -> float:
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in BLOCKAGE_MAP:
            return BLOCKAGE_MAP[norm]
    if blockage_pct is not None:
        if blockage_pct >= 70.0:
            return 1.0
        if blockage_pct >= 30.0:
            return 0.5
    return 0.0


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Clean missing values and construct coupled hydraulic/rainfall ML features."""
    work = df.copy()

    # Coerce numeric columns cleanly (missing/invalid -> NaN handled below)
    for col, fallback in (
        ("rainfall_intensity", np.nan),
        ("water_level_cm", np.nan),
        ("flow_rate_lps", np.nan),
        ("blockage_pct", 0.0),
        ("drainage_capacity_lps", 1000.0),
        ("historical_flood_count", 0.0),
    ):
        if col not in work.columns:
            work[col] = fallback
        work[col] = pd.to_numeric(work[col], errors="coerce")

    work["rainfall_intensity"] = work["rainfall_intensity"].clip(lower=0.0)
    work["water_level_cm"] = work["water_level_cm"].clip(lower=0.0)
    work["flow_rate_lps"] = work["flow_rate_lps"].clip(lower=0.0)
    work["blockage_pct"] = work["blockage_pct"].fillna(0.0).clip(lower=0.0, upper=100.0)
    work["drainage_capacity_lps"] = work["drainage_capacity_lps"].fillna(1000.0).clip(lower=1.0)
    work["historical_flood_count"] = work["historical_flood_count"].fillna(0.0).clip(lower=0.0)

    if "blockage_status" not in work.columns:
        work["blockage_status"] = "clear"

    work["blockage_score"] = [
        encode_blockage_status(status, float(pct) if pd.notna(pct) else None)
        for status, pct in zip(work["blockage_status"], work["blockage_pct"])
    ]

    # Engineered domain features (using np.maximum to prevent division by zero)
    rain_norm = work["rainfall_intensity"].fillna(0.0) / 50.0
    util = work["flow_rate_lps"].fillna(0.0) / np.maximum(work["drainage_capacity_lps"], 1.0)
    work["utilization_ratio"] = util.clip(lower=0.0, upper=3.0)
    work["rainfall_drainage_coupling"] = rain_norm * (
        0.4 + 0.6 * work["utilization_ratio"].clip(upper=1.5) + 0.5 * work["blockage_score"]
    )
    work["depth_flow_ratio"] = work["water_level_cm"].fillna(0.0) / np.maximum(
        work["flow_rate_lps"].fillna(0.0) / 100.0, 0.5
    )
    work["historical_risk_prior"] = np.log1p(work["historical_flood_count"])

    return work[MODEL_FEATURES]


def build_single_feature_frame(payload: dict[str, Any]) -> pd.DataFrame:
    row = {
        "rainfall_intensity": payload.get("rainfall_intensity"),
        "water_level_cm": payload.get("water_level_cm"),
        "flow_rate_lps": payload.get("flow_rate_lps"),
        "blockage_status": payload.get("blockage_status", "clear"),
        "blockage_pct": payload.get("blockage_pct"),
        "drainage_capacity_lps": payload.get("drainage_capacity_lps", 1000.0),
        "historical_flood_count": payload.get("historical_flood_count", 0),
    }
    return engineer_features(pd.DataFrame([row]))
