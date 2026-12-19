"""Persist the human evidence-review note for remediation effectiveness."""

from alembic import op
import sqlalchemy as sa

revision = "0016_effectiveness_review_note"
down_revision = "0015_operational_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("remediation_effectiveness", sa.Column("review_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("remediation_effectiveness", "review_note")
