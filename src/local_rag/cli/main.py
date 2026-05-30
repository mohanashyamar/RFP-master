"""Console script: local-rag init | ingest | search | generate | project | status."""

from __future__ import annotations

import asyncio
import json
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
    result = IngestPipeline.from_env().run(files, clean_first=clean)
    typer.echo(
        f"+{result.added} -{result.deleted} ={result.unchanged} "
        f"quarantined={result.quarantined} errors={len(result.errors)} "
        f"({len(files)} path(s), {result.elapsed_ms:.0f}ms)",
    )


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


@workspace_app.command("migrate")
def workspace_migrate_cmd() -> None:
    """Migrate workspace.yaml to schema v3 (multi-organization)."""
    from local_rag.workspace.migrate_v3 import migrate_workspace_file

    result = migrate_workspace_file()
    typer.echo(f"Workspace migrate: {result}")


@workspace_app.command("sync-projects")
def workspace_sync_projects_cmd(
    org_id: str = typer.Option("default", "--org-id", help="Organization to attach orphan projects under"),
    migrate_legacy: bool = typer.Option(
        False,
        "--migrate-legacy",
        help="After sync, copy per-project vector_db data into the org store",
    ),
) -> None:
    """Add collection nodes for projects missing from workspace.yaml."""
    from local_rag.workspace.sync_projects import sync_projects_into_workspace

    result = sync_projects_into_workspace(org_id=org_id, migrate_legacy=migrate_legacy)
    typer.echo(
        f"Workspace sync: added={result['added']} skipped={result['skipped']} "
        f"total_nodes={result['total_nodes']}"
    )
    if result.get("migrate"):
        m = result["migrate"]
        typer.echo(f"Migrate legacy: migrated={m.get('migrated', 0)} skipped={m.get('skipped', 0)}")


@workspace_app.command("migrate-org")
def workspace_migrate_org_cmd(
    org_id: str = typer.Argument(..., help="Organization id"),
) -> None:
    """Copy legacy per-project Chroma data into the org-unified vector store."""
    from local_rag.org.migrate import migrate_org_from_legacy
    from local_rag.workspace.loader import load_workspace

    if load_workspace().organization_by_id(org_id) is None:
        typer.echo(f"Organization not found: {org_id}")
        raise typer.Exit(1)
    result = migrate_org_from_legacy(org_id)
    typer.echo(f"migrated={result['migrated']} skipped={result['skipped']}")


@app.command("search")
def search_cmd(
    query: str = typer.Argument(..., help="Search query"),
    top_k: int = typer.Option(5, "--top-k", min=1, max=50),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON"),
) -> None:
    from local_rag.core.app import RAGApp
    from local_rag.runtime.bootstrap import bootstrap_runtime

    bootstrap_runtime(apply_active_project=True)
    rag_app = RAGApp()
    if not rag_app.startup(apply_active_project=True):
        typer.echo("Engine not ready.", err=True)
        raise typer.Exit(1)
    try:
        outcome = rag_app.search(query, max_results=top_k)
    finally:
        rag_app.shutdown()
    if as_json:
        typer.echo(json.dumps({
            "status": outcome.status,
            "message": outcome.message,
            "results": [
                {
                    "source": getattr(hit, "source", ""),
                    "score": getattr(hit, "rerank_score", 0.0),
                    "document": getattr(hit, "document", ""),
                }
                for hit in outcome.results
            ],
        }))
        raise typer.Exit(0 if outcome.status in {"ok", "no_match", "empty_kb"} else 1)
    if outcome.status != "ok":
        typer.echo(f"{outcome.status}: {outcome.message}", err=True)
        raise typer.Exit(1)
    for idx, hit in enumerate(outcome.results, start=1):
        typer.echo(
            f"{idx}. score={getattr(hit, 'rerank_score', 0.0):.3f} "
            f"source={getattr(hit, 'source', '')!r}",
        )


