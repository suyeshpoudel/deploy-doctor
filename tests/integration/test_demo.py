import os
import subprocess
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from deploy_doctor.models import RunReport
from deploy_doctor.reports import compare_runs

pytestmark = pytest.mark.skipif(
    os.getenv("DOCTOR_COMPOSE") != "1", reason="Run the dedicated Docker job"
)
root = Path(__file__).resolve().parents[2]


def compose(case, *args, check=True):
    return subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            "doctor-fixtures",
            "-f",
            "demo/compose.yaml",
            "-f",
            f"demo/{case}.yaml",
            *args,
        ],
        cwd=root,
        check=check,
        capture_output=True,
        text=True,
        timeout=120,
    )


def verify_board(connected):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        try:
            first, second = browser.new_page(), browser.new_page()
            for tab in (first, second):
                response = tab.goto("http://127.0.0.1:8766/")
                assert response.status == 200
                expect(tab.get_by_role("status")).to_contain_text(
                    "Live updates" if connected else "Offline"
                )
            first.get_by_role("button").click()
            expect(first.locator("#Done article")).to_be_visible()
            expect(
                second.locator("#Done article" if connected else "#Ready article")
            ).to_be_visible()
        finally:
            browser.close()


def test_demo():
    reports = {}
    try:
        for case, expected in [
            ("proxy", "ws.public"),
            ("asgi", "asgi.health"),
            ("redis-down", "redis.ping"),
            ("redis-auth", "redis.ping"),
            ("healthy", None),
        ]:
            compose(
                case, "up", "-d", "--wait", "--wait-timeout", "45", "--force-recreate"
            )
            if case in ("proxy", "healthy"):
                verify_board(case == "healthy")
            result = compose(
                case,
                "exec",
                "-T",
                "app",
                "deploy-doctor",
                "check",
                "--profile",
                "demo",
                "--format",
                "json",
                "--no-save",
                check=False,
            )
            assert result.returncode == int(bool(expected)), result.stderr
            report = reports[case] = RunReport.model_validate_json(result.stdout)
            assert report.checks[0].status == 200
            assert {r.id for r in report.checks if r.state == "fail"} == (
                {expected} if expected else set()
            )
            assert not any(r.state in ("error", "skipped") for r in report.checks)
        assert reports["redis-auth"].checks[2].reason == "auth"
        assert reports["redis-down"].checks[2].reason == "unreachable"
        assert any(f.code == "ws.paths_differ" for f in reports["proxy"].findings)
        for broken in list(reports.values())[:-1]:
            diff = compare_runs(broken, reports["healthy"])
            assert any(
                c.before.state == "fail" and c.after.state == "pass"
                for c in diff.changes
            )
    finally:
        compose("healthy", "down", "-v", check=False)
