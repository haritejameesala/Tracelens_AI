"""Add revocation state for project invitations."""

from alembic import op
import sqlalchemy as sa

revision = "0014_access_admin"
down_revision = "0013_otlp_trust_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_invitations", sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # Downgrade forgets explicit invitation revocation history but does not alter
    # invitation acceptance or expiry records.
    op.drop_column("project_invitations", "revoked_at")
