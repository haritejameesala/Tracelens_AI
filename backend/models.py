from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    projects: Mapped[list["Project"]] = relationship(back_populates="organization")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("organization_id", "email"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="member")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("organization_id", "slug"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    organization: Mapped[Organization] = relationship(back_populates="projects")


class ProjectMembership(Base):
    __tablename__ = "project_memberships"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_membership_user"),
        CheckConstraint("role IN ('project_admin','engineer','viewer')", name="ck_project_membership_role"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="viewer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProjectInvitation(Base):
    __tablename__ = "project_invitations"
    __table_args__ = (
        CheckConstraint("role IN ('project_admin','engineer','viewer')", name="ck_project_invitation_role"),
        Index("ix_project_invitation_project", "organization_id", "project_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AlertIngestKey(Base):
    __tablename__ = "alert_ingest_keys"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_alert_key_project_name"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OTLPIngestCredential(Base):
    __tablename__ = "otlp_ingest_credentials"
    __table_args__ = (CheckConstraint("trust_classification IN ('pending_review','production','synthetic_lab')",
                                      name="ck_otlp_credential_trust_classification"),
                      UniqueConstraint("project_id", "name", name="uq_otlp_credential_project_name"),
                      Index("ix_otlp_ingest_credentials_project_id", "project_id"))
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    trust_classification: Mapped[str] = mapped_column(
        String(30), nullable=False, default="synthetic_lab", server_default="synthetic_lab",
    )
    trust_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trust_reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    trust_review_note: Mapped[str | None] = mapped_column(String(500))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OTLPIngestCredentialTrustEvent(Base):
    __tablename__ = "otlp_ingest_credential_trust_events"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('created_production','created_synthetic_lab','approved_production')",
            name="ck_otlp_credential_trust_event_decision",
        ),
        Index("ix_otlp_credential_trust_events_credential_created",
              "credential_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    credential_id: Mapped[UUID] = mapped_column(
        ForeignKey("otlp_ingest_credentials.id", ondelete="CASCADE"), nullable=False,
    )
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decision: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("organization_id", "provider", "external_id", name="uq_alert_provider_external"),
        CheckConstraint("status IN ('active','acknowledged','resolved')", name="ck_alert_status"),
        Index("ix_alert_project_received", "organization_id", "project_id", "received_at"),
        Index("ix_alert_fingerprint_active", "project_id", "component_id", "fingerprint", "status"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    component_id: Mapped[UUID] = mapped_column(ForeignKey("components.id", ondelete="CASCADE"), nullable=False)
    incident_id: Mapped[UUID | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    external_id: Mapped[str] = mapped_column(String(300), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    severity: Mapped[str] = mapped_column(String(30), nullable=False, default="warning")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    acknowledged_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class FollowUp(Base):
    __tablename__ = "follow_ups"
    __table_args__ = (
        CheckConstraint("status IN ('open','in_progress','done','cancelled')", name="ck_followup_status"),
        Index("ix_followups_project_status", "organization_id", "project_id", "status", "due_at"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
    assignee_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (Index("ix_incidents_org_created", "organization_id", "created_at"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Component(Base):
    __tablename__ = "components"
    __table_args__ = (UniqueConstraint("project_id", "external_id"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    environment: Mapped[str] = mapped_column(String(100), nullable=False, default="production")
    region: Mapped[str | None] = mapped_column(String(100))
    attributes: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class EvidenceRecord(Base):
    __tablename__ = "evidence_records"
    __table_args__ = (
        Index("ix_evidence_org_observed", "organization_id", "observed_at"),
        Index("ix_evidence_scoped_observed", "organization_id", "component_id", "environment", "region", "observed_at"),
        CheckConstraint("authority IN ('authoritative','corroborated','unverified','synthetic')", name="ck_evidence_authority"),
        CheckConstraint("source_kind IN ('provider','human','llm','synthetic')", name="ck_evidence_source_kind"),
        CheckConstraint("authority != 'authoritative' OR (source_kind = 'provider' AND verified_at IS NOT NULL)", name="ck_authoritative_evidence_provenance"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="ck_evidence_confidence_range"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    incident_id: Mapped[UUID | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"), index=True)
    component_id: Mapped[UUID | None] = mapped_column(ForeignKey("components.id", ondelete="SET NULL"), index=True)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(500), nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    authority: Mapped[str] = mapped_column(String(30), nullable=False, default="unverified")
    source_kind: Mapped[str] = mapped_column(String(30), nullable=False, default="human")
    environment: Mapped[str | None] = mapped_column(String(100))
    region: Mapped[str | None] = mapped_column(String(100))
    source_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float)
    content_hash: Mapped[str | None] = mapped_column(String(64))


class ArchitectureEvent(Base):
    __tablename__ = "architecture_events"
    __table_args__ = (
        Index("ix_arch_events_scope_valid", "organization_id", "component_id", "environment", "region", "valid_from", "sequence_no"),
        Index("ix_arch_events_scope_recorded", "organization_id", "component_id", "environment", "region", "recorded_at"),
        CheckConstraint(
            "event_kind IN ('attribute_set','attribute_removed','dependency_added','dependency_removed','identity_changed')",
            name="ck_arch_event_kind",
        ),
        CheckConstraint(
            "(event_kind IN ('attribute_set','attribute_removed') AND attribute_path IS NOT NULL) OR "
            "(event_kind IN ('dependency_added','dependency_removed') AND related_component_id IS NOT NULL) OR "
            "(event_kind = 'identity_changed' AND identity_value IS NOT NULL)",
            name="ck_arch_event_payload_shape",
        ),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    component_id: Mapped[UUID] = mapped_column(ForeignKey("components.id", ondelete="RESTRICT"), nullable=False)
    environment: Mapped[str] = mapped_column(String(100), nullable=False)
    region: Mapped[str | None] = mapped_column(String(100))
    event_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    attribute_path: Mapped[str | None] = mapped_column(String(300))
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSONB)
    related_component_id: Mapped[UUID | None] = mapped_column(ForeignKey("components.id", ondelete="RESTRICT"))
    identity_value: Mapped[str | None] = mapped_column(String(300))
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)
    sequence_no: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)
    supersedes_event_id: Mapped[UUID | None] = mapped_column(ForeignKey("architecture_events.id", ondelete="RESTRICT"))
    evidence_id: Mapped[UUID] = mapped_column(ForeignKey("evidence_records.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)


class Remediation(Base):
    __tablename__ = "remediations"
    __table_args__ = (
        Index("ix_remediations_org_project", "organization_id", "project_id"),
        Index(
            "ix_remediations_search",
            text(
                "to_tsvector('english'::regconfig, "
                "(title::text || ' '::text) || strategy)"
            ),
            postgresql_using="gin",
        ),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    strategy: Mapped[str] = mapped_column(Text, nullable=False)
    root_cause_confidence: Mapped[float | None] = mapped_column(Float)
    historical_success_rate: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)


class OperationalAssumption(Base):
    __tablename__ = "operational_assumptions"
    __table_args__ = (
        Index("ix_assumptions_remediation_component", "remediation_id", "component_id"),
        CheckConstraint("origin IN ('explicit','implicit')", name="ck_assumption_origin"),
        CheckConstraint("lifecycle_status IN ('candidate','evidence_linked','corroborated','accepted','rejected')", name="ck_assumption_lifecycle"),
        CheckConstraint("predicate_target IN ('attribute','dependency')", name="ck_assumption_target"),
        CheckConstraint("operator IN ('equals','not_equals','in','exists','absent')", name="ck_assumption_operator"),
        CheckConstraint("freshness_ttl_seconds > 0", name="ck_assumption_ttl_positive"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    remediation_id: Mapped[UUID] = mapped_column(ForeignKey("remediations.id", ondelete="CASCADE"), nullable=False)
    component_id: Mapped[UUID] = mapped_column(ForeignKey("components.id", ondelete="RESTRICT"), nullable=False)
    environment: Mapped[str] = mapped_column(String(100), nullable=False)
    region: Mapped[str | None] = mapped_column(String(100))
    precondition_key: Mapped[str] = mapped_column(String(100), nullable=False)
    origin: Mapped[str] = mapped_column(String(20), nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(String(30), nullable=False, default="candidate")
    predicate_target: Mapped[str] = mapped_column(String(20), nullable=False)
    attribute_path: Mapped[str | None] = mapped_column(String(300))
    related_component_id: Mapped[UUID | None] = mapped_column(ForeignKey("components.id", ondelete="RESTRICT"))
    operator: Mapped[str] = mapped_column(String(20), nullable=False)
    expected: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSONB)
    freshness_ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    required: Mapped[bool] = mapped_column(nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)


class AssumptionSource(Base):
    __tablename__ = "assumption_sources"
    __table_args__ = (
        CheckConstraint("evidence_id IS NOT NULL OR incident_id IS NOT NULL", name="ck_assumption_source_has_ref"),
        UniqueConstraint("assumption_id", "evidence_id", name="uq_assumption_source_evidence"),
        UniqueConstraint("assumption_id", "incident_id", name="uq_assumption_source_incident"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    assumption_id: Mapped[UUID] = mapped_column(ForeignKey("operational_assumptions.id", ondelete="CASCADE"), nullable=False)
    evidence_id: Mapped[UUID | None] = mapped_column(ForeignKey("evidence_records.id", ondelete="RESTRICT"))
    incident_id: Mapped[UUID | None] = mapped_column(ForeignKey("incidents.id", ondelete="RESTRICT"))
    source_ref: Mapped[str] = mapped_column(String(500), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)


class AssumptionLifecycleEvent(Base):
    __tablename__ = "assumption_lifecycle_events"
    __table_args__ = (Index("ix_assumption_lifecycle_history", "assumption_id", "recorded_at"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    assumption_id: Mapped[UUID] = mapped_column(ForeignKey("operational_assumptions.id", ondelete="RESTRICT"), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)


class VerificationResult(Base):
    __tablename__ = "verification_results"
    __table_args__ = (
        CheckConstraint("verdict IN ('APPLICABLE','CONTRADICTED','REQUIRES_REVALIDATION')", name="ck_verification_verdict"),
        Index("ix_verification_org_evaluated", "organization_id", "evaluated_at"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    remediation_id: Mapped[UUID] = mapped_column(ForeignKey("remediations.id", ondelete="RESTRICT"), nullable=False)
    component_id: Mapped[UUID] = mapped_column(ForeignKey("components.id", ondelete="RESTRICT"), nullable=False)
    incident_id: Mapped[UUID | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"))
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    environment: Mapped[str] = mapped_column(String(100), nullable=False)
    region: Mapped[str | None] = mapped_column(String(100))
    verdict: Mapped[str] = mapped_column(String(30), nullable=False)
    explanation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(50), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InvestigationRun(Base):
    """Tenant-scoped, auditable result of one incident investigation."""
    __tablename__ = "investigation_runs"
    __table_args__ = (
        Index("ix_investigations_org_created", "organization_id", "created_at"),
        CheckConstraint("status IN ('completed','failed')", name="ck_investigation_status"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False)
    component_id: Mapped[UUID] = mapped_column(ForeignKey("components.id", ondelete="CASCADE"), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    report: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)


class InvestigationJob(Base):
    __tablename__ = "investigation_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','completed','failed')", name="ck_investigation_job_status"),
        Index("ix_investigation_jobs_queue", "status", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False)
    component_id: Mapped[UUID] = mapped_column(ForeignKey("components.id", ondelete="CASCADE"), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    request: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(String(1000))
    investigation_id: Mapped[UUID | None] = mapped_column(ForeignKey("investigation_runs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class IncidentOutcome(Base):
    """Confirmed incident learning, durably recorded before external memory retention."""
    __tablename__ = "incident_outcomes"
    __table_args__ = (
        UniqueConstraint("organization_id", "incident_id", name="uq_outcome_org_incident"),
        Index("ix_outcomes_org_confirmed", "organization_id", "confirmed_at"),
        CheckConstraint("memory_status IN ('pending','processing','retained','not_configured','failed')", name="ck_outcome_memory_status"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False)
    component_id: Mapped[UUID] = mapped_column(ForeignKey("components.id", ondelete="CASCADE"), nullable=False)
    confirmed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    root_cause: Mapped[str] = mapped_column(Text, nullable=False)
    remediation: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    lessons: Mapped[str] = mapped_column(Text, nullable=False, default="")
    memory_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    memory_id: Mapped[str | None] = mapped_column(String(300))
    memory_error: Mapped[str | None] = mapped_column(String(1000))
    memory_attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    memory_next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    memory_processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    memory_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), onupdate=func.now(), nullable=False,
    )
    memory_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    structured_memory: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)
    memory_attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IncidentOutcomeVersion(Base):
    """Append-only snapshots of corrections to confirmed operational memory."""
    __tablename__ = "incident_outcome_versions"
    __table_args__ = (
        UniqueConstraint("outcome_id", "version", name="uq_outcome_memory_version"),
        Index("ix_outcome_versions_scope", "organization_id", "project_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    outcome_id: Mapped[UUID] = mapped_column(ForeignKey("incident_outcomes.id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    change_reason: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)


class MemoryConflict(Base):
    """Auditable deterministic Memory Critic findings awaiting human resolution."""
    __tablename__ = "memory_conflicts"
    __table_args__ = (
        CheckConstraint("status IN ('open','resolved','reverification_requested')", name="ck_memory_conflict_status"),
        UniqueConstraint("organization_id", "project_id", "fingerprint", name="uq_memory_conflict_fingerprint"),
        Index("ix_memory_conflicts_scope_status", "organization_id", "project_id", "status", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    conflict_type: Mapped[str] = mapped_column(String(50), nullable=False)
    memory_ids: Mapped[list] = mapped_column(JSONB, nullable=False)
    finding: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="open", server_default="open")
    resolution_note: Mapped[str | None] = mapped_column(Text)
    selected_outcome_id: Mapped[UUID | None] = mapped_column(ForeignKey("incident_outcomes.id", ondelete="SET NULL"))
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), onupdate=func.now(), nullable=False)


class RemediationEffectiveness(Base):
    """Human-recorded execution plus evidence-backed remediation outcome."""
    __tablename__ = "remediation_effectiveness"
    __table_args__ = (
        CheckConstraint("effectiveness IN ('unverified','effective','partially_effective','ineffective','regressed')",
                        name="ck_remediation_effectiveness_class"),
        CheckConstraint("recovery_status IN ('unverified','recovered','not_recovered','unknown')",
                        name="ck_remediation_recovery_status"),
        CheckConstraint(
            "effectiveness = 'unverified' OR (verified_at IS NOT NULL AND verified_by IS NOT NULL "
            "AND review_note IS NOT NULL AND length(btrim(review_note)) >= 8 "
            "AND jsonb_typeof(evidence_ids) = 'array' AND jsonb_array_length(evidence_ids) > 0)",
            name="ck_remediation_effectiveness_review_provenance",
        ),
        Index("ix_remediation_effectiveness_scope", "organization_id", "project_id", "applied_at"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    remediation_id: Mapped[UUID] = mapped_column(ForeignKey("remediations.id", ondelete="RESTRICT"), nullable=False)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False)
    component_id: Mapped[UUID] = mapped_column(ForeignKey("components.id", ondelete="RESTRICT"), nullable=False)
    recorded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    verified_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification_method: Mapped[str | None] = mapped_column(String(100))
    review_note: Mapped[str | None] = mapped_column(Text)
    evidence_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    before_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    after_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    recovery_status: Mapped[str] = mapped_column(String(40), nullable=False, default="unverified", server_default="unverified")
    recurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recurrence_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    recurrence_observed_through: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recurrence_evidence_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    recurrence_reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    recurrence_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    time_to_recovery_seconds: Mapped[int | None] = mapped_column(Integer)
    effectiveness: Mapped[str] = mapped_column(String(40), nullable=False, default="unverified", server_default="unverified")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)
