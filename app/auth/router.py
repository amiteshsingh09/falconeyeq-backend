from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service
from app.auth.dependencies import get_current_user
from app.auth.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    MFASetupResponse,
    MFAVerifyRequest,
    RefreshRequest,
    TempTokenResponse,
    TokenResponse,
    UserProfile,
)
from app.database import get_db

router = APIRouter()


@router.post("/login", response_model=TokenResponse | TempTokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    return await service.login(body.email, body.password, db)


@router.post("/mfa/verify", response_model=TokenResponse)
async def mfa_verify(body: MFAVerifyRequest, db: AsyncSession = Depends(get_db)):
    return await service.verify_mfa(body.temp_token, body.totp_code, db)


@router.post("/mfa/setup", response_model=MFASetupResponse)
async def mfa_setup(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.setup_mfa(user["id"], db)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    return await service.refresh_access_token(body.refresh_token, db)


@router.post("/logout")
async def logout():
    # Stateless JWT — client drops the token. Extend with Redis blocklist if needed.
    return {"message": "Logged out"}


@router.get("/me", response_model=UserProfile)
async def me(user: dict = Depends(get_current_user)):
    return user


@router.patch("/me/password")
async def change_password(
    body: ChangePasswordRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await service.change_password(user["id"], body.current_password, body.new_password, db)
    return {"message": "Password updated"}
