"""Authentication and user credential service."""

from __future__ import annotations

from typing import Any

from werkzeug.security import check_password_hash, generate_password_hash

from database.connection import DatabaseManager
from repositories.admin_repo import AdminRepository
from repositories.user_repo import UserRepository
from utils.exceptions import ConflictError, NotFoundError, UnauthorizedError, ValidationError
from utils.security import generate_auth_token


class AuthService:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.admin = AdminRepository(db)

    @staticmethod
    def hash_password(password: str) -> str:
        if not password or len(password) < 8:
            raise ValidationError("Password must be at least 8 characters long.", details={"field": "password"})
        return generate_password_hash(password)

    def authenticate(
        self,
        identifier: str,
        password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        user = self.users.get_by_identifier_for_auth(identifier)
        if not user or not check_password_hash(user["password_hash"], password):
            self.admin.log_action(
                user_id=user["id"] if user else None,
                action="auth.login",
                entity_type="user",
                entity_id=identifier,
                details={"reason": "invalid_credentials"},
                ip_address=ip_address,
                user_agent=user_agent,
                status="failure",
            )
            raise UnauthorizedError("Invalid username/email or password.")

        if not user["is_active"]:
            self.admin.log_action(
                user_id=user["id"],
                action="auth.login",
                entity_type="user",
                entity_id=user["id"],
                details={"reason": "account_inactive"},
                ip_address=ip_address,
                user_agent=user_agent,
                status="failure",
            )
            raise UnauthorizedError("User account is disabled.")

        with self.db.transaction() as cur:
            self.users.update_last_login(user["id"], cursor=cur)
            self.admin.log_action(
                user_id=user["id"],
                action="auth.login",
                entity_type="user",
                entity_id=user["id"],
                ip_address=ip_address,
                user_agent=user_agent,
                status="success",
                cursor=cur,
            )

        safe_user = {k: v for k, v in user.items() if k != "password_hash"}
        token = generate_auth_token(safe_user)
        return {"user": safe_user, "token": token}

    def get_profile(self, user_id: int) -> dict[str, Any]:
        user = self.users.get_by_id(user_id)
        if not user:
            raise NotFoundError("Authenticated user not found.")
        return user

    def register_user(
        self,
        full_name: str,
        username: str,
        email: str,
        password: str,
        confirm_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        """Public self-registration: always assigns lowest-privilege 'viewer' role."""
        if password != confirm_password:
            raise ValidationError("Password and confirm password do not match.", details={"field": "confirm_password"})
        password_hash = self.hash_password(password)
        if self.users.exists_username_or_email(username, email):
            raise ConflictError("An account with that username or email already exists.")

        with self.db.transaction() as cur:
            new_id = self.users.create(
                username=username,
                email=email.lower(),
                password_hash=password_hash,
                full_name=full_name,
                role="viewer",
                is_active=True,
                cursor=cur,
            )
            self.admin.log_action(
                user_id=new_id,
                action="auth.register",
                entity_type="user",
                entity_id=new_id,
                details={"username": username, "role": "viewer"},
                ip_address=ip_address,
                user_agent=user_agent,
                status="success",
                cursor=cur,
            )
            created = self.users.get_by_id(new_id, cursor=cur)
        return created or {"id": new_id, "username": username, "email": email.lower(), "full_name": full_name, "role": "viewer"}

    def change_password(
        self,
        user_id: int,
        current_password: str,
        new_password: str,
        confirm_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if new_password != confirm_password:
            raise ValidationError("New password and confirmation do not match.", details={"field": "confirm_password"})
        user = self.users.get_by_id(user_id)
        if not user:
            raise NotFoundError("User account not found.")
        auth_record = self.users.get_by_identifier_for_auth(user["username"])
        if not auth_record or not check_password_hash(auth_record["password_hash"], current_password):
            raise UnauthorizedError("Current password is incorrect.")
        new_hash = self.hash_password(new_password)
        with self.db.transaction() as cur:
            self.users.update_password(user_id, new_hash, cursor=cur)
            self.admin.log_action(
                user_id=user_id,
                action="auth.password_change",
                entity_type="user",
                entity_id=user_id,
                ip_address=ip_address,
                user_agent=user_agent,
                status="success",
                cursor=cur,
            )
