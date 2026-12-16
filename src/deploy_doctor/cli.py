import asyncio
from importlib.metadata import version
from pathlib import Path

import typer

from .checks import http
from .config import TEMPLATE, load_profile, sanitized
from .models import State

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)


@app.callback(invoke_without_command=True)
def main(show_version: bool = typer.Option(False, "--version")) -> None:
    if show_version:
        typer.echo(version("deploy-doctor"))
        raise typer.Exit()


@app.command()
def init(config: Path = Path("doctor.toml")) -> None:
    """Create a new annotated deployment configuration."""
    try:
        with config.open("x", encoding="utf8") as file:
            file.write(TEMPLATE)
    except OSError:
        typer.echo("Cannot create config. Choose a new writable path.", err=True)
        raise typer.Exit(2)


@app.command()
def check(
    profile: str = typer.Option(...),
    config: Path = Path("doctor.toml"),
    preview: bool = False,
    no_save: bool = typer.Option(False, "--no-save"),
) -> None:
    """Check a named deployment or preview destinations without connecting."""
    try:
        selected = load_profile(config, profile)
        targets = selected.targets()
    except (ValueError, OSError):
        typer.echo(
            "Check TOML, unique profile IDs, endpoint URLs and referenced Redis settings.",
            err=True,
        )
        raise typer.Exit(2)
    if preview:
        for key, target in targets.items():
            typer.echo(f"{key} {sanitized(target.url) if target else 'not configured'}")
        return
    health = targets["http.health"]
    assert health
    result = asyncio.run(http.run(health, 3))
    typer.echo(f"{result.id} {result.state} {result.reason} {result.status or ''}")
    raise typer.Exit(int(result.state != State.PASS))
