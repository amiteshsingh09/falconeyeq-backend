import base64
import io
from datetime import datetime, timedelta, timezone
from uuid import UUID

import bcrypt
import pyotp
import qrcode
from jose import JWTError, jwt
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.common.exceptions import (
    UnauthorizedException,
    ForbiddenException,
)

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_access_token(payload: dict) -> str:
    data = payload.copy()
    data["exp"] = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    data["type"] = "access"
    return jwt.encode(data, settings.SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(payload: dict) -> str:
    data = payload.copy()
    data["exp"] = datetime.now(timezone.utc) + timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS
    )
    data["type"] = "refresh"
    return jwt.encode(data, settings.SECRET_KEY, algorithm=ALGORITHM)


def create_temp_token(user_id: str, org_id: str) -> str:
    data = {
        "sub": user_id,
        "org_id": org_id,
        "type": "temp_mfa",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    return jwt.encode(data, settings.SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise UnauthorizedException("Invalid or expired token")


async def get_user_by_email(email: str, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("SELECT * FROM users WHERE email = :email AND is_active = TRUE"),
        {"email": email},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def get_user_by_id(user_id: UUID, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("SELECT u.*, o.name AS org_name, o.slug AS org_slug FROM users u JOIN organisations o ON o.id = u.org_id WHERE u.id = :id"),
        {"id": str(user_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def login(email: str, password: str, db: AsyncSession) -> dict:
    user = await get_user_by_email(email, db)
    if not user:
        raise UnauthorizedException("Invalid credentials")

    if user["locked_until"] and user["locked_until"] > datetime.now(timezone.utc):
        raise ForbiddenException("Account temporarily locked due to failed login attempts")

    if not verify_password(password, user["hashed_password"]):
        attempts = user["failed_login_attempts"] + 1
        lock_until = None
        if attempts >= 5:
            lock_until = datetime.now(timezone.utc) + timedelta(minutes=15)
        await db.execute(
            text("UPDATE users SET failed_login_attempts = :a, locked_until = :l WHERE id = :id"),
            {"a": attempts, "l": lock_until, "id": str(user["id"])},
        )
        await db.commit()
        raise UnauthorizedException("Invalid credentials")

    # Reset failed attempts on success
    await db.execute(
        text("UPDATE users SET failed_login_attempts = 0, locked_until = NULL, last_login = NOW() WHERE id = :id"),
        {"id": str(user["id"])},
    )
    await db.commit()

    token_payload = {"sub": str(user["id"]), "org_id": str(user["org_id"]), "role": user["role"]}

    if user["mfa_enabled"]:
        return {"temp_token": create_temp_token(str(user["id"]), str(user["org_id"])), "requires_mfa": True}

    return {
        "access_token": create_access_token(token_payload),
        "refresh_token": create_refresh_token(token_payload),
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


async def verify_mfa(temp_token: str, totp_code: str, db: AsyncSession) -> dict:
    payload = decode_token(temp_token)
    if payload.get("type") != "temp_mfa":
        raise UnauthorizedException("Invalid token type")

    user_id = payload["sub"]
    result = await db.execute(
        text("SELECT * FROM users WHERE id = :id"), {"id": user_id}
    )
    user = result.mappings().first()
    if not user:
        raise UnauthorizedException("User not found")

    totp = pyotp.TOTP(user["mfa_secret"])
    if not totp.verify(totp_code, valid_window=1):
        raise UnauthorizedException("Invalid MFA code")

    token_payload = {"sub": str(user["id"]), "org_id": str(user["org_id"]), "role": user["role"]}
    return {
        "access_token": create_access_token(token_payload),
        "refresh_token": create_refresh_token(token_payload),
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


async def refresh_access_token(refresh_token: str, db: AsyncSession) -> dict:
    payload = decode_token(refresh_token)
    if payload.get("type") != "refresh":
        raise UnauthorizedException("Invalid token type")

    user = await get_user_by_id(UUID(payload["sub"]), db)
    if not user or not user["is_active"]:
        raise UnauthorizedException("User not found or inactive")

    token_payload = {"sub": str(user["id"]), "org_id": str(user["org_id"]), "role": user["role"]}
    return {
        "access_token": create_access_token(token_payload),
        "refresh_token": create_refresh_token(token_payload),
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


async def setup_mfa(user_id: UUID, db: AsyncSession) -> dict:
    user = await get_user_by_id(user_id, db)
    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)
    provisioning_uri = totp.provisioning_uri(name=user["email"], issuer_name="Falcon IQ")

    img = qrcode.make(provisioning_uri)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode()

    await db.execute(
        text("UPDATE users SET mfa_secret = :s WHERE id = :id"),
        {"s": secret, "id": str(user_id)},
    )
    await db.commit()

    return {"secret": secret, "qr_code_url": provisioning_uri, "qr_image_b64": qr_b64}


async def enable_mfa(user_id: UUID, db: AsyncSession) -> None:
    await db.execute(
        text("UPDATE users SET mfa_enabled = TRUE WHERE id = :id"),
        {"id": str(user_id)},
    )
    await db.commit()


async def change_password(user_id: UUID, current_pw: str, new_pw: str, db: AsyncSession) -> None:
    result = await db.execute(
        text("SELECT hashed_password FROM users WHERE id = :id"), {"id": str(user_id)}
    )
    row = result.mappings().first()
    if not row or not verify_password(current_pw, row["hashed_password"]):
        raise UnauthorizedException("Current password is incorrect")

    await db.execute(
        text("UPDATE users SET hashed_password = :h, updated_at = NOW() WHERE id = :id"),
        {"h": hash_password(new_pw), "id": str(user_id)},
    )
    await db.commit()
