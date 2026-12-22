"""Repository for flood_alerts and alert_notifications tables."""

from __future__ import annotations

from typing import Any

from database.base_repository import BaseRepository

ALERT_SELECT = """
    a.id, a.location_id, l.code AS location_code, l.name AS location_name,
    a.prediction_id, a.rainfall_data_id, a.drainage_data_id, a.alert_type,
    a.severity, a.title, a.message, a.trigger_reason, a.status,
    a.triggered_at, a.acknowledged_by, a.acknowledged_at,
    a.resolved_by, a.resolved_at, a.resolution_note, a.created_at, a.updated_at
"""

ALERT_SORT_MAP = {
    "triggered_at": "a.triggered_at",
    "severity": "FIELD(a.severity, 'advisory', 'watch', 'warning', 'emergency')",
    "status": "a.status",
    "alert_type": "a.alert_type",
    "location_code": "l.code",
}


class AlertRepository(BaseRepository):
    @staticmethod
    def _build_filters(
        status: str | None = None,
        severity: str | None = None,
        alert_type: str | None = None,
        location_id: int | None = None,
        search: str | None = None,
    ) -> tuple[str, list[Any]]:
        where: list[str] = []
        params: list[Any] = []
        if status == "unresolved":
            where.append("a.status IN ('active', 'acknowledged')")
        elif status:
            where.append("a.status = %s")
            params.append(status)
        if severity:
            where.append("a.severity = %s")
            params.append(severity)
        if alert_type:
            where.append("a.alert_type = %s")
            params.append(alert_type)
        if location_id is not None:
            where.append("a.location_id = %s")
            params.append(location_id)
        if search:
            like = f"%{search}%"
            where.append(
                "(a.title LIKE %s OR a.message LIKE %s OR COALESCE(a.trigger_reason, '') LIKE %s "
                "OR l.code LIKE %s OR l.name LIKE %s OR a.alert_type LIKE %s)"
            )
            params.extend([like, like, like, like, like, like])
        return (f"WHERE {' AND '.join(where)}" if where else ""), params

    def get_by_id(self, alert_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {ALERT_SELECT} FROM flood_alerts a "
            "JOIN locations l ON l.id = a.location_id WHERE a.id = %s",
            (alert_id,),
            cursor=cursor,
        )

    def get_notifications(self, alert_id: int, cursor: Any | None = None) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT id, alert_id, recipient_user_id, channel, target,
                   delivery_status, is_read, read_at, error_message, sent_at, created_at
            FROM alert_notifications
            WHERE alert_id = %s
            ORDER BY created_at DESC, id DESC
            """,
            (alert_id,),
            cursor=cursor,
        )

    def list_notifications_feed(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT n.id, n.alert_id, n.channel, n.delivery_status, n.is_read, n.read_at,
                   n.sent_at, n.created_at,
                   a.title, a.severity, a.alert_type, a.status AS alert_status,
                   l.code AS location_code, l.name AS location_name
            FROM alert_notifications n
            JOIN flood_alerts a ON a.id = n.alert_id
            JOIN locations l ON l.id = a.location_id
            WHERE n.channel = 'dashboard'
            ORDER BY n.is_read ASC, n.created_at DESC, n.id DESC
            LIMIT %s
            """,
            (limit,),
        )

    def count_unread_notifications(self) -> int:
        return int(
            self.fetch_scalar(
                "SELECT COUNT(*) FROM alert_notifications WHERE channel = 'dashboard' AND is_read = 0"
            )
            or 0
        )

    def mark_notification_read(self, notification_id: int, cursor: Any | None = None) -> int:
        return self.execute(
            """
            UPDATE alert_notifications
            SET is_read = 1, read_at = UTC_TIMESTAMP(), delivery_status = 'read'
            WHERE id = %s AND is_read = 0
            """,
            (notification_id,),
            cursor=cursor,
        )

    def mark_all_notifications_read(self, cursor: Any | None = None) -> int:
        return self.execute(
            """
            UPDATE alert_notifications
            SET is_read = 1, read_at = UTC_TIMESTAMP(), delivery_status = 'read'
            WHERE channel = 'dashboard' AND is_read = 0
            """,
            (),
            cursor=cursor,
        )

    def find_unresolved_by_type(
        self,
        location_id: int,
        alert_type: str,
        cursor: Any | None = None,
    ) -> dict[str, Any] | None:
        return self.fetch_one(
            """
            SELECT id, severity, status, alert_type, triggered_at
            FROM flood_alerts
            WHERE location_id = %s
              AND alert_type = %s
              AND status IN ('active', 'acknowledged')
            ORDER BY triggered_at DESC, id DESC
            LIMIT 1
            """,
            (location_id, alert_type),
            cursor=cursor,
        )

    def find_recent_active_alert(
        self,
        location_id: int,
        cooldown_minutes: int,
        cursor: Any | None = None,
    ) -> dict[str, Any] | None:
        return self.fetch_one(
            """
            SELECT id, severity, status, triggered_at
            FROM flood_alerts
            WHERE location_id = %s
              AND status IN ('active', 'acknowledged')
              AND triggered_at >= (UTC_TIMESTAMP() - INTERVAL %s MINUTE)
            ORDER BY triggered_at DESC, id DESC
            LIMIT 1
            """,
            (location_id, cooldown_minutes),
            cursor=cursor,
        )

    def list_active(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            f"""
            SELECT {ALERT_SELECT}
            FROM flood_alerts a
            JOIN locations l ON l.id = a.location_id
            WHERE a.status = 'active'
            ORDER BY FIELD(a.severity, 'emergency', 'warning', 'watch', 'advisory'),
                     a.triggered_at DESC, a.id DESC
            """
        )

    def list_alerts(
        self,
        page: int,
        per_page: int,
        status: str | None = None,
        severity: str | None = None,
        alert_type: str | None = None,
        location_id: int | None = None,
        search: str | None = None,
        sort_by: str = "triggered_at",
        sort_dir: str = "desc",
    ) -> tuple[list[dict[str, Any]], int]:
        where_sql, params = self._build_filters(status, severity, alert_type, location_id, search)
        order_expr = ALERT_SORT_MAP.get(sort_by, "a.triggered_at")
        order_dir = "ASC" if str(sort_dir).lower() == "asc" else "DESC"
        return self.paginate(
            f"SELECT COUNT(*) FROM flood_alerts a JOIN locations l ON l.id = a.location_id {where_sql}",
            f"SELECT {ALERT_SELECT} FROM flood_alerts a "
            f"JOIN locations l ON l.id = a.location_id {where_sql} "
            f"ORDER BY {order_expr} {order_dir}, a.id DESC",
            params,
            page,
            per_page,
        )

    def list_for_export(
        self,
        status: str | None = None,
        severity: str | None = None,
        alert_type: str | None = None,
        location_id: int | None = None,
        search: str | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        where_sql, params = self._build_filters(status, severity, alert_type, location_id, search)
        return self.fetch_all(
            f"SELECT {ALERT_SELECT} FROM flood_alerts a "
            f"JOIN locations l ON l.id = a.location_id {where_sql} "
            "ORDER BY a.triggered_at DESC, a.id DESC LIMIT %s",
            (*params, limit),
        )

    def create(self, payload: dict[str, Any], cursor: Any | None = None) -> int:
        return self.insert(
            """
            INSERT INTO flood_alerts (
                location_id, prediction_id, rainfall_data_id, drainage_data_id,
                alert_type, severity, title, message, trigger_reason, status, triggered_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload["location_id"],
                payload.get("prediction_id"),
                payload.get("rainfall_data_id"),
                payload.get("drainage_data_id"),
                payload.get("alert_type", "high_flood_probability"),
                payload["severity"],
                payload["title"],
                payload["message"],
                payload.get("trigger_reason"),
                payload.get("status", "active"),
                payload["triggered_at"],
            ),
            cursor=cursor,
        )

    def create_notification(
        self,
        alert_id: int,
        channel: str = "dashboard",
        recipient_user_id: int | None = None,
        target: str | None = None,
        delivery_status: str = "sent",
        cursor: Any | None = None,
    ) -> int:
        return self.insert(
            """
            INSERT INTO alert_notifications (
                alert_id, recipient_user_id, channel, target, delivery_status, is_read, sent_at
            ) VALUES (%s, %s, %s, %s, %s, 0, CASE WHEN %s = 'sent' THEN UTC_TIMESTAMP() ELSE NULL END)
            """,
            (alert_id, recipient_user_id, channel, target, delivery_status, delivery_status),
            cursor=cursor,
        )

    def acknowledge(self, alert_id: int, user_id: int, cursor: Any | None = None) -> int:
        return self.execute(
            """
            UPDATE flood_alerts
            SET status = 'acknowledged', acknowledged_by = %s, acknowledged_at = UTC_TIMESTAMP()
            WHERE id = %s AND status = 'active'
            """,
            (user_id, alert_id),
            cursor=cursor,
        )

    def resolve(
        self,
        alert_id: int,
        user_id: int,
        resolution_note: str | None,
        cursor: Any | None = None,
    ) -> int:
        return self.execute(
            """
            UPDATE flood_alerts
            SET status = 'resolved', resolved_by = %s, resolved_at = UTC_TIMESTAMP(),
                resolution_note = %s
            WHERE id = %s AND status IN ('active', 'acknowledged')
            """,
            (user_id, resolution_note, alert_id),
            cursor=cursor,
        )

    def dismiss(
        self,
        alert_id: int,
        user_id: int,
        resolution_note: str | None,
        cursor: Any | None = None,
    ) -> int:
        return self.execute(
            """
            UPDATE flood_alerts
            SET status = 'dismissed', resolved_by = %s, resolved_at = UTC_TIMESTAMP(),
                resolution_note = %s
            WHERE id = %s AND status IN ('active', 'acknowledged')
            """,
            (user_id, resolution_note, alert_id),
            cursor=cursor,
        )
