"""cc_refresh — incremental sync CLI (spec §8, §11)."""

from __future__ import annotations

import logging
from pathlib import Path

import typer
from rich.console import Console

from ..config import load_config
from ..indexing import sync
from ..logging_setup import setup_logging

app = typer.Typer(add_completion=False, help="Incremental sync of changed files.")
console = Console()


@app.command()
def run(
    repo: str = typer.Option(None, "--repo", help="Repo root (default: all repo_roots in config)."),
    config: str = typer.Option(None, "--config", help="Path to config.yaml."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    cfg = load_config(config)
    roots = [Path(repo).resolve()] if repo else cfg.resolved_repo_roots()
    for root in roots:
        setup_logging(root, to_console=verbose, level=logging.DEBUG if verbose else logging.INFO)
        try:
            res = sync.incremental_sync(cfg, root)
        except RuntimeError as exc:
            console.print(f"[red]error:[/red] {exc}")
            raise typer.Exit(code=1)
        console.print(
            f"{root}: new={res.indexed} changed={res.reindexed} "
            f"deleted={res.deleted} unchanged={res.unchanged}"
        )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
