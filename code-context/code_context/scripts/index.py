"""cc_index — full reindex CLI (spec §11, §14; A.3 reembed, A.5 hooks)."""

from __future__ import annotations

import logging
from pathlib import Path

import typer
from rich.console import Console

from ..config import load_config
from ..indexing import sync
from ..logging_setup import setup_logging

app = typer.Typer(add_completion=False, help="Full reindex of the configured repo(s).")
console = Console()


@app.command()
def run(
    repo: str = typer.Option(None, "--repo", help="Repo root (default: all repo_roots in config)."),
    config: str = typer.Option(None, "--config", help="Path to config.yaml."),
    reembed: bool = typer.Option(False, "--reembed", help="Rebuild all vectors (after model/dim change)."),
    install_hooks: bool = typer.Option(False, "--install-hooks", help="Install the git post-commit hook."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    cfg = load_config(config)
    roots = [Path(repo).resolve()] if repo else cfg.resolved_repo_roots()

    for root in roots:
        setup_logging(root, to_console=verbose, level=logging.DEBUG if verbose else logging.INFO)
        console.print(f"[bold]Indexing[/bold] {root}")
        try:
            res = sync.full_index(cfg, root, reembed=reembed)
        except RuntimeError as exc:
            console.print(f"[red]error:[/red] {exc}")
            raise typer.Exit(code=1)
        console.print(
            f"  indexed={res.indexed} deleted={res.deleted} "
            f"skipped_binary={res.stats.skipped_binary} skipped_large={res.stats.skipped_large}"
        )
        if install_hooks:
            from .install_hooks import install_post_commit_hook
            msg = install_post_commit_hook(root)
            console.print(f"  hook: {msg}")
    console.print("[green]done[/green]")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
