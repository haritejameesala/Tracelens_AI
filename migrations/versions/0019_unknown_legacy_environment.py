"""Stop attributing current component environments to legacy outcomes."""

from alembic import op

revision = "0019_legacy_env_unknown"
down_revision = "0018_effectiveness_prov"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE incident_outcomes
        SET structured_memory = structured_memory || jsonb_build_object('environment', NULL)
        WHERE structured_memory->>'architecture_fingerprint' IS NULL
          AND structured_memory->'architecture_snapshot' = '{}'::jsonb
          AND memory_version = 1
    """)
    op.execute("""
        UPDATE incident_outcome_versions v
        SET snapshot = snapshot || jsonb_build_object('environment', NULL)
        FROM incident_outcomes o
        WHERE v.outcome_id = o.id AND v.organization_id = o.organization_id
          AND v.project_id = o.project_id AND v.version = 1
          AND o.structured_memory->>'architecture_fingerprint' IS NULL
          AND o.structured_memory->'architecture_snapshot' = '{}'::jsonb
          AND o.memory_version = 1
    """)


def downgrade() -> None:
    # The former environment value was copied from the current component row and
    # cannot be safely restored as historical fact.
    pass
