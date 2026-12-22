"""Repository for the flood_predictions table."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from database.base_repository import BaseRepository

PREDICTION_SELECT = """
    p.id, p.location_id, l.code AS location_code, l.name AS location_name,
    p.rainfall_data_id, p.drainage_data_id, p.horizon_minutes,
    p.runoff_index, p.coupling_score, p.predicted_water_depth_cm,
    p.overflow_probability, p.risk_level, p.model_version,
    p.confidence_score, p.features_json, p.predicted_for, p.created_by, p.created_at
"""


class PredictionRepository(BaseRepository):
    def get_by_id(self, prediction_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {PREDICTION_SELECT} FROM flood_predictions p "
            "JOIN locations l ON l.id = p.location_id WHERE p.id = %s",
            (prediction_id,),
            cursor=cursor,
        )

    def get_latest_for_location(self, location_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {PREDICTION_SELECT} FROM flood_predictions p "
            "JOIN locations l ON l.id = p.location_id "
            "WHERE p.location_id = %s ORDER BY p.created_at DESC, p.id DESC LIMIT 1",
            (location_id,),
            cursor=cursor,
        )

    def get_latest_per_location(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT * FROM (
                SELECT p.id, p.location_id, l.code AS location_code, l.name AS location_name,
                       p.rainfall_data_id, p.drainage_data_id, p.horizon_minutes,
                       p.runoff_index, p.coupling_score, p.predicted_water_depth_cm,
                       p.overflow_probability, p.risk_level, p.model_version,
                       p.confidence_score, p.features_json, p.predicted_for, p.created_at,
                       ROW_NUMBER() OVER (PARTITION BY p.location_id ORDER BY p.created_at DESC, p.id DESC) AS rn
                FROM flood_predictions p
                JOIN locations l ON l.id = p.location_id
                WHERE l.is_active = 1
            ) ranked
            WHERE ranked.rn = 1
            ORDER BY ranked.overflow_probability DESC, ranked.location_code ASC
            """
        )

    def list_predictions(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        risk_level: str | None = None,
        model_version: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        where: list[str] = []
        params: list[Any] = []
        if location_id is not None:
            where.append("p.location_id = %s")
            params.append(location_id)
        if risk_level:
            where.append("p.risk_level = %s")
            params.append(risk_level)
        if model_version:
            where.append("p.model_version = %s")
            params.append(model_version)
        if start:
            where.append("p.predicted_for >= %s")
            params.append(start)
        if end:
            where.append("p.predicted_for <= %s")
            params.append(end)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        return self.paginate(
            f"SELECT COUNT(*) FROM flood_predictions p {where_sql}",
            f"SELECT {PREDICTION_SELECT} FROM flood_predictions p "
            f"JOIN locations l ON l.id = p.location_id {where_sql} "
            "ORDER BY p.created_at DESC, p.id DESC",
            params,
            page,
            per_page,
        )

    def get_historical_flood_count(self, location_id: int, cursor: Any | None = None) -> int:
        return int(
            self.fetch_scalar(
                "SELECT COUNT(*) FROM flood_history WHERE location_id = %s",
                (location_id,),
                cursor=cursor,
            )
            or 0
        )

    def list_for_export(
        self,
        location_id: int | None = None,
        risk_level: str | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if location_id is not None:
            where.append("p.location_id = %s")
            params.append(location_id)
        if risk_level:
            where.append("p.risk_level = %s")
            params.append(risk_level)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        return self.fetch_all(
            f"SELECT {PREDICTION_SELECT} FROM flood_predictions p "
            f"JOIN locations l ON l.id = p.location_id {where_sql} "
            "ORDER BY p.created_at DESC, p.id DESC LIMIT %s",
            (*params, limit),
        )

    def create(self, payload: dict[str, Any], created_by: int | None, cursor: Any | None = None) -> int:
        features = payload.get("features_json")
        features_serialized = json.dumps(features) if isinstance(features, (dict, list)) else features
        return self.insert(
            """
            INSERT INTO flood_predictions (
                location_id, rainfall_data_id, drainage_data_id, horizon_minutes,
                runoff_index, coupling_score, predicted_water_depth_cm,
                overflow_probability, risk_level, model_version, confidence_score,
                features_json, predicted_for, created_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload["location_id"],
                payload.get("rainfall_data_id"),
                payload.get("drainage_data_id"),
                payload["horizon_minutes"],
                payload["runoff_index"],
                payload["coupling_score"],
                payload["predicted_water_depth_cm"],
                payload["overflow_probability"],
                payload["risk_level"],
                payload["model_version"],
                payload.get("confidence_score"),
                features_serialized,
                payload["predicted_for"],
                created_by,
            ),
            cursor=cursor,
        )
