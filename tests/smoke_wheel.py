"""Exercise the installed wheel from a clean environment outside the source tree."""

import os
import socket
import subprocess
import tempfile
from urllib.request import ProxyHandler, build_opener


def smoke():
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, HOME=home)
        subprocess.run(["deploy-doctor", "--version"], env=env, cwd=home, check=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with subprocess.Popen(
            ["deploy-doctor", "serve", "--port", str(port)],
            env=env,
            cwd=home,
            stdout=subprocess.PIPE,
            text=True,
        ) as server:
            try:
                link = server.stdout.readline().strip().split()[-1]
                base = f"http://127.0.0.1:{port}"
                assert link.startswith(base + "/start#")
                opener = build_opener(ProxyHandler({}))
                for path in ("/start", "/static/app.css", "/static/start.js"):
                    with opener.open(base + path, timeout=5) as response:
                        assert response.status == 200 and response.read()
            finally:
                server.terminate()


if __name__ == "__main__":
    smoke()
