from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# Defined user roles in Netrasaathi
UserRole = Literal["student", "admin"]


class UserBase(BaseModel):
    """Base user schema containing common attributes."""
    email: EmailStr


class UserCreate(UserBase):
    """
    Schema for user signup.
    Enforces strong password requirements across length, case, digits, and special characters.
    """
    password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        description=(
            "Password must be at least 8 characters long and include uppercase, lowercase, "
            "a number, and a special character."
        ),
    )
    role: UserRole = "student"

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, value: str) -> str:
        from backend.app.security.passwords import validate_password_strength
        return validate_password_strength(value)


class UserLogin(BaseModel):
    """Schema for user authentication request."""
    email: EmailStr
    password: str


class UserResponse(UserBase):
    """
    Public user profile response schema.
    Never exposes password_hash.
    """
    id: int
    role: str
    created_at: datetime
    message: str | None = None

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    """Schema for returning JWT access token upon successful authentication."""
    access_token: str
    token_type: str = "bearer"
    role: str
    email: str
    user: UserResponse | None = None


class TokenData(BaseModel):
    """Schema representing verified claims unpacked from a JWT."""
    email: str | None = None
    role: str | None = None

