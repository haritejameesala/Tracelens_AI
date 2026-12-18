"""Require explicit review before legacy OTLP credentials are authoritative."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0013_otlp_trust_review"
down_revision = "0012_otlp_trust_class"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_otlp_credential_trust_classification",
                       "otlp_ingest_credentials", type_="check")
    op.add_column("otlp_ingest_credentials", sa.Column(
        "trust_reviewed_at", sa.DateTime(timezone=True), nullable=True,
    ))
    op.add_column("otlp_ingest_credentials", sa.Column(
        "trust_reviewed_by", postgresql.UUID(as_uuid=True), nullable=True,
    ))
    op.add_column("otlp_ingest_credentials", sa.Column(
        "trust_review_note", sa.String(length=500), nullable=True,
    ))
    op.create_foreign_key(
        "fk_otlp_credential_trust_reviewed_by_users", "otlp_ingest_credentials", "users",
        ["trust_reviewed_by"], ["id"], ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_otlp_credential_trust_classification", "otlp_ingest_credentials",
        "trust_classification IN ('pending_review','production','synthetic_lab')",
    )
    op.create_table(
        "otlp_ingest_credential_trust_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("credential_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reviewer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("decision", sa.String(length=40), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["credential_id"], ["otlp_ingest_credentials.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewer_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "decision IN ('created_production','created_synthetic_lab','approved_production')",
            name="ck_otlp_credential_trust_event_decision",
        ),
    )
    op.create_index("ix_otlp_credential_trust_events_credential_created",
                    "otlp_ingest_credential_trust_events", ["credential_id", "created_at"])
    # 0012 upgraded every legacy credential to production. Treat every currently
    # production-classified credential as legacy/unreviewed; never infer approval
    # from its name, age, resource attributes, or lack of a synthetic marker.
    op.execute("""
        UPDATE otlp_ingest_credentials
        SET trust_classification = 'pending_review', trust_reviewed_at = NULL,
            trust_reviewed_by = NULL, trust_review_note = NULL
        WHERE trust_classification = 'production'
    """)


def downgrade() -> None:
    # Conservative downgrade: every production/pending credential becomes
    # synthetic before dropping review metadata, so an older application cannot
    # interpret an approved production classification without its audit proof.
    op.execute("UPDATE otlp_ingest_credentials SET trust_classification = 'synthetic_lab' "
               "WHERE trust_classification IN ('pending_review','production')")
    op.drop_index("ix_otlp_credential_trust_events_credential_created",
                  table_name="otlp_ingest_credential_trust_events")
    op.drop_table("otlp_ingest_credential_trust_events")
    op.drop_constraint("ck_otlp_credential_trust_classification",
                       "otlp_ingest_credentials", type_="check")
    op.drop_constraint("fk_otlp_credential_trust_reviewed_by_users",
                       "otlp_ingest_credentials", type_="foreignkey")
    op.drop_column("otlp_ingest_credentials", "trust_review_note")
    op.drop_column("otlp_ingest_credentials", "trust_reviewed_by")
    op.drop_column("otlp_ingest_credentials", "trust_reviewed_at")
    op.create_check_constraint(
        "ck_otlp_credential_trust_classification", "otlp_ingest_credentials",
        "trust_classification IN ('production','synthetic_lab')",
    )
