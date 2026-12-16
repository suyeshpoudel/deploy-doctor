import json

import httpx
import pytest
from typer.testing import CliRunner

from deploy_doctor.cli import app
from deploy_doctor.reports import compare_runs, markdown, terminal


async def test_schema(make_report, monkeypatch):
    report = await make_report()
    data = json.loads(report.model_dump_json())
    assert data.keys() == {
        "schema_version",
        "profile_id",
        "run_id",
        "duration_ms",
        "timestamp",
        "config_fingerprint",
        "checks",
        "findings",
        "status",
    }
    assert data["schema_version"] == 1 and data["timestamp"].endswith("Z")
    assert data["checks"][0].keys() == {
        "id",
        "state",
        "reason",
        "status",
        "duration_ms",
    }
    for output in [report.model_dump_json(), terminal(report), markdown(report)]:
        assert all(
            x not in output for x in ("SECRET", "private.test", "<script>", "rediss://")
        )
    monkeypatch.setenv("CACHE", "rediss://someone:new@private.test:6380/0")
    assert (await make_report()).config_fingerprint == report.config_fingerprint
    after = await make_report(url="https://example.test")
    assert compare_runs(report, after).config_changed
    with pytest.raises(ValueError):
        compare_runs(report, await make_report("other"))
    reordered = report.model_copy(update={"checks": report.checks[::-1]})
    assert all(
        item.before == item.after for item in compare_runs(report, reordered).changes
    )


def test_commands(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    async def send(self, request, **kwargs):
        return httpx.Response(200, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    runner = CliRunner()
    config = tmp_path / "doctor.toml"
    runner.invoke(app, ["init", "--config", str(config)])
    args = [
        "check",
        "--profile",
        "staging",
        "--config",
        str(config),
        "--format",
        "json",
    ]
    result = runner.invoke(app, [*args, "--no-save"])
    assert json.loads(result.stdout)["status"] == "pass"
    assert not list(tmp_path.rglob("*.sqlite3"))
    assert "check" in runner.invoke(app, ["history"]).stdout
    ids = [json.loads(runner.invoke(app, args).stdout)["run_id"] for _ in range(2)]
    assert ids[1] in runner.invoke(app, ["history", "--profile", "staging"]).stdout
    assert runner.invoke(app, ["compare", *ids]).exit_code == 0
    output = tmp_path / "report.md"
    export = ["export", ids[0], "--format", "markdown", "--output", str(output)]
    assert runner.invoke(app, export).exit_code == 0
    assert ids[0] in output.read_text()
    output.write_text("original")
    assert (
        runner.invoke(app, export).exit_code == 2 and output.read_text() == "original"
    )
