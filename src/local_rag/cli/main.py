"""Console script: local-rag init | ingest | status."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import typer

app = typer.Typer(no_args_is_help=True, add_completion=False)
ROOT = Path(__file__).resolve().parent.parent.parent.parent
TEMPLATES = ROOT / "templates" / "app"


@app.command("init")
def init_app(name: str) -> None:
    """Scaffold apps/<name>/ from templates."""
    dest = ROOT / "apps" / name
    if dest.exists():
        typer.echo(f"Already exists: {dest}")
        raise typer.Exit(1)
    if not TEMPLATES.is_dir():
        typer.echo(f"Template missing: {TEMPLATES}")
        raise typer.Exit(1)
    shutil.copytree(TEMPLATES, dest)
    from local_rag.project.app_scaffold import (
        assert_scaffold_fully_substituted,
        normalize_app_id,
        substitute_app_placeholders,
    )

    app_id = normalize_app_id(name)
    substitute_app_placeholders(dest, app_id)
    assert_scaffold_fully_substituted(dest)
    typer.echo(f"Created {dest}")
    typer.echo("Next: copy .env.example to .env, add documents under data/, run: local-rag ingest --path ./data")


@app.command("ingest")
def ingest_cmd(
    path: Path = typer.Option(..., "--path", help="Folder or file to ingest"),
    clean: bool = typer.Option(False, "--clean", help="Wipe collection before ingest"),
) -> None:
    from local_rag.ingest.pipeline import IngestPipeline
    from local_rag.runtime.bootstrap import bootstrap_runtime

    bootstrap_runtime(apply_active_project=True)
    target = path.resolve()
    if target.is_dir():
        files = [str(p) for p in sorted(target.rglob("*")) if p.is_file()]
    else:
        files = [str(target)]
    IngestPipeline.from_env().run(files, clean_first=clean)
    typer.echo(f"Ingested {len(files)} path(s)")


connectors_app = typer.Typer(help="Pull documents from external sources into ingest staging.")
app.add_typer(connectors_app, name="connector")


@connectors_app.command("folder")
def connector_folder_cmd(
    source: Path = typer.Option(..., "--source", help="Folder to read documents from"),
    staging: Path = typer.Option(
        ...,
        "--staging",
        help="Flat directory where files are copied before ingest (e.g. projects/<id>/uploads)",
    ),
    clean: bool = typer.Option(False, "--clean", help="Wipe collection before ingest"),
) -> None:
    """Copy supported files from --source into --staging and run ingest."""
    from local_rag.ingest.connectors.local_folder import run_local_folder_connector

    staged = run_local_folder_connector(source, staging, clean_first=clean)
    typer.echo(f"Connector staged and ingested {len(staged)} file(s)")


workspace_app = typer.Typer(help="Workspace structure operations.")
app.add_typer(workspace_app, name="workspace")


@workspace_app.command("sync-projects")
def workspace_sync_projects_cmd() -> None:
    """Add collection nodes for projects missing from workspace.yaml."""
    from local_rag.workspace.sync_projects import sync_projects_into_workspace

    result = sync_projects_into_workspace()
    typer.echo(
        f"Workspace sync: added={result['added']} skipped={result['skipped']} "
        f"total_nodes={result['total_nodes']}"
    )


@app.command("status")
def status_cmd() -> None:
    from local_rag.engine import RetrievalEngine
    from local_rag.runtime.bootstrap import bootstrap_runtime

    bootstrap_runtime(apply_active_project=True)
    engine = RetrievalEngine.from_env()
    if not engine.bootstrap():
        typer.echo("Engine not ready — check logs and vector DB path.")
        raise typer.Exit(1)
    kb = engine.status()
    typer.echo(f"ready={kb.ready} chunks={kb.chunk_count} db={kb.db_path}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
