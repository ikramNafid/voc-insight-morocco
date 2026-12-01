import re
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator


def _strong(pw: str) -> str:
    if len(pw) < 8 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise ValueError("Le mot de passe doit contenir au moins 8 caractères, une lettre et un chiffre")
    return pw


class RegisterIn(BaseModel):
    company_name: str = Field(min_length=2, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    phone: str | None = None
    password: str
    confirm_password: str
    sector: str | None = None
    country: str | None = "Maroc"
    city: str | None = None
    accept_terms: bool

    @field_validator("password")
    @classmethod
    def v_pw(cls, v):
        return _strong(v)

    @field_validator("accept_terms")
    @classmethod
    def v_terms(cls, v):
        if not v:
            raise ValueError("Vous devez accepter les conditions")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    password: str

    @field_validator("password")
    @classmethod
    def v_pw(cls, v):
        return _strong(v)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def v_pw(cls, v):
        return _strong(v)


class CompanyProfileIn(BaseModel):
    name: str | None = None
    legal_name: str | None = None
    sector: str | None = None
    description: str | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None
    website: str | None = None
    phone: str | None = None
    email: str | None = None
    brand_name: str | None = None
    brand_description: str | None = None
    brand_colors: dict | None = None
    products: list[str] | None = None


class CompanySettingsIn(BaseModel):
    aspects: list[str] | None = None  # aspects actifs (par défaut + personnalisés)
    custom_aspects: list[dict] | None = None  # [{"name": "...", "keywords": [...]}]
    languages: list[str] | None = None
    default_period_days: int | None = Field(default=None, ge=1, le=3650)
    alert_z: float | None = Field(default=None, ge=1.0, le=5.0)
    notifications: dict | None = None
    complete_onboarding: bool | None = None


class MemberIn(BaseModel):
    email: EmailStr
    full_name: str
    role: str = "analyst"
    password: str

    @field_validator("password")
    @classmethod
    def v_pw(cls, v):
        return _strong(v)

    @field_validator("role")
    @classmethod
    def v_role(cls, v):
        if v not in ("admin", "analyst"):
            raise ValueError("Rôle invalide (admin ou analyst)")
        return v


class MemberUpdateIn(BaseModel):
    role: str | None = None
    is_active: bool | None = None


class ConfirmImportIn(BaseModel):
    mapping: dict
    default_source: str = "manual"
    run_analysis: bool = True


class RunAnalysisIn(BaseModel):
    reanalyze: bool = False


class AdminCompanyUpdate(BaseModel):
    name: str | None = None
    sector: str | None = None
    is_active: bool | None = None


class ConnectorSyncIn(BaseModel):
    run_analysis: bool = True


class LocationSelectIn(BaseModel):
    selected: bool = True


class GooglePlacesSearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    city: str | None = Field(default=None, max_length=120)
    language_code: str = Field(default="fr", min_length=2, max_length=10)
    region_code: str = Field(default="MA", min_length=2, max_length=10)
    max_results: int = Field(default=10, ge=1, le=20)


class ApifyRunIn(BaseModel):
    url: str = Field(min_length=1, max_length=1000)
    max_reviews: int = Field(default=5, ge=1, le=5)
    reviews_sort: str = Field(default="newest", max_length=30)
    language: str = Field(default="fr", min_length=2, max_length=10)
    include_personal_data: bool = False
