import json
import os
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()


@pytest.fixture
def dashboard(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (
        HTTPServer(("127.0.0.1", 0), Health) as server,
        subprocess.Popen(
            ["deploy-doctor", "serve", "--port", str(port)],
            env={**os.environ, "HOME": str(tmp_path)},
            stdout=subprocess.PIPE,
            text=True,
        ) as proc,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield (
                proc.stdout.readline().strip().split()[-1],
                f"http://127.0.0.1:{server.server_port}/health",
            )
        finally:
            proc.terminate()
            server.shutdown()


def test_dashboard(dashboard):
    link, url = dashboard
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        page = browser.new_page()
        page.set_default_timeout(6500)
        outbound = []
        page.on(
            "request",
            lambda r: (
                outbound.append(r.url)
                if not r.url.startswith(link.split("/start")[0] + "/")
                else None
            ),
        )
        page.goto(link)
        expect(page.get_by_text("Create profile")).to_be_visible()
        for width in (1440, 1024, 768, 390):
            page.set_viewport_size({"width": width, "height": 850})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if folder := os.environ.get("SCREENSHOTS"):
                page.screenshot(path=Path(folder) / f"home{width}.png")
        for _ in range(5):
            page.keyboard.press("Tab")
        page.keyboard.press("Enter")
        expect(page.get_by_label("Profile ID")).to_be_visible()
        page.keyboard.press("Tab")
        page.get_by_label("Profile ID").focus()
        for value in ("demo", "Test board", url):
            page.keyboard.type(value)
            page.keyboard.press("Tab")
        page.keyboard.press("Enter")
        for index in range(2):
            if index:
                page.get_by_text("Overview").click()
                page.get_by_text("Preview", exact=True).click()
            page.get_by_text("Run checks").press("Enter")
            expect(page.get_by_text("Run details", exact=True)).to_be_visible()
            page.locator("summary").first.press("Enter")
            expect(page.get_by_text("Evidence · ok", exact=False)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        with page.expect_download() as event:
            page.get_by_text("JSON", exact=True).click()
        assert json.loads(event.value.path().read_text())["status"] == "pass"
        page.get_by_text("Compare runs").click()
        page.locator("[name=before]").last.check()
        page.locator("[name=after]").first.check()
        page.get_by_text("Compare selected").click()
        expect(page.get_by_text("Configuration unchanged.")).to_be_visible()
        assert not outbound
        browser.close()
