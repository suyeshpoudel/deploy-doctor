import httpx
import pytest
from typer.testing import CliRunner

from deploy_doctor.cli import app

runner = CliRunner()
base = '[[profiles]]\nid="stage"\nlabel="Staging"\n'
valid = base + 'http_url="https://example.test"\n'


@pytest.mark.parametrize(
    "config",
    [
        base,
        valid + "typo=true",
        valid * 2,
        valid + 'asgi_url="http://example.test"',
        valid + 'redis_url="redis://:SECRET@localhost"',
        *[
            base + f'http_url="{url}"'
            for url in [
                "ftp://host",
                "http://host/health/../other",
                "https://SECRET@host",
                "http://host/?SECRET",
                "https://host#SECRET",
                "http://host:99999",
            ]
        ],
    ],
)
def test_invalid(tmp_path, monkeypatch, config):
    def forbidden(*a, **kw):
        pytest.fail("network attempted")

    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)
    path = tmp_path / "doctor.toml"
    path.write_text(config)
    result = runner.invoke(app, ["check", "--config", str(path), "--profile", "stage"])
    assert result.exit_code == 2
    assert "SECRET" not in result.output


def test_init(tmp_path):
    path = tmp_path / "doctor.toml"
    args = ["init", "--config", str(path)]
    assert runner.invoke(app, args).exit_code == 0
    assert "http_url" in path.read_text()
    path.write_text("original")
    assert runner.invoke(app, args).exit_code == 2
    assert path.read_text() == "original"


def test_http_cli(tmp_path, monkeypatch):
    path = tmp_path / "doctor.toml"
    path.write_text(valid)

    async def send(self, request, **kwargs):
        return httpx.Response(200, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    result = runner.invoke(
        app, ["check", "--config", str(path), "--profile", "stage", "--no-save"]
    )
    assert result.exit_code == 0
    assert "http.health" in result.output and "pass" in result.output


def test_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("CACHE", "redis://user:SECRET@localhost:6379/0")
    path = tmp_path / "doctor.toml"
    path.write_text(valid + 'redis_env="CACHE"')
    result = runner.invoke(
        app, ["check", "--config", str(path), "--profile", "stage", "--preview"]
    )
    assert result.exit_code == 0
    assert "localhost:6379" in result.output and "SECRET" not in result.output
