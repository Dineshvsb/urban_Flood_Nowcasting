"""Model loader and transparent prediction engine (trained RF artifact or honest prototype mode)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from ml.features import FEATURE_LABELS, MODEL_FEATURES, build_single_feature_frame, encode_blockage_status

logger = logging.getLogger(__name__)

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"


def classify_probability_pct(
    prob_pct: float,
    low_max_pct: int = 34,
    medium_max_pct: int = 69,
) -> tuple[str, str]:
    """Return (ui_label, db_risk_level) using configurable prototype thresholds."""
    if prob_pct <= low_max_pct:
        return "Low", "low"
    if prob_pct <= medium_max_pct:
        return "Medium", "moderate"
    return "High", "high"


class FloodPredictor:
    """Loads active versioned RandomForest artifact; transparently falls back to prototype scoring."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        self.artifacts_dir = Path(artifacts_dir) if artifacts_dir is not None else ARTIFACTS_DIR
        self._model = None
        self._metadata: dict[str, Any] | None = None

    def _manifest_path(self) -> Path:
        return self.artifacts_dir / "active_model.json"

    def list_versions(self) -> list[dict[str, Any]]:
        if not self.artifacts_dir.exists():
            return []
        versions: list[dict[str, Any]] = []
        for meta_file in sorted(self.artifacts_dir.glob("*.json"), reverse=True):
            if meta_file.name == "active_model.json":
                continue
            try:
                versions.append(json.loads(meta_file.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return versions

    def load_active(self, force_prototype: bool = False) -> tuple[Any | None, dict[str, Any] | None]:
        if force_prototype:
            return None, None
        manifest = self._manifest_path()
        if not manifest.exists():
            self._model = None
            self._metadata = None
            return None, None
        try:
            meta = json.loads(manifest.read_text(encoding="utf-8"))
            model_file = self.artifacts_dir / str(meta["model_file"])
            if not model_file.exists():
                return None, None
            if self._metadata is None or self._metadata.get("version") != meta.get("version"):
                self._model = joblib.load(model_file)
                self._metadata = meta
            return self._model, self._metadata
        except Exception as exc:
            logger.warning("Failed to load active ML artifact; using prototype mode: %s", exc)
            return None, None

    def get_model_info(self, thresholds: dict[str, int], force_prototype: bool = False) -> dict[str, Any]:
        model, meta = self.load_active(force_prototype=force_prototype)
        versions = self.list_versions()
        if model is not None and meta is not None:
            return {
                "mode": "ml_random_forest",
                "is_prototype": False,
                "is_ml_trained": True,
                "version": meta["version"],
                "algorithm": meta.get("algorithm", "RandomForestClassifier"),
                "trained_at": meta.get("trained_at"),
                "dataset_source": meta.get("dataset_source"),
                "metrics": meta.get("metrics"),
                "baseline_metrics": meta.get("baseline_logistic_regression"),
                "feature_importances": meta.get("feature_importances"),
                "warnings": meta.get("warnings", []),
                "thresholds": thresholds,
                "available_versions": [v.get("version") for v in versions],
            }
        return {
            "mode": "prototype_rule_baseline",
            "is_prototype": True,
            "is_ml_trained": False,
            "version": "prototype-coupling-v1",
            "algorithm": "Deterministic Rainfall-Drainage Coupling Prototype (Untrained)",
            "trained_at": None,
            "dataset_source": None,
            "metrics": None,  # Never fabricate accuracy for an untrained model.
            "baseline_metrics": None,
            "feature_importances": None,
            "warnings": [
                "PROTOTYPE MODE: No validated labeled training dataset was found in ml/artifacts/.",
                "Displayed probabilities are computed from a physical rainfall-drainage coupling formula, NOT a trained ML classifier.",
                "Run `python -m ml.train --csv <labeled_dataset.csv>` or `--from-mysql` once sufficient labeled flood records exist.",
            ],
            "thresholds": thresholds,
            "available_versions": [v.get("version") for v in versions],
        }

    def predict(
        self,
        inputs: dict[str, Any],
        low_max_pct: int = 34,
        medium_max_pct: int = 69,
        force_prototype: bool = False,
    ) -> dict[str, Any]:
        """Score a single observation using trained RF model if available, else transparent prototype."""
        frame = build_single_feature_frame(inputs)
        rain = float(inputs.get("rainfall_intensity") or 0.0)
        water = float(inputs.get("water_level_cm") or 0.0)
        flow = float(inputs.get("flow_rate_lps") or 0.0)
        cap = max(1.0, float(inputs.get("drainage_capacity_lps") or 1000.0))
        block_pct = float(inputs.get("blockage_pct")) if inputs.get("blockage_pct") is not None else None
        block_score = encode_blockage_status(inputs.get("blockage_status", "clear"), block_pct)
        hist_count = float(inputs.get("historical_flood_count") or 0.0)
        crit_level = max(1.0, float(inputs.get("critical_water_level_cm") or 60.0))
        horizon = int(inputs.get("horizon_minutes") or 60)

        model, meta = self.load_active(force_prototype=force_prototype)
        now_iso = datetime.now(timezone.utc).isoformat()

        if model is not None and meta is not None:
            prob_01 = float(np.clip(model.predict_proba(frame)[0][1], 0.0, 1.0))
            prob_pct = round(prob_01 * 100.0, 1)
            est = model.named_steps.get("model")
            importances = getattr(est, "feature_importances_", None)
            if importances is not None:
                weights = importances
            else:
                weights = np.ones(len(MODEL_FEATURES)) / len(MODEL_FEATURES)
            total_w = float(np.sum(weights)) or 1.0
            factors = [
                {
                    "feature": feat,
                    "label": FEATURE_LABELS.get(feat, feat),
                    "contribution_pct": round((float(w) / total_w) * 100.0, 1),
                    "value": round(float(frame.iloc[0][feat]), 3),
                    "direction": "increases_risk" if float(frame.iloc[0][feat]) > 0 else "neutral",
                }
                for feat, w in sorted(zip(MODEL_FEATURES, weights), key=lambda p: p[1], reverse=True)[:6]
            ]
            mode = "ml_random_forest"
            is_prototype = False
            version = str(meta["version"])
            limitations = meta.get("warnings", [])
        else:
            # Transparent physical prototype baseline (strictly labeled untrained)
            util = min(1.5, flow / cap)
            rain_stress = min(1.0, rain / 65.0)
            depth_stress = min(1.0, water / crit_level)
            flow_stress = min(1.0, util)
            block_stress = min(1.0, max(block_score, (block_pct or 0.0) / 100.0))
            hist_stress = min(1.0, float(np.log1p(hist_count)) / 3.0)

            components = [
                ("rainfall_intensity", "Rainfall Intensity (mm/h)", 0.34 * rain_stress, f"{rain:.1f} mm/h"),
                ("water_level_cm", "Drainage Water Level (cm)", 0.24 * depth_stress, f"{water:.1f} cm"),
                ("flow_rate_lps", "Flow vs Capacity Load", 0.16 * flow_stress, f"{flow:.0f} / {cap:.0f} L/s"),
                ("blockage_status", "Drainage Blockage", 0.18 * block_stress, str(inputs.get("blockage_status", "clear"))),
                ("historical_flood_count", "Historical Flood Events", 0.08 * hist_stress, f"{int(hist_count)} event(s)"),
            ]
            base_score = sum(c[2] for c in components)
            interaction = 0.14 * rain_stress * max(flow_stress, block_stress)
            horizon_adj = 0.90 + 0.10 * min(horizon / 60.0, 2.0)
            prob_01 = float(np.clip((base_score + interaction) * horizon_adj, 0.0, 1.0))
            prob_pct = round(prob_01 * 100.0, 1)

            comp_sum = sum(c[2] for c in components) or 1.0
            factors = [
                {
                    "feature": feat,
                    "label": label,
                    "contribution_pct": round((val / comp_sum) * 100.0, 1),
                    "value": display,
                    "direction": "increases_risk" if val > 0.04 else "neutral",
                }
                for feat, label, val, display in sorted(components, key=lambda x: x[2], reverse=True)
            ]
            mode = "prototype_rule_baseline"
            is_prototype = True
            version = "prototype-coupling-v1"
            limitations = [
                "Prototype mode: calculated via rainfall-drainage coupling heuristics because no validated labeled dataset is loaded.",
                "Thresholds (0-34 Low, 35-69 Medium, 70-100 High) are configurable and must be validated before operational use.",
            ]

        risk_label, db_risk_level = classify_probability_pct(prob_pct, low_max_pct, medium_max_pct)
        top_drivers = ", ".join(f"{f['label']} ({f['contribution_pct']}%)" for f in factors[:3])
        explanation = (
            f"Predicted {prob_pct:.1f}% flood probability ({risk_label} risk over {horizon} min). "
            f"Primary contributing factors: {top_drivers}."
        )
        if is_prototype:
            explanation += " Computed in prototype baseline mode (untrained)."

        predicted_depth = round(max(0.0, water + rain * 0.42 * (0.55 + 0.75 * block_score) * (horizon / 60.0)), 2)

        return {
            "flood_probability_pct": prob_pct,
            "overflow_probability": round(prob_01, 4),
            "risk_label": risk_label,
            "risk_level": db_risk_level,
            "runoff_index": round(float(frame.iloc[0]["rainfall_drainage_coupling"]), 4),
            "coupling_score": round(prob_01, 4),
            "predicted_water_depth_cm": predicted_depth,
            "horizon_minutes": horizon,
            "model_version": version,
            "mode": mode,
            "is_prototype": is_prototype,
            "timestamp": now_iso,
            "thresholds": {"low_max_pct": low_max_pct, "medium_max_pct": medium_max_pct},
            "explanation": explanation,
            "limitations": limitations,
            "contributing_factors": factors,
            "features_json": {
                col: round(float(frame.iloc[0][col]), 4) for col in MODEL_FEATURES
            },
        }
