"""Phase 6 tests: ML preprocessing, RF train/eval/save/load (isolated tmp_path), honest prototype mode, APIs & UI."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.features import MODEL_FEATURES, engineer_features
from ml.predictor import FloodPredictor, classify_probability_pct
from ml.train import inspect_dataset, train_and_evaluate


def test_feature_engineering_handles_missing_values():
    df = pd.DataFrame([
        {"rainfall_intensity": np.nan, "water_level_cm": 30.0, "flow_rate_lps": 500.0, "blockage_status": "partial", "blockage_pct": np.nan, "historical_flood_count": np.nan},
        {"rainfall_intensity": 60.0, "water_level_cm": 55.0, "flow_rate_lps": 1200.0, "blockage_status": "blocked", "blockage_pct": 85.0, "historical_flood_count": 4},
    ])
    X = engineer_features(df)
    assert list(X.columns) == MODEL_FEATURES
    assert X.iloc[0]["blockage_score"] == 0.5
    assert X.iloc[1]["blockage_score"] == 1.0
    assert X.iloc[1]["rainfall_drainage_coupling"] > X.iloc[0]["rainfall_drainage_coupling"]


def test_configurable_probability_thresholds():
    assert classify_probability_pct(0, 34, 69) == ("Low", "low")
    assert classify_probability_pct(34, 34, 69) == ("Low", "low")
    assert classify_probability_pct(35, 34, 69) == ("Medium", "moderate")
    assert classify_probability_pct(69, 34, 69) == ("Medium", "moderate")
    assert classify_probability_pct(70, 34, 69) == ("High", "high")
    assert classify_probability_pct(100, 34, 69) == ("High", "high")


def test_train_refuses_insufficient_data_without_faking_metrics(tmp_path):
    tiny = pd.DataFrame([
        {"rainfall_intensity": 10.0, "water_level_cm": 12.0, "flow_rate_lps": 300.0, "blockage_status": "clear", "flood_occurred": 0},
        {"rainfall_intensity": 70.0, "water_level_cm": 55.0, "flow_rate_lps": 1200.0, "blockage_status": "blocked", "flood_occurred": 1},
    ])
    info = inspect_dataset(tiny)
    assert info["sufficient_for_training"] is False
    result = train_and_evaluate(tiny, artifacts_dir=tmp_path)
    assert result["status"] == "insufficient_data"
    assert result["saved"] is False
    assert not list(tmp_path.glob("*.joblib"))


def test_full_sklearn_rf_train_evaluate_save_load_predict_cycle(tmp_path):
    # Strictly test-only fixture inside tmp_path (never written to production ml/artifacts/).
    rng = np.random.default_rng(7)
    n = 120
    rain = rng.uniform(0, 90, n)
    water = rng.uniform(5, 70, n)
    flow = rng.uniform(100, 1500, n)
    blockage = rng.choice(["clear", "partial", "blocked"], n)
    hist = rng.integers(0, 6, n)
    block_num = np.where(blockage == "blocked", 1.0, np.where(blockage == "partial", 0.5, 0.0))
    label = ((rain * 0.5 + water * 0.6 + block_num * 22.0 + hist * 2.5) > 58.0).astype(int)
    df = pd.DataFrame({
        "rainfall_intensity": rain,
        "water_level_cm": water,
        "flow_rate_lps": flow,
        "blockage_status": blockage,
        "blockage_pct": block_num * 80.0,
        "drainage_capacity_lps": 1200.0,
        "historical_flood_count": hist,
        "flood_occurred": label,
    })
    df.loc[0, "rainfall_intensity"] = np.nan  # Verify imputation path

    trained = train_and_evaluate(df, artifacts_dir=tmp_path, dataset_source="pytest:synthetic", version_tag="rf-test-v1")
    assert trained["status"] == "trained"
    assert trained["saved"] is True
    assert "accuracy" in trained["metadata"]["metrics"]
    assert "baseline_logistic_regression" in trained["metadata"]

    predictor = FloodPredictor(artifacts_dir=tmp_path)
    meta = predictor.get_model_info({"low_max_pct": 34, "medium_max_pct": 69})
    assert meta["is_ml_trained"] is True
    assert meta["version"] == "rf-test-v1"

    pred = predictor.predict({
        "rainfall_intensity": 80.0, "water_level_cm": 60.0, "flow_rate_lps": 1300.0,
        "blockage_status": "blocked", "blockage_pct": 85.0, "drainage_capacity_lps": 1200.0,
        "historical_flood_count": 4, "horizon_minutes": 60,
    })
    assert pred["mode"] == "ml_random_forest"
    assert pred["is_prototype"] is False
    assert 0.0 <= pred["flood_probability_pct"] <= 100.0
    assert pred["risk_label"] == "High"
    assert len(pred["contributing_factors"]) >= 3


def test_prototype_mode_never_claims_fake_accuracy(client, auth_headers):
    info = client.get("/api/v1/predictions/model-info")
    assert info.status_code == 200
    data = info.get_json()["data"]
    assert data["is_prototype"] is True
    assert data["is_ml_trained"] is False
    assert data["metrics"] is None  # Must NOT invent accuracy!

    # Interactive preview works without mutating DB
    prev = client.post(
        "/api/v1/predictions/predict",
        json={
            "location_id": 1, "rainfall_intensity": 68.0, "water_level_cm": 48.0,
            "flow_rate_lps": 1250.0, "blockage_status": "blocked", "blockage_pct": 80.0, "save": False,
        },
    )
    assert prev.status_code == 200
    pdata = prev.get_json()["data"]
    assert pdata["is_prototype"] is True
    assert pdata["saved"] is False
    assert pdata["risk_label"] in {"Low", "Medium", "High"}
    assert len(pdata["contributing_factors"]) >= 4

    # Saving via save=true enforces RBAC
    assert client.post(
        "/api/v1/predictions/predict",
        json={"location_id": 1, "rainfall_intensity": 50.0, "water_level_cm": 30.0, "flow_rate_lps": 800.0, "save": True},
    ).status_code == 401
    assert client.post(
        "/api/v1/predictions/save",
        json={"location_id": 1, "rainfall_intensity": 50.0, "water_level_cm": 30.0, "flow_rate_lps": 800.0},
        headers=auth_headers(role="viewer"),
    ).status_code == 403

    saved = client.post(
        "/api/v1/predictions/save",
        json={"location_id": 1, "rainfall_intensity": 50.0, "water_level_cm": 30.0, "flow_rate_lps": 800.0, "blockage_status": "partial"},
        headers=auth_headers(role="operator"),
    )
    assert saved.status_code == 201
    assert saved.get_json()["data"]["saved"] is True
    assert saved.get_json()["data"]["prediction_id"] is not None

    # CSV report export
    rep = client.get("/api/v1/predictions/export")
    assert rep.status_code == 200
    assert rep.mimetype == "text/csv"
    assert "flood_probability_pct,risk_label" in rep.get_data(as_text=True)


def test_prediction_page_contains_all_interactive_elements(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["username"] = "admin_ops"
        sess["full_name"] = "Admin Operator"
        sess["role"] = "admin"

    html = client.get("/predictions").get_data(as_text=True)
    for eid in (
        "mlModeBanner", "predLocation", "predRainfall", "predWaterLevel", "predFlowRate",
        "predBlockage", "runPredictionBtn", "savePredictionBtn", "exportPredictionsBtn",
        "predGaugeArc", "predProbText", "predRiskBadge", "predExplanation",
        "predFactorsChart", "predHistoryChart", "modelInfoPanel",
    ):
        assert eid in html, f"Missing {eid} on /predictions"
