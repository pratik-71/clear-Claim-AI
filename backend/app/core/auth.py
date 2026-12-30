"""
What this file does: Verifies JWT login tokens and enforces role-based permissions (RBAC) on API routes (`18.1`).
Where data comes from: `Authorization: Bearer <token>` HTTP headers and `settings.JWT_SECRET_KEY`.
What we do: Extracts `user_id`, `tenant_id`, and `role` (`adjuster`, `senior_auditor`, `admin`) and blocks unauthorized roles.
What we pass next: Injects `AuthenticatedUser` into FastAPI routes so every query and action is tenant- & role-scoped.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

UserRole = Literal["adjuster", "senior_auditor", "admin"]
_VALID_ROLES = frozenset({"adjuster", "senior_auditor", "admin"})

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified caller identity extracted from a signed JWT token."""

    user_id: str
    tenant_id: str
    role: UserRole


def create_access_token(
    *,
    user_id: str,
    tenant_id: str,
    role: UserRole,
    expires_minutes: int = 60,
) -> str:
    """Mint a signed JWT containing `user_id`, `tenant_id`, and `role`."""
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> AuthenticatedUser:
    """Decode and validate a JWT bearer token."""
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY.get_secret_value(),
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc

    user_id = str(payload.get("sub", "")).strip()
    tenant_id = str(payload.get("tenant_id", "")).strip()
    role = str(payload.get("role", "")).strip()

    if not user_id or not tenant_id or role not in _VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing required claims (sub, tenant_id, role).",
        )

    return AuthenticatedUser(
        user_id=user_id,
        tenant_id=tenant_id,
        role=role,  # type: ignore[arg-type]
    )


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> AuthenticatedUser:
    """FastAPI dependency requiring a valid Bearer JWT."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return decode_access_token(credentials.credentials)


def require_roles(*allowed_roles: UserRole) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    """FastAPI dependency enforcing RBAC (`403 Forbidden` if caller's role is not allowed)."""
    allowed_set = frozenset(allowed_roles)

    def _checker(
        current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    ) -> AuthenticatedUser:
        if current_user.role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' is not permitted to perform this action.",
            )
        return current_user

    return _checker
