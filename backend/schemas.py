from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=200)
    organization_slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    organization_slug: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class OrganizationResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    model_config = ConfigDict(from_attributes=True)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)


class ProjectResponse(ProjectCreate):
    id: UUID
    organization_id: UUID
    model_config = ConfigDict(from_attributes=True)


class IncidentCreate(BaseModel):
    project_id: UUID
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=20000)
    occurred_at: datetime | None = None


class IncidentResponse(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    title: str
    description: str
    status: str
    occurred_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ComponentCreate(BaseModel):
    project_id: UUID
    external_id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(min_length=1, max_length=80)
    environment: str = Field(default="production", max_length=100)
    region: str | None = Field(default=None, max_length=100)
    attributes: dict[str, Any] = Field(default_factory=dict)


class ComponentResponse(ComponentCreate):
    id: UUID
    organization_id: UUID
    model_config = ConfigDict(from_attributes=True)


class EvidenceCreate(BaseModel):
    incident_id: UUID | None = None
    component_id: UUID | None = None
    provider: str = Field(min_length=1, max_length=100)
    source_ref: str = Field(min_length=1, max_length=500)
    evidence_type: str = Field(min_length=1, max_length=100)
    payload: dict[str, Any]
    observed_at: datetime
    # Client-submitted records are never allowed to self-assert authority.
    authority: Literal["unverified", "synthetic"] = "unverified"
    content_hash: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")

    @field_validator("observed_at")
    @classmethod
    def observed_at_must_include_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include a timezone")
        return value


class EvidenceResponse(BaseModel):
    id: UUID
    organization_id: UUID
    incident_id: UUID | None
    component_id: UUID | None
    provider: str
    source_ref: str
    evidence_type: str
    payload: dict[str, Any]
    observed_at: datetime
    recorded_at: datetime
    authority: str
    content_hash: str | None
    model_config = ConfigDict(from_attributes=True)
