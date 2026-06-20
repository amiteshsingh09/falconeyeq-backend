from pydantic import BaseModel, EmailStr
from uuid import UUID
from datetime import datetime


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class MFAVerifyRequest(BaseModel):
    temp_token: str
    totp_code: str


class MFASetupResponse(BaseModel):
    secret: str
    qr_code_url: str
    qr_image_b64: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class TempTokenResponse(BaseModel):
    temp_token: str
    requires_mfa: bool = True


class RefreshRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class UserProfile(BaseModel):
    id: UUID
    org_id: UUID
    email: str
    name: str
    initials: str | None
    role: str
    mfa_enabled: bool
    is_active: bool
    last_login: datetime | None

    class Config:
        from_attributes = True