@app.command("generate")
def generate_cmd(
    question: str = typer.Argument(..., help="Question to answer"),
    top_k: int = typer.Option(5, "--top-k", min=1, max=50),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON"),
) -> None:
    from local_rag.generation.pipeline import GenerationPipeline
    from local_rag.project.loader import load_manifest
    from local_rag.project.context import get_active_project_id
    from local_rag.runtime.bootstrap import bootstrap_runtime

    bootstrap_runtime(apply_active_project=True)
    project_id = get_active_project_id()
    manifest = load_manifest(project_id) if project_id else None
    if manifest is None:
        typer.echo("No active project manifest.", err=True)
        raise typer.Exit(1)
    pipeline = GenerationPipeline(manifest.to_dict())

    async def _run():
        return await pipeline.retrieve_and_generate(question=question, max_results=top_k)

    try:
        result = asyncio.run(_run())
    except Exception as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    if as_json:
        typer.echo(json.dumps({
            "answer": result.answer,
            "status": result.outcome.status,
            "citations": result.citations,
        }))
        raise typer.Exit(0 if result.answer else 1)
    typer.echo(result.answer or "")
    if result.citations:
        typer.echo("Sources: " + ", ".join(result.citations))


project_app = typer.Typer(help="Project manifest operations.")
app.add_typer(project_app, name="project")


@app.command("migrate-config")
def migrate_config_cmd(
    to_postgres: bool = typer.Option(True, "--to-postgres/--from-postgres", help="Direction of migration"),
) -> None:
    """Migrate project and workspace manifests between YAML files and Postgres."""
    import os

    from local_rag.project.loader import list_projects, load_manifest, save_manifest
    from local_rag.workspace.loader import load_workspace, save_workspace

    if to_postgres:
        if not os.getenv("DATABASE_URL", "").strip():
            typer.echo("DATABASE_URL is required for --to-postgres", err=True)
            raise typer.Exit(1)
        ws = load_workspace(create_if_missing=True)
        projects: list[str] = list(list_projects())
        manifests = [(pid, load_manifest(pid)) for pid in projects]
        os.environ["PROJECT_STORE"] = "postgres"
        save_workspace(ws)
        count = 0
        for project_id, manifest in manifests:
            if manifest is None:
                continue
            save_manifest(manifest)
            count += 1
        typer.echo(f"Migrated workspace + {count} project manifest(s) to Postgres.")
        return
    if not os.getenv("DATABASE_URL", "").strip():
        typer.echo("DATABASE_URL is required for --from-postgres", err=True)
        raise typer.Exit(1)
    os.environ["PROJECT_STORE"] = "postgres"
    ws = load_workspace(create_if_missing=True)
    projects = list(list_projects())
    manifests = [(pid, load_manifest(pid)) for pid in projects]
    os.environ["PROJECT_STORE"] = "yaml"
    save_workspace(ws)
    count = 0
    for project_id, manifest in manifests:
        if manifest is None:
            continue
        save_manifest(manifest)
        count += 1
    typer.echo(f"Wrote workspace + {count} project manifest(s) to YAML.")


@project_app.command("list")
def project_list_cmd(
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON"),
) -> None:
    from local_rag.compatibility.validator import validate_project
    from local_rag.project.loader import list_projects, load_manifest

    rows: list[dict[str, str]] = []
    for project_id in list_projects():
        manifest = load_manifest(project_id)
        if manifest is None:
            rows.append({"project_id": project_id, "status": "missing_manifest"})
            continue
        issues = validate_project(manifest.to_dict())
        blocking = any(i.severity == "block" for i in issues)
        warn = any(i.severity == "warn" for i in issues)
        if blocking:
            status = "block"
        elif warn:
            status = "warn"
        else:
            status = "ok"
        rows.append({"project_id": project_id, "status": status})
    if as_json:
        typer.echo(json.dumps({"projects": rows}))
        return
    for row in rows:
        typer.echo(f"{row['project_id']}\t{row['status']}")


@project_app.command("validate")
def project_validate_cmd(
    project_id: str = typer.Argument(..., help="Project / collection id"),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON"),
) -> None:
    from local_rag.compatibility.validator import validate_project
    from local_rag.project.loader import load_manifest

    manifest = load_manifest(project_id)
    if manifest is None:
        typer.echo(f"Project not found: {project_id}", err=True)
        raise typer.Exit(1)
    issues = validate_project(manifest.to_dict())
    blocking = [i for i in issues if i.severity == "block"]
    if as_json:
        payload = {
            "project_id": project_id,
            "issues": [
                {"code": i.code, "severity": i.severity, "message": i.message}
                for i in issues
            ],
        }
        typer.echo(json.dumps(payload))
        raise typer.Exit(1 if blocking else 0)
    if not issues:
        typer.echo(f"{project_id}: ok")
        raise typer.Exit(0)
    for issue in issues:
        typer.echo(f"[{issue.severity}] {issue.code}: {issue.message}")
    raise typer.Exit(1 if blocking else 0)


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
