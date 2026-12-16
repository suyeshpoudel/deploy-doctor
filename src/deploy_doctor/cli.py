import asyncio
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal

import typer

from .config import TEMPLATE, load_profile, sanitized
from .models import RunReport
from .reports import compare_runs, markdown, terminal
from .runner import run_profile
from .store import HistoryError, Store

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
    format: Literal["json", "text"] = "text",
    preview: bool = False,
    no_save: bool = typer.Option(False, "--no-save"),
) -> None:
    """Check a named deployment or preview destinations without connecting."""
    try:
        selected = load_profile(config, profile)
        if preview:
            targets = selected.targets()
        else:
            report = asyncio.run(run_profile(selected))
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
    typer.echo(report.model_dump_json() if format == "json" else terminal(report))
    if not no_save:
        try:
            Store().save_run(report)
        except HistoryError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(report.exit_code or 3) from exc
    raise typer.Exit(report.exit_code)


def lookup(run_id: str) -> RunReport:
    try:
        report = Store().get_run(run_id)
    except HistoryError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(3) from exc
    if report is None:
        typer.echo(
            "Run not found. List available runs with deploy-doctor history.", err=True
        )
        raise typer.Exit(2)
    return report


@app.command()
def history(profile: str | None = None) -> None:
    """List recent runs, newest first."""
    try:
        reports = Store().list_runs(profile)
    except HistoryError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(3) from exc
    if not reports:
        typer.echo("No runs yet. Try deploy-doctor check --profile staging")
    for report in reports:
        typer.echo(
            f"{report.run_id}  {report.timestamp.isoformat()}  {report.profile_id}  {report.status}"
        )


@app.command()
def compare(before_id: str, after_id: str) -> None:
    """Compare two runs of the same profile by check ID."""
    try:
        diff = compare_runs(lookup(before_id), lookup(after_id))
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(
        "Configuration changed. Treat results as separate observations."
        if diff.config_changed
        else "Configuration unchanged."
    )
    for change in diff.changes:
        typer.echo(change.describe())


@app.command()
def export(
    run_id: str,
    output: Annotated[Path, typer.Option()],
    format: Literal["json", "markdown"] = "json",
) -> None:
    """Write a redacted report to a new file."""
    report = lookup(run_id)
    content = markdown(report) if format == "markdown" else report.model_dump_json()
    try:
        with output.open("x", encoding="utf8") as file:
            file.write(content)
    except OSError as exc:
        typer.echo("Cannot export. Choose a new writable path.", err=True)
        raise typer.Exit(2) from exc


@app.command()
def serve(port: Annotated[int, typer.Option(min=1024, max=65535)] = 8765) -> None:
    """Start a private loopback dashboard and print a single-use link."""
    import secrets
    import socket

    import uvicorn

    from .web.app import create_app

    token = secrets.token_urlsafe(32)
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
            sock.listen()
        except OSError as exc:
            typer.echo("Cannot bind to loopback. Choose another --port.", err=True)
            raise typer.Exit(2) from exc
        try:
            dashboard = create_app(Store(), port, token)
        except HistoryError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(3) from exc
        server = uvicorn.Server(
            uvicorn.Config(
                dashboard,
                host="127.0.0.1",
                port=port,
                proxy_headers=False,
                access_log=False,
                log_level="critical",
            )
        )
        typer.echo(f"Open once on this machine  http://127.0.0.1:{port}/start#{token}")
        server.run(sockets=[sock])
