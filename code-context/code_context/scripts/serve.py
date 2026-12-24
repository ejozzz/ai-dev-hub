"""cc_serve — start the MCP server over stdio (spec §11, A.5/A.7/A.9).

Supports multiple repos: pass --repo more than once, or rely on config.repo_roots.
--watch also starts a watchdog auto-sync daemon per served repo.
"""

from __future__ import annotations

import logging
from pathlib import Path

import typer

from ..logging_setup import setup_logging
from ..tools.registry import RepoRegistry

app = typer.Typer(add_completion=False, help="Start the code-context MCP server (stdio).")


@app.command()
def run(
    repo: list[str] = typer.Option(None, "--repo", help="Repo root (repeatable for multi-repo)."),
    config: str = typer.Option(None, "--config", help="Path to config.yaml."),
    watch: bool = typer.Option(False, "--watch", help="Also run watchdog auto-sync per repo."),
) -> None:
    registry = RepoRegistry.create(repos=list(repo) if repo else None, config_path=config)

    # A.9: file-only logging — stdout/stderr are the MCP channel. Log under the
    # first repo's .code-context/logs (or CWD if none).
    log_root = Path(registry.info()[0]["root"]) if registry.info() else Path.cwd()
    setup_logging(log_root, to_console=False, level=logging.INFO)
    log = logging.getLogger("code_context")

    if watch:
        from ..indexing.watch import start_watch
        for r in registry.info():
            try:
                start_watch(registry.cfg, Path(r["root"]))
            except Exception as exc:  # noqa: BLE001
                log.warning("could not start watch for %s: %s", r["name"], exc)

    from ..tools.server import build_server
    log.info("serving %d repo(s): %s", len(registry.names()), ", ".join(registry.names()))
    mcp = build_server(registry)
    mcp.run()


def main() -> None:
    # Always dispatch through typer so option defaults are resolved correctly,
    # including the zero-argument case (e.g. launched by an MCP client).
    app()


if __name__ == "__main__":
    main()
