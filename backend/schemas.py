import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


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


class OrganizationUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Organization name cannot be blank")
        return value


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)

    @field_validator("name")
    @classmethod
    def project_name_must_not_be_whitespace(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Project name cannot be blank")
        return value


class ProjectResponse(ProjectCreate):
    id: UUID
    organization_id: UUID
    membership_role: str | None = None
    model_config = ConfigDict(from_attributes=True)


class ProjectUpdate(ProjectCreate):
    pass


class ProjectInvitationCreate(BaseModel):
    project_id: UUID
    email: EmailStr
    role: Literal["project_admin", "engineer", "viewer"] = "viewer"


class ProjectInvitationResponse(BaseModel):
    id: UUID
    email: EmailStr
    role: str
    project_id: UUID
    invitation_token: str | None = None
    email_sent: bool = False
    expires_at: datetime


class ProjectInvitationSummary(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    email: EmailStr
    role: str
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    status: Literal["pending", "accepted", "expired", "revoked"]


class ProjectMembershipUpdate(BaseModel):
    role: Literal["project_admin", "engineer", "viewer"]


class ProjectInvitationAccept(BaseModel):
    invitation_token: str = Field(min_length=32, max_length=128)
    password: str = Field(min_length=12, max_length=128)


class ProjectMembershipResponse(BaseModel):
    user_id: UUID
    email: EmailStr
    project_id: UUID
    role: str
    project_name: str | None = None


class OrganizationMemberResponse(BaseModel):
    user_id: UUID
    email: EmailStr
    organization_role: str
    project_memberships: list[ProjectMembershipResponse]


class AlertIngestKeyCreate(BaseModel):
    project_id: UUID
    name: str = Field(min_length=2, max_length=100)


class AlertIngestKeyResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    ingest_key: str
    created_at: datetime


class AlertIngestKeySummary(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    created_at: datetime
    created_by: UUID | None
    revoked_at: datetime | None
    status: Literal["active", "revoked"]


class OTLPIngestCredentialCreate(BaseModel):
    project_id: UUID
    name: str = Field(min_length=2, max_length=100)
    expires_in_days: int = Field(default=90, ge=1, le=365)
    trust_classification: Literal["production", "synthetic_lab"]
    trust_review_note: str | None = Field(default=None, min_length=8, max_length=500)

    @model_validator(mode="after")
    def production_classification_requires_explicit_review(self):
        if self.trust_classification == "production" and not self.trust_review_note:
            raise ValueError("Production credentials require an explicit trust review note")
        return self

    @field_validator("trust_review_note")
    @classmethod
    def trust_review_note_must_not_be_whitespace(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if len(value) < 8:
                raise ValueError("Trust review note must contain meaningful text")
        return value


class OTLPIngestCredentialResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    trust_classification: Literal["production", "synthetic_lab"]
    credential: str
    expires_at: datetime
    created_at: datetime
    trust_reviewed_at: datetime | None = None
    trust_reviewed_by: UUID | None = None


class OTLPIngestCredentialSummary(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    trust_classification: Literal["pending_review", "production", "synthetic_lab"]
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime
    created_by: UUID | None
    trust_reviewed_at: datetime | None
    trust_reviewed_by: UUID | None
    trust_review_note: str | None
    model_config = ConfigDict(from_attributes=True)


class OTLPIngestCredentialTrustReview(BaseModel):
    note: str = Field(min_length=8, max_length=500)

    @field_validator("note")
    @classmethod
    def note_must_not_be_whitespace(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("Trust review note must contain meaningful text")
        return value


class AlertIngestCreate(BaseModel):
    external_id: str = Field(min_length=1, max_length=300)
    component_id: UUID
    fingerprint: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=10000)
    severity: Literal["critical", "warning", "info"] = "warning"
    starts_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class AlertResponse(BaseModel):
    id: UUID
    project_id: UUID
    component_id: UUID
    incident_id: UUID | None
    provider: str
    external_id: str
    fingerprint: str
    title: str
    description: str
    severity: str
    status: str
    occurrence_count: int
    received_at: datetime
    last_seen_at: datetime
    model_config = ConfigDict(from_attributes=True)


class FollowUpCreate(BaseModel):
    incident_id: UUID
    title: str = Field(min_length=2, max_length=300)
    description: str = Field(default="", max_length=10000)
    assignee_id: UUID | None = None
    due_at: datetime | None = None


class FollowUpUpdate(BaseModel):
    status: Literal["open", "in_progress", "done", "cancelled"] | None = None
    assignee_id: UUID | None = None
    due_at: datetime | None = None


class FollowUpResponse(BaseModel):
    id: UUID
    project_id: UUID
    incident_id: UUID
    title: str
    description: str
    status: str
    assignee_id: UUID | None
    created_by: UUID | None
    due_at: datetime | None
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class InvestigationJobResponse(BaseModel):
    id: UUID
    project_id: UUID
    incident_id: UUID
    component_id: UUID
    status: str
    attempts: int
    error: str | None
    investigation_id: UUID | None
    created_at: datetime
    updated_at: datetime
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


class IncidentOutcomeCreate(BaseModel):
    component_id: UUID
    root_cause: str = Field(min_length=5, max_length=10000)
    remediation: str = Field(min_length=3, max_length=10000)
    outcome: str = Field(min_length=3, max_length=5000)
    lessons: str = Field(default="", max_length=10000)


class OperationalMemoryRecord(BaseModel):
    memory_id: UUID
    organization_id: UUID
    project_id: UUID
    component_id: UUID
    environment: str | None = None
    incident_id: UUID
    outcome_id: UUID
    record_type: Literal["confirmed_incident_experience"]
    title: str = Field(min_length=1, max_length=300)
    root_cause: str
    symptoms: list[str] = Field(default_factory=list)
    evidence_ids: list[UUID] = Field(default_factory=list)
    architecture_fingerprint: str | None = None
    architecture_version: str | None = None
    architecture_snapshot: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[dict[str, Any]] = Field(default_factory=list)
    remediation: str
    verification_method: str | None = None
    verification: dict[str, Any] | None = None
    outcome: str
    lessons: str = ""
    confidence: float | None = Field(default=None, ge=0, le=1)
    confirmed_at: datetime
    created_at: datetime
    updated_at: datetime
    memory_version: int = Field(ge=1)
    source: Literal["postgresql_incident_outcome"] = "postgresql_incident_outcome"
    provenance: dict[str, Any] = Field(default_factory=dict)


class IncidentOutcomeResponse(BaseModel):
    id: UUID
    project_id: UUID
    incident_id: UUID
    component_id: UUID
    root_cause: str
    remediation: str
    outcome: str
    lessons: str
    memory_status: str
    memory_id: str | None
    memory_error: str | None
    memory_attempt_count: int = 0
    memory_next_attempt_at: datetime | None = None
    memory_version: int = 1
    structured_memory: OperationalMemoryRecord | None = None
    confirmed_at: datetime
    model_config = ConfigDict(from_attributes=True)


class IncidentOutcomeCorrection(BaseModel):
    root_cause: str = Field(min_length=5, max_length=10000)
    remediation: str = Field(min_length=3, max_length=10000)
    outcome: str = Field(min_length=3, max_length=5000)
    lessons: str = Field(default="", max_length=10000)
    change_reason: str = Field(min_length=8, max_length=1000)

    @field_validator("change_reason")
    @classmethod
    def correction_reason_not_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("A meaningful correction reason is required")
        return value


class MemoryConflictResolution(BaseModel):
    resolution_note: str = Field(min_length=8, max_length=2000)
    selected_outcome_id: UUID | None = None
    request_reverification: bool = False

    @field_validator("resolution_note")
    @classmethod
    def resolution_note_not_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("A meaningful resolution note is required")
        return value


class RemediationEffectivenessCreate(BaseModel):
    remediation_id: UUID
    incident_id: UUID
    component_id: UUID
    applied_at: datetime
    before_metrics: dict[str, Any] = Field(default_factory=dict)
    after_metrics: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=100)
    recovery_status: Literal["recovered", "not_recovered", "unknown"] = "unknown"
    recurred_at: datetime | None = None
    time_to_recovery_seconds: int | None = Field(default=None, ge=0)

    @field_validator("applied_at", "recurred_at")
    @classmethod
    def effectiveness_timestamps_are_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Timestamps must include a timezone")
        return value


class RemediationEffectivenessResponse(BaseModel):
    id: UUID
    project_id: UUID
    remediation_id: UUID
    incident_id: UUID
    component_id: UUID
    applied_at: datetime
    verified_at: datetime | None
    verification_method: str | None
    review_note: str | None
    evidence_ids: list[UUID]
    before_metrics: dict[str, Any]
    after_metrics: dict[str, Any]
    recovery_status: str
    recurred_at: datetime | None
    recurrence_window_days: int = 30
    recurrence_observed_through: datetime | None = None
    recurrence_evidence_ids: list[UUID] = Field(default_factory=list)
    recurrence_reviewed_by: UUID | None = None
    recurrence_reviewed_at: datetime | None = None
    time_to_recovery_seconds: int | None
    effectiveness: str
    model_config = ConfigDict(from_attributes=True)


class RemediationEffectivenessReview(BaseModel):
    effectiveness: Literal["effective", "partially_effective", "ineffective", "regressed"]
    evidence_ids: list[UUID] = Field(min_length=1, max_length=100)
    review_note: str = Field(min_length=8, max_length=2000)

    @field_validator("review_note")
    @classmethod
    def review_note_not_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("A meaningful evidence review note is required")
        return value


class RemediationRecurrenceObservation(BaseModel):
    observed_through: datetime
    recurrence_incident_id: UUID | None = None
    evidence_ids: list[UUID] = Field(min_length=1, max_length=100)

    @field_validator("observed_through")
    @classmethod
    def observation_timestamp_is_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamps must include a timezone")
        return value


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
    environment: str | None = Field(default=None, max_length=100)
    region: str | None = Field(default=None, max_length=100)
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
    verified_at: datetime | None
    authority: str
    source_kind: str
    environment: str | None
    region: str | None
    source_metadata: dict[str, Any]
    confidence: float | None
    content_hash: str | None
    model_config = ConfigDict(from_attributes=True)


ArchitectureEventKind = Literal[
    "attribute_set", "attribute_removed", "dependency_added", "dependency_removed", "identity_changed"
]


class ArchitectureEventCreate(BaseModel):
    project_id: UUID
    component_id: UUID
    environment: str = Field(min_length=1, max_length=100)
    region: str | None = Field(default=None, max_length=100)
    event_kind: ArchitectureEventKind
    valid_from: datetime
    evidence_id: UUID
    attribute_path: str | None = Field(default=None, max_length=300)
    value: Any = None
    related_component_id: UUID | None = None
    identity_value: str | None = Field(default=None, max_length=300)
    supersedes_event_id: UUID | None = None
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("valid_from")
    @classmethod
    def valid_from_must_include_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("valid_from must include a timezone")
        return value

    @model_validator(mode="after")
    def validate_event_shape(self) -> "ArchitectureEventCreate":
        if self.event_kind in {"attribute_set", "attribute_removed"}:
            if not self.attribute_path:
                raise ValueError("Attribute events require attribute_path")
            if self.event_kind == "attribute_set" and self.value is None:
                raise ValueError("attribute_set requires a non-null value")
        if self.event_kind in {"dependency_added", "dependency_removed"} and not self.related_component_id:
            raise ValueError("Dependency events require related_component_id")
        if self.event_kind == "identity_changed" and not self.identity_value:
            raise ValueError("identity_changed requires identity_value")
        return self


class ArchitectureEventResponse(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    component_id: UUID
    environment: str
    region: str | None
    event_kind: str
    attribute_path: str | None
    value: Any
    related_component_id: UUID | None
    identity_value: str | None
    valid_from: datetime
    recorded_at: datetime
    sequence_no: int
    supersedes_event_id: UUID | None
    evidence_id: UUID
    note: str | None
    model_config = ConfigDict(from_attributes=True)


class ArchitectureStateResponse(BaseModel):
    component_id: UUID
    environment: str
    region: str | None
    valid_time: datetime
    known_at: datetime
    attributes: dict[str, Any]
    dependencies: list[UUID]
    identity: Any | None
    conflicts: dict[str, list[UUID]]
    event_ids: list[UUID]


class RemediationCreate(BaseModel):
    project_id: UUID
    title: str = Field(min_length=1, max_length=300)
    strategy: str = Field(min_length=1, max_length=20000)
    root_cause_confidence: float | None = Field(default=None, ge=0, le=1)
    historical_success_rate: float | None = Field(default=None, ge=0, le=1)


class RemediationResponse(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    title: str
    strategy: str
    root_cause_confidence: float | None
    historical_success_rate: float | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AssumptionCreate(BaseModel):
    component_id: UUID
    environment: str = Field(min_length=1, max_length=100)
    region: str | None = Field(default=None, max_length=100)
    precondition_key: str = Field(min_length=1, max_length=100)
    origin: Literal["explicit", "implicit"]
    predicate_target: Literal["attribute", "dependency"]
    attribute_path: str | None = Field(default=None, max_length=300)
    related_component_id: UUID | None = None
    operator: Literal["equals", "not_equals", "in", "exists", "absent"]
    expected: Any = None
    freshness_ttl_seconds: int = Field(gt=0, le=31_536_000)
    required: bool = True
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=50)
    incident_ids: list[UUID] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def validate_predicate(self) -> "AssumptionCreate":
        if not self.evidence_ids and not self.incident_ids:
            raise ValueError("At least one source evidence or source incident is required")
        if self.operator in {"exists", "absent"} and self.expected is not None:
            raise ValueError("exists and absent predicates do not accept expected values")
        if self.operator == "in" and (not isinstance(self.expected, list) or not self.expected):
            raise ValueError("in predicates require a non-empty list")
        if self.predicate_target == "attribute":
            if not self.attribute_path or self.related_component_id:
                raise ValueError("Attribute predicates require attribute_path and no related component")
            if re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*", self.attribute_path) is None:
                raise ValueError("attribute_path must be a dotted identifier path")
            if self.operator in {"equals", "not_equals"} and not isinstance(
                self.expected, (str, int, float, bool)
            ):
                raise ValueError("equals and not_equals require a JSON scalar expected value")
            if self.operator == "in" and any(
                not isinstance(value, (str, int, float, bool)) for value in self.expected
            ):
                raise ValueError("in predicates accept only JSON scalar values")
        else:
            if not self.related_component_id or self.attribute_path:
                raise ValueError("Dependency predicates require related_component_id and no attribute_path")
            if self.operator not in {"exists", "absent"}:
                raise ValueError("Dependency predicates support exists and absent")
        return self


class AssumptionResponse(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    remediation_id: UUID
    component_id: UUID
    environment: str
    region: str | None
    precondition_key: str
    origin: str
    lifecycle_status: str
    predicate_target: str
    attribute_path: str | None
    related_component_id: UUID | None
    operator: str
    expected: Any
    freshness_ttl_seconds: int
    required: bool
    created_at: datetime
    sources: list[dict[str, Any]] = Field(default_factory=list)
    model_config = ConfigDict(from_attributes=True)


class AssumptionLifecycleResponse(BaseModel):
    id: UUID
    from_status: str | None
    to_status: str
    actor_user_id: UUID | None
    reason: str
    recorded_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AssumptionTransitionRequest(BaseModel):
    to_status: Literal["evidence_linked", "corroborated", "accepted", "rejected"]
    reason: str = Field(min_length=1, max_length=2000)


class VerificationRequest(BaseModel):
    remediation_id: UUID
    component_id: UUID
    environment: str = Field(min_length=1, max_length=100)
    region: str | None = Field(default=None, max_length=100)
    incident_id: UUID | None = None
    valid_time: datetime | None = None
    known_at: datetime | None = None

    @field_validator("valid_time", "known_at")
    @classmethod
    def temporal_args_are_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Temporal query values must include a timezone")
        return value


class VerificationResponse(BaseModel):
    id: UUID
    actor_user_id: UUID | None
    verdict: Literal["APPLICABLE", "CONTRADICTED", "REQUIRES_REVALIDATION"]
    remediation_id: UUID
    component_id: UUID
    environment: str
    region: str | None
    evaluated_at: datetime
    policy_version: str
    explanation: dict[str, Any]


class InvestigationCreate(BaseModel):
    component_id: UUID
    environment: str = Field(min_length=1, max_length=100)
    region: str | None = Field(default=None, max_length=100)
    query: str = Field(default="", max_length=300)


class SimulationInvestigationCreate(BaseModel):
    """Only scope identifiers are client-controlled; scenario/evidence stay server-defined."""
    incident_id: UUID
    component_id: UUID
    environment: str = Field(min_length=1, max_length=100)
    region: str | None = Field(default=None, max_length=100)


class InvestigationResponse(BaseModel):
    id: UUID
    project_id: UUID
    incident_id: UUID
    component_id: UUID
    status: str
    report: dict[str, Any]
    created_at: datetime
