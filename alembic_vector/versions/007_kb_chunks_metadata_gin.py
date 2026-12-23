"""GIN index on kb_chunks.metadata and legacy metadata normalization.

Revision ID: 007
Revises: 006
Create Date: 2026-12-23

"""

from typing import Sequence, Union

from alembic import op

revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE kb_chunks
        SET metadata = jsonb_set(metadata, '{type}', to_jsonb(lower(metadata->>'type')))
        WHERE metadata ? 'type'
          AND metadata->>'type' <> lower(metadata->>'type')
        """
    )
    op.execute(
        """
        UPDATE kb_chunks
        SET metadata = jsonb_set(
            metadata,
            '{absent_in}',
            to_jsonb(ARRAY(
                SELECT btrim(part)
                FROM unnest(string_to_array(metadata->>'absent_in', ',')) AS part
                WHERE btrim(part) <> ''
            ))
        )
        WHERE jsonb_typeof(metadata->'absent_in') = 'string'
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_kb_chunks_metadata_gin "
        "ON kb_chunks USING GIN (metadata)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_kb_chunks_metadata_gin")
