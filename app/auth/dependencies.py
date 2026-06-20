from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.service import decode_token, get_user_by_id
from app.common.exceptions import UnauthorizedException, ForbiddenException
from app.database import get_db

bearer = HTTPBearer()


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payload = decode_token(credentials.credentials)
    if payload.get("type") != "access":
        raise UnauthorizedException("Invalid token type")

    user = await get_user_by_id(UUID(payload["sub"]), db)
    if not user or not user["is_active"]:
        raise UnauthorizedException("User not found or inactive")

    # Attach org_id to request state for RLS middleware
    request.state.org_id = str(user["org_id"])
    return user


def require_role(*roles: str):
    async def _check(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in roles:
            raise ForbiddenException(f"Role {user['role']!r} not permitted. Required: {roles}")
        return user

    return _check


require_admin = require_role("ADMIN")
