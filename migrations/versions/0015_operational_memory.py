"""Add structured operational memory, retry state and review records."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0015_operational_memory"
down_revision = "0014_access_admin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_outcome_memory_status", "incident_outcomes", type_="check")
    op.create_check_constraint(
        "ck_outcome_memory_status", "incident_outcomes",
        "memory_status IN ('pending','processing','retained','not_configured','failed')",
    )
    op.add_column("incident_outcomes", sa.Column(
        "memory_attempt_count", sa.Integer(), server_default="0", nullable=False,
    ))
    op.add_column("incident_outcomes", sa.Column("memory_next_attempt_at", sa.DateTime(timezone=True)))
    op.add_column("incident_outcomes", sa.Column("memory_processing_started_at", sa.DateTime(timezone=True)))
    op.add_column("incident_outcomes", sa.Column(
        "memory_updated_at", sa.DateTime(timezone=True),
        server_default=sa.text("clock_timestamp()"), nullable=False,
    ))
    op.add_column("incident_outcomes", sa.Column(
        "memory_version", sa.Integer(), server_default="1", nullable=False,
    ))
    op.add_column("incident_outcomes", sa.Column(
        "structured_memory", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False,
    ))
    op.execute("""
        UPDATE incident_outcomes o
        SET structured_memory = jsonb_build_object(
            'record_type', 'confirmed_incident_experience',
            'memory_id', o.id::text,
            'organization_id', o.organization_id::text,
            'project_id', o.project_id::text,
            'component_id', o.component_id::text,
            'incident_id', o.incident_id::text,
            'outcome_id', o.id::text,
            'root_cause', o.root_cause,
            'symptoms', COALESCE(NULLIF(i.description, ''), NULL),
            'evidence_ids', COALESCE((
                SELECT jsonb_agg(e.id::text ORDER BY e.observed_at)
                FROM evidence_records e
                WHERE e.organization_id = o.organization_id
                  AND e.incident_id = o.incident_id
                  AND (e.component_id IS NULL OR e.component_id = o.component_id)
            ), '[]'::jsonb),
            'architecture_fingerprint', NULL,
            'architecture_version', NULL,
            'assumptions', '[]'::jsonb,
            'remediation', o.remediation,
            'verification_method', NULL,
            'outcome', o.outcome,
            'lessons', o.lessons,
            'confidence', NULL,
            'confirmed_at', o.confirmed_at,
            'created_at', o.confirmed_at,
            'updated_at', o.confirmed_at,
            'memory_version', 1,
            'source', 'postgresql_incident_outcome',
            'provenance', jsonb_build_object('outcome_id', o.id::text, 'incident_id', o.incident_id::text)
        ), memory_attempt_count = CASE WHEN o.memory_attempted_at IS NULL THEN 0 ELSE 1 END
        FROM incidents i
        WHERE i.id = o.incident_id
    """)

    op.create_table(
        "incident_outcome_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("outcome_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("incident_outcomes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("change_reason", sa.Text(), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
        sa.UniqueConstraint("outcome_id", "version", name="uq_outcome_memory_version"),
    )
    op.create_index("ix_outcome_versions_scope", "incident_outcome_versions",
                    ["organization_id", "project_id", "created_at"])
    op.execute("""
        INSERT INTO incident_outcome_versions
            (id, outcome_id, organization_id, project_id, version, snapshot, change_reason, actor_user_id)
        SELECT gen_random_uuid(), id, organization_id, project_id, 1, structured_memory,
               'Initial structured snapshot backfilled from the confirmed PostgreSQL outcome', confirmed_by
        FROM incident_outcomes
    """)

    op.create_table(
        "memory_conflicts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("conflict_type", sa.String(50), nullable=False),
        sa.Column("memory_ids", postgresql.JSONB(), nullable=False),
        sa.Column("finding", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(40), server_default="open", nullable=False),
        sa.Column("resolution_note", sa.Text()),
        sa.Column("selected_outcome_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("incident_outcomes.id", ondelete="SET NULL")),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
        sa.CheckConstraint("status IN ('open','resolved','reverification_requested')", name="ck_memory_conflict_status"),
        sa.UniqueConstraint("organization_id", "project_id", "fingerprint", name="uq_memory_conflict_fingerprint"),
    )
    op.create_index("ix_memory_conflicts_scope_status", "memory_conflicts",
                    ["organization_id", "project_id", "status", "created_at"])

    op.create_table(
        "remediation_effectiveness",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("remediation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("remediations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("incident_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("component_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("components.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("recorded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("verification_method", sa.String(100)),
        sa.Column("evidence_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("before_metrics", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("after_metrics", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("recovery_status", sa.String(40), server_default="unverified", nullable=False),
        sa.Column("recurred_at", sa.DateTime(timezone=True)),
        sa.Column("time_to_recovery_seconds", sa.Integer()),
        sa.Column("effectiveness", sa.String(40), server_default="unverified", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
        sa.CheckConstraint("effectiveness IN ('unverified','effective','partially_effective','ineffective','regressed')",
                           name="ck_remediation_effectiveness_class"),
    )
    op.create_index("ix_remediation_effectiveness_scope", "remediation_effectiveness",
                    ["organization_id", "project_id", "applied_at"])


def downgrade() -> None:
    op.drop_index("ix_remediation_effectiveness_scope", table_name="remediation_effectiveness")
    op.drop_table("remediation_effectiveness")
    op.drop_index("ix_memory_conflicts_scope_status", table_name="memory_conflicts")
    op.drop_table("memory_conflicts")
    op.drop_index("ix_outcome_versions_scope", table_name="incident_outcome_versions")
    op.drop_table("incident_outcome_versions")
    op.drop_column("incident_outcomes", "structured_memory")
    op.drop_column("incident_outcomes", "memory_version")
    op.drop_column("incident_outcomes", "memory_updated_at")
    op.drop_column("incident_outcomes", "memory_processing_started_at")
    op.drop_column("incident_outcomes", "memory_next_attempt_at")
    op.drop_column("incident_outcomes", "memory_attempt_count")
    op.drop_constraint("ck_outcome_memory_status", "incident_outcomes", type_="check")
    op.create_check_constraint(
        "ck_outcome_memory_status", "incident_outcomes",
        "memory_status IN ('pending','retained','not_configured','failed')",
    )
