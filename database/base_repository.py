"""Reusable parameterized SQL execution helpers for repositories."""

from __future__ import annotations

from typing import Any, Sequence

from database.connection import DatabaseManager


class BaseRepository:
    """Base data-access helper enforcing parameterized queries (%s placeholders)."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def fetch_one(
        self,
        sql: str,
        params: Sequence[Any] | None = None,
        cursor: Any | None = None,
    ) -> dict[str, Any] | None:
        if cursor is not None:
            cursor.execute(sql, tuple(params or ()))
            return cursor.fetchone()
        with self.db.cursor(dictionary=True) as cur:
            cur.execute(sql, tuple(params or ()))
            return cur.fetchone()

    def fetch_all(
        self,
        sql: str,
        params: Sequence[Any] | None = None,
        cursor: Any | None = None,
    ) -> list[dict[str, Any]]:
        if cursor is not None:
            cursor.execute(sql, tuple(params or ()))
            return list(cursor.fetchall())
        with self.db.cursor(dictionary=True) as cur:
            cur.execute(sql, tuple(params or ()))
            return list(cur.fetchall())

    def fetch_scalar(
        self,
        sql: str,
        params: Sequence[Any] | None = None,
        cursor: Any | None = None,
    ) -> Any:
        row = self.fetch_one(sql, params, cursor=cursor)
        if not row:
            return None
        return next(iter(row.values()))

    def insert(
        self,
        sql: str,
        params: Sequence[Any] | None = None,
        cursor: Any | None = None,
    ) -> int:
        if cursor is not None:
            cursor.execute(sql, tuple(params or ()))
            return int(cursor.lastrowid)
        with self.db.transaction(dictionary=True) as cur:
            cur.execute(sql, tuple(params or ()))
            return int(cur.lastrowid)

    def execute(
        self,
        sql: str,
        params: Sequence[Any] | None = None,
        cursor: Any | None = None,
    ) -> int:
        if cursor is not None:
            cursor.execute(sql, tuple(params or ()))
            return int(cursor.rowcount)
        with self.db.transaction(dictionary=True) as cur:
            cur.execute(sql, tuple(params or ()))
            return int(cur.rowcount)

    def execute_many(
        self,
        sql: str,
        rows: Sequence[Sequence[Any]],
        cursor: Any | None = None,
    ) -> int:
        if not rows:
            return 0
        if cursor is not None:
            cursor.executemany(sql, [tuple(r) for r in rows])
            return int(cursor.rowcount)
        with self.db.transaction(dictionary=True) as cur:
            cur.executemany(sql, [tuple(r) for r in rows])
            return int(cur.rowcount)

    def paginate(
        self,
        count_sql: str,
        data_sql: str,
        params: Sequence[Any],
        page: int,
        per_page: int,
        cursor: Any | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        total = int(self.fetch_scalar(count_sql, params, cursor=cursor) or 0)
        offset = (page - 1) * per_page
        items = self.fetch_all(
            f"{data_sql} LIMIT %s OFFSET %s",
            (*params, per_page, offset),
            cursor=cursor,
        )
        return items, total
