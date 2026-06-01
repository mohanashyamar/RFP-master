"""CLI: print dev stack URLs from the registry."""

from __future__ import annotations

import typer

from local_rag.runtime.public_urls import build_dev_stack_payload, format_stack_summary_lines

app = typer.Typer(help="Dev stack URL registry")


@app.command("print")
def print_urls(json_output: bool = typer.Option(False, "--json")) -> None:
    """Print resolved public / internal stack URLs."""
    if json_output:
        import json

        typer.echo(json.dumps(build_dev_stack_payload(), indent=2))
        return
    for line in format_stack_summary_lines():
        typer.echo(line)


def register(parent: typer.Typer) -> None:
    parent.add_typer(app, name="dev-stack")
