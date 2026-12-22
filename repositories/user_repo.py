"""Repository for the users table."""

from __future__ import annotations

from typing import Any

from database.base_repository import BaseRepository

SAFE_USER_COLUMNS = (
    "id, username, email, full_name, role, is_active, last_login_at, created_at, updated_at"
)


class UserRepository(BaseRepository):
    def get_by_id(self, user_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {SAFE_USER_COLUMNS} FROM users WHERE id = %s",
            (user_id,),
            cursor=cursor,
        )

    def get_by_identifier_for_auth(self, identifier: str) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {SAFE_USER_COLUMNS}, password_hash FROM users "
            "WHERE username = %s OR email = %s LIMIT 1",
            (identifier, identifier.lower()),
        )

    def exists_username_or_email(self, username: str, email: str, cursor: Any | None = None) -> bool:
        row = self.fetch_one(
            "SELECT id FROM users WHERE username = %s OR email = %s LIMIT 1",
            (username, email.lower()),
            cursor=cursor,
        )
        return row is not None

    def count_active_admins(self, cursor: Any | None = None) -> int:
        return int(
            self.fetch_scalar(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1",
                cursor=cursor,
            )
            or 0
        )

    def list_users(
        self,
        page: int,
        per_page: int,
        role: str | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        where: list[str] = []
        params: list[Any] = []
        if role:
            where.append("role = %s")
            params.append(role)
        if search:
            like = f"%{search}%"
            where.append("(username LIKE %s OR email LIKE %s OR full_name LIKE %s)")
            params.extend([like, like, like])
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        return self.paginate(
            f"SELECT COUNT(*) FROM users {where_sql}",
            f"SELECT {SAFE_USER_COLUMNS} FROM users {where_sql} ORDER BY created_at DESC, id DESC",
            params,
            page,
            per_page,
        )

    def delete(self, user_id: int, cursor: Any | None = None) -> int:
        return self.execute("DELETE FROM users WHERE id = %s", (user_id,), cursor=cursor)

    def create(
        self,
        username: str,
        email: str,
        password_hash: str,
        full_name: str,
        role: str,
        is_active: bool = True,
        cursor: Any | None = None,
    ) -> int:
        return self.insert(
            """
            INSERT INTO users (username, email, password_hash, full_name, role, is_active)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (username, email.lower(), password_hash, full_name, role, 1 if is_active else 0),
            cursor=cursor,
        )

    def update_last_login(self, user_id: int, cursor: Any | None = None) -> int:
        return self.execute(
            "UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = %s",
            (user_id,),
            cursor=cursor,
        )

    def update(self, user_id: int, fields: dict[str, Any], cursor: Any | None = None) -> int:
        allowlist = {"full_name", "role", "is_active"}
        updates = [(col, fields[col]) for col in fields if col in allowlist]
        if not updates:
            return 0
        set_sql = ", ".join(f"{col} = %s" for col, _ in updates)
        params = [val for _, val in updates] + [user_id]
        return self.execute(f"UPDATE users SET {set_sql} WHERE id = %s", params, cursor=cursor)

    def update_password(self, user_id: int, password_hash: str, cursor: Any | None = None) -> int:
        return self.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (password_hash, user_id),
            cursor=cursor,
        )
