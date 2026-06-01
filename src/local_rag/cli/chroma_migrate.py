"""CLI: scan legacy Chroma collections for an org (migration reporting)."""

from __future__ import annotations

import json

import typer

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command("migrate-org")
def migrate_org_cmd(
    org_id: str = typer.Argument(..., help="Organization id"),
    no_provision: bool = typer.Option(
        False,
        "--no-provision",
        help="Skip Chroma tenant/database provisioning before scan",
    ),
) -> None:
    """Provision org Chroma (HTTP mode) and report legacy vs project collection chunk counts."""
    from local_rag.org.chroma_migrate import migrate_org_chroma_report

    report = migrate_org_chroma_report(org_id, provision=not no_provision)
    typer.echo(json.dumps(report, indent=2))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
