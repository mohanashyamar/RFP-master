#!/usr/bin/env python3
"""Export config tier matrix markdown from the field registry."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from local_rag.core.config_registry import ALL_CONFIG_FIELDS, ConfigTier  # noqa: E402

DEFAULT_OUT = ROOT / "docs" / "config-tier-matrix.md"


def _tier_label(tier: ConfigTier) -> str:
    return tier.value


def render_matrix() -> str:
    lines = [
        "# Config tier matrix",
        "",
        "Generated from `src/local_rag/core/config_registry/`. "
        "Re-run `python scripts/export_config_matrix.py` after registry changes.",
        "",
        "| Env key | Tier | Manifest path | Settings save | API PUT | Manifest always emits | Live apply | Restart |",
        "|---------|------|---------------|---------------|---------|-------------------------|------------|---------|",
    ]
    for spec in sorted(ALL_CONFIG_FIELDS, key=lambda s: s.env_key):
        lines.append(
            "| {key} | {tier} | {manifest} | {save} | {api} | {always} | {live} | {restart} |".format(
                key=f"`{spec.env_key}`",
                tier=_tier_label(spec.tier),
                manifest=f"`{spec.manifest_path}`" if spec.manifest_path else "—",
                save="yes" if spec.settings_save else "—",
                api="yes" if spec.api_put_allowed else "—",
                always="yes" if spec.manifest_always_emits else "—",
                live="yes" if (spec.api_put_allowed and not spec.requires_restart) else "—",
                restart="yes" if spec.requires_restart else "—",
            )
        )
    lines.extend([
        "",
        "## Merge order",
        "",
        "1. Registry defaults (`BUILTIN_DEFAULTS`)",
        "2. Deployment profile (`CONFIG_PROFILE`)",
        "3. Process environment / repo-root `.env`",
        "4. Active project manifest (`kb.project.yaml`) — **wins** for overlapping keys",
        "",
        "## Settings UI",
        "",
        "The Settings page (`PUT /api/config`) persists `SETTINGS_SAVE_KEYS` to repo-root `.env` "
        "and reloads in-process when safe. Values are effective only when the active manifest "
        "does not override the same key.",
        "",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Output markdown path (default: {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 if output file differs from rendered matrix",
    )
    args = parser.parse_args()
    rendered = render_matrix()
    if args.check:
        if not args.out.is_file():
            print(f"missing {args.out}", file=sys.stderr)
            return 1
        if args.out.read_text(encoding="utf-8") != rendered:
            print(f"stale {args.out} — run export_config_matrix.py", file=sys.stderr)
            return 1
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(rendered, encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
