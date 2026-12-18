"""Transactional PostgreSQL test of the legacy OTLP trust backfill."""

import importlib
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text

from backend.database import engine


def test_legacy_production_credential_is_pending_after_0013_backfill():
    assert engine.dialect.name == "postgresql"
    migration_0012 = importlib.import_module(
        "migrations.versions.0012_otlp_credential_trust_classification",
    )
    migration_0013 = importlib.import_module(
        "migrations.versions.0013_conservative_otlp_trust_review",
    )
    organization_id, project_id, credential_id, approved_id = uuid4(), uuid4(), uuid4(), uuid4()
    schema_name = f"otlp_trust_test_{uuid4().hex}"

    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            # An isolated schema shadows the product tables; all test DDL/DML is
            # rolled back with this connection and cannot alter public objects.
            connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            connection.execute(text(f'SET LOCAL search_path TO "{schema_name}"'))
            connection.execute(text("CREATE TABLE organizations (id uuid PRIMARY KEY)"))
            connection.execute(text("CREATE TABLE projects (id uuid PRIMARY KEY)"))
            connection.execute(text("CREATE TABLE users (id uuid PRIMARY KEY)"))
            connection.execute(text("""
                CREATE TABLE otlp_ingest_credentials (
                    id uuid PRIMARY KEY,
                    organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                    project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    name varchar(100) NOT NULL,
                    token_hash varchar(64) NOT NULL UNIQUE,
                    expires_at timestamptz NOT NULL,
                    revoked_at timestamptz NULL,
                    created_by uuid NULL REFERENCES users(id) ON DELETE SET NULL,
                    created_at timestamptz NOT NULL DEFAULT now(),
                    CONSTRAINT uq_otlp_credential_project_name UNIQUE (project_id, name)
                )
            """))
            connection.execute(text("INSERT INTO organizations (id) VALUES (:id)"), {"id": organization_id})
            connection.execute(text("INSERT INTO projects (id) VALUES (:id)"), {"id": project_id})
            connection.execute(text("""
                INSERT INTO otlp_ingest_credentials
                    (id, organization_id, project_id, name, token_hash, expires_at, revoked_at)
                VALUES (:id, :org, :project, 'legacy-before-0012', :hash,
                        now() + interval '30 days', now() - interval '1 day')
            """), {"id": credential_id, "org": organization_id, "project": project_id,
                  "hash": "a" * 64})
            preserved_before = connection.execute(text("""
                SELECT token_hash, expires_at, revoked_at, organization_id, project_id
                FROM otlp_ingest_credentials WHERE id=:id
            """), {"id": credential_id}).one()

            with Operations.context(MigrationContext.configure(connection)):
                migration_0012.upgrade()
            after_0012 = connection.execute(text(
                "SELECT trust_classification FROM otlp_ingest_credentials WHERE id=:id"),
                {"id": credential_id},
            ).scalar_one()
            assert after_0012 == "production"

            with Operations.context(MigrationContext.configure(connection)):
                migration_0013.upgrade()
            row = connection.execute(text("""
                SELECT trust_classification, trust_reviewed_at, trust_reviewed_by,
                       token_hash, expires_at, revoked_at, organization_id, project_id
                FROM otlp_ingest_credentials WHERE id=:id
            """), {"id": credential_id}).one()
            assert row.trust_classification == "pending_review"
            assert row.trust_reviewed_at is None and row.trust_reviewed_by is None
            assert tuple(row[3:]) == tuple(preserved_before)
            connection.execute(text("""
                INSERT INTO otlp_ingest_credentials
                    (id, organization_id, project_id, name, token_hash, expires_at,
                     trust_classification, trust_reviewed_at, trust_review_note)
                VALUES (:id, :org, :project, 'approved-after-0013', :hash,
                        now() + interval '30 days', 'production', now(), 'Reviewed and approved')
            """), {"id": approved_id, "org": organization_id, "project": project_id,
                  "hash": "b" * 64})

            with Operations.context(MigrationContext.configure(connection)):
                migration_0013.downgrade()
            after_downgrade = connection.execute(text(
                "SELECT trust_classification FROM otlp_ingest_credentials WHERE id IN (:legacy, :approved)"),
                {"legacy": credential_id, "approved": approved_id},
            ).scalars().all()
            assert after_downgrade == ["synthetic_lab", "synthetic_lab"]
        finally:
            transaction.rollback()
            connection.close()
