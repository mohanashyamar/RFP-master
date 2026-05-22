"""Upload size limits for product and bench routes."""

from __future__ import annotations

import os

MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))
