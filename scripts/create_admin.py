#!/usr/bin/env python3
"""Bootstrap the first platform admin user (idempotent)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or verify a platform admin user.")
    parser.add_argument("--email", required=True, help="Admin email address")
    parser.add_argument("--password", required=True, help="Admin password")
    parser.add_argument("--display-name", default=None, help="Optional display name")
    parser.add_argument(
        "--no-force-change",
        action="store_true",
        default=False,
        help="Local dev only: do not require password change on first login.",
    )
    args = parser.parse_args()

    from local_rag.db.postgres import is_postgres_store_enabled
    from local_rag.security.user_store import create_user, get_user_by_email

    if not is_postgres_store_enabled():
        print(
            "PROJECT_STORE=postgres and DATABASE_URL must be set.",
            file=sys.stderr,
        )
        return 1

    existing = get_user_by_email(args.email)
    if existing is not None:
        print(f"User already exists: {existing.email} ({existing.id})")
        return 0

    must_change = not bool(args.no_force_change)
    user = create_user(
        args.email,
        args.password,
        display_name=args.display_name,
        is_platform_admin=True,
        must_change_password=must_change,
    )
    if must_change:
        print(f"Created platform admin: {user.email} ({user.id}) [password change required at first login]")
    else:
        print(f"Created platform admin: {user.email} ({user.id}) [local-dev: no forced password change]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
