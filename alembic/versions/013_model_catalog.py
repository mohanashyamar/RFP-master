"""Global model catalog (Postgres source of truth).

Revision ID: 013
Revises: 012
Create Date: 2026-06-12

Note: model_stacks was removed — see docs/REMOVE_SEARCH_STACKS.md (015 drops it on
legacy DBs that ran an earlier 013 revision).
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "013"
down_revision: Union[str, None] = "012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            CREATE TYPE model_class AS ENUM (
                'offline_embedding',
                'offline_reranking',
                'offline_llm',
                'online_llm'
            );
        EXCEPTION
            WHEN duplicate_object THEN NULL;
        END $$
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            CREATE TYPE model_status AS ENUM (
                'pending',
                'downloading',
                'active',
                'failed',
                'deactivated'
            );
        EXCEPTION
            WHEN duplicate_object THEN NULL;
        END $$
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS model_catalog (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            repo_id TEXT NOT NULL,
            display_name TEXT NOT NULL,
            model_class model_class NOT NULL,
            status model_status NOT NULL DEFAULT 'pending',
            download_pct SMALLINT NOT NULL DEFAULT 0,
            error_message TEXT,
            local_dir TEXT,
            base_url TEXT,
            api_key_enc TEXT,
            provider_tag TEXT,
            embedding_dim INT,
            max_tokens INT,
            query_style TEXT DEFAULT 'plain',
            embedding_family TEXT,
            tags JSONB NOT NULL DEFAULT '[]'::jsonb,
            hf_downloads INT,
            hf_likes INT,
            cloud_inference_provider TEXT,
            cloud_model_id TEXT,
            compatible_rerankers JSONB NOT NULL DEFAULT '[]'::jsonb,
            endpoint TEXT,
            recommended_chunk_tokens INT,
            recommended_overlap_tokens INT,
            rerank_passage_tokens INT,
            min_recommended_ram_gb DOUBLE PRECISION,
            block_on_insufficient_hardware BOOLEAN NOT NULL DEFAULT false,
            tier TEXT NOT NULL DEFAULT 'curated',
            provider TEXT NOT NULL DEFAULT 'local',
            role TEXT NOT NULL DEFAULT 'embedding',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            activated_at TIMESTAMPTZ,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_model_catalog_repo_class
        ON model_catalog (repo_id, model_class)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_model_catalog_status_class
        ON model_catalog (status, model_class)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS model_catalog")
    op.execute("DROP TYPE IF EXISTS model_status")
    op.execute("DROP TYPE IF EXISTS model_class")
