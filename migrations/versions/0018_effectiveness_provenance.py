"""Enforce evidence and reviewer provenance for classified effectiveness."""

from alembic import op

revision = "0018_effectiveness_prov"
down_revision = "0017_memory_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_remediation_recovery_status", "remediation_effectiveness",
        "recovery_status IN ('unverified','recovered','not_recovered','unknown')",
    )
    op.create_check_constraint(
        "ck_remediation_effectiveness_review_provenance", "remediation_effectiveness",
        "effectiveness = 'unverified' OR (verified_at IS NOT NULL AND verified_by IS NOT NULL "
        "AND review_note IS NOT NULL AND length(btrim(review_note)) >= 8 "
        "AND jsonb_typeof(evidence_ids) = 'array' AND jsonb_array_length(evidence_ids) > 0)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_remediation_effectiveness_review_provenance",
                       "remediation_effectiveness", type_="check")
    op.drop_constraint("ck_remediation_recovery_status", "remediation_effectiveness", type_="check")
