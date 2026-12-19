"""Complete the scoped structured-memory backfill for legacy outcomes."""

from alembic import op

revision = "0017_memory_snapshot"
down_revision = "0016_effectiveness_review_note"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE incident_outcomes o
        SET structured_memory = (structured_memory - 'symptoms') || jsonb_build_object(
            'title', i.title,
            'environment', c.environment,
            'symptoms', CASE WHEN NULLIF(i.description, '') IS NULL
                THEN '[]'::jsonb ELSE jsonb_build_array(i.description) END,
            'evidence_ids', COALESCE((
                SELECT jsonb_agg(e.id::text ORDER BY e.observed_at, e.id)
                FROM evidence_records e
                WHERE e.organization_id = o.organization_id
                  AND e.incident_id = o.incident_id
                  AND (e.component_id IS NULL OR EXISTS (
                      SELECT 1 FROM components ec
                      WHERE ec.id = e.component_id
                        AND ec.organization_id = o.organization_id
                        AND ec.project_id = o.project_id
                  ))
            ), '[]'::jsonb),
            'architecture_snapshot', '{}'::jsonb,
            'updated_at', o.confirmed_at
        )
        FROM incidents i, components c
        WHERE i.id = o.incident_id AND i.organization_id = o.organization_id
          AND i.project_id = o.project_id
          AND c.id = o.component_id AND c.organization_id = o.organization_id
          AND c.project_id = o.project_id
    """)
    op.execute("""
        UPDATE incident_outcome_versions v
        SET snapshot = o.structured_memory
        FROM incident_outcomes o
        WHERE v.outcome_id = o.id AND v.organization_id = o.organization_id
          AND v.project_id = o.project_id AND v.version = 1
    """)


def downgrade() -> None:
    # The compatibility backfill is intentionally not reversed: removing fields
    # would make already persisted API responses invalid, while no source data is lost.
    pass
