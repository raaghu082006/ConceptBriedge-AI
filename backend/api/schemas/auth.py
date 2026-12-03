"""Authentication request and response schemas."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

SupportedLanguage = Literal["english", "hindi", "kannada"]


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    rememberMe: bool = True

    @field_validator("name", "email")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    rememberMe: bool = True


class ReactAuthUser(BaseModel):
    id: str
    name: str
    email: str
    isDemo: bool = False
    preferredLanguage: Optional[SupportedLanguage] = None
    languageOnboarded: bool = False
    createdAt: str


class LanguagePreferenceRequest(BaseModel):
    language: SupportedLanguage


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)


class StudentPublic(BaseModel):
    id: int
    name: str
    email: Optional[str] = None
    is_active: bool = True
    is_demo: bool = False
    preferred_language: Optional[SupportedLanguage] = None
    language_onboarded_at: Optional[str] = None
    created_at: str
    updated_at: Optional[str] = None
    authenticated: Optional[bool] = None
    user: Optional[ReactAuthUser] = None
    subjects: Optional[list[dict[str, Any]]] = None
    subscription: Optional[dict[str, Any]] = None


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: int
    student: StudentPublic
    token: Optional[str] = None
    user: Optional[ReactAuthUser] = None
    subjects: list[dict[str, Any]] = Field(default_factory=list)
    subscription: Optional[dict[str, Any]] = None
