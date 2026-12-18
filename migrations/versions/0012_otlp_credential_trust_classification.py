"""Classify project-scoped OTLP ingestion credentials."""

from alembic import op
import sqlalchemy as sa

revision = "0012_otlp_trust_class"
down_revision = "0011_otlp_project_credentials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("otlp_ingest_credentials", sa.Column(
        "trust_classification", sa.String(length=30), nullable=True,
    ))
    # Existing credentials retain their previously configured ingestion behavior;
    # operators should review their source before rotating/classifying them.
    op.execute("UPDATE otlp_ingest_credentials SET trust_classification = 'production'")
    op.alter_column("otlp_ingest_credentials", "trust_classification", nullable=False,
                    server_default="synthetic_lab")
    op.create_check_constraint(
        "ck_otlp_credential_trust_classification", "otlp_ingest_credentials",
        "trust_classification IN ('production','synthetic_lab')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_otlp_credential_trust_classification", "otlp_ingest_credentials",
                       type_="check")
    op.drop_column("otlp_ingest_credentials", "trust_classification")
