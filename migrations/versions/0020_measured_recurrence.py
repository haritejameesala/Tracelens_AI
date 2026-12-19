"""Persist scoped recurrence observation windows and evidence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0020_measured_recurrence"
down_revision = "0019_legacy_env_unknown"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("remediation_effectiveness", sa.Column(
        "recurrence_window_days", sa.Integer(), server_default="30", nullable=False,
    ))
    op.add_column("remediation_effectiveness", sa.Column(
        "recurrence_observed_through", sa.DateTime(timezone=True), nullable=True,
    ))
    op.add_column("remediation_effectiveness", sa.Column(
        "recurrence_evidence_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False,
    ))
    op.add_column("remediation_effectiveness", sa.Column(
        "recurrence_reviewed_by", postgresql.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    ))
    op.add_column("remediation_effectiveness", sa.Column(
        "recurrence_reviewed_at", sa.DateTime(timezone=True), nullable=True,
    ))


def downgrade() -> None:
    op.drop_column("remediation_effectiveness", "recurrence_reviewed_at")
    op.drop_column("remediation_effectiveness", "recurrence_reviewed_by")
    op.drop_column("remediation_effectiveness", "recurrence_evidence_ids")
    op.drop_column("remediation_effectiveness", "recurrence_observed_through")
    op.drop_column("remediation_effectiveness", "recurrence_window_days")
