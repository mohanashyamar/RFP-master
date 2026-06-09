"""Postgres durable rate limit backend."""

from __future__ import annotations

from datetime import UTC, datetime

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


class PostgresRateLimitBackend:
    def increment(self, bucket_key: str, window_minute: int) -> int:
        if not is_postgres_store_enabled():
            raise RuntimeError("Postgres rate limit backend requires DATABASE_URL.")
        window_start = datetime.fromtimestamp(window_minute * 60, tz=UTC)
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            row = conn.execute(
                """
                INSERT INTO rate_limit_buckets (bucket_key, window_start, count)
                VALUES (%s, %s, 1)
                ON CONFLICT (bucket_key, window_start)
                DO UPDATE SET count = rate_limit_buckets.count + 1
                RETURNING count
                """,
                (bucket_key, window_start),
            ).fetchone()
            conn.commit()
        return int(row[0]) if row else 1
