"""Smoke-test a production web build against a disposable loopback API."""

import os
import socket
import subprocess
import time
from contextlib import contextmanager
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

http = build_opener(ProxyHandler({}))


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(url, proc, marker):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Process stopped before {url} became ready")
        try:
            with http.open(url, timeout=5) as response:
                if marker in response.read().decode():
                    return
        except HTTPError as error:
            if error.code == 503 and marker in error.read().decode():
                return
        except (URLError, TimeoutError):
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Expected {marker!r} at {url}")


@contextmanager
def service(folder, command, **env):
    proc = subprocess.Popen(command, cwd=folder, env={**os.environ, **env})
    try:
        yield proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


if __name__ == "__main__":
    api_port = str(port())
    origin = f"http://127.0.0.1:{api_port}"
    with service("backend", [".venv/bin/uvicorn", "app.main:app", "--port", api_port]) as api:
        wait_for(origin + "/api/v1/status", api, '"network":"testnet"')
        web_port = str(port())
        command = ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1"]
        with service("frontend", command, PORT=web_port, API_BASE_URL=origin) as web:
            page = f"http://127.0.0.1:{web_port}/"
            wait_for(page, web, "data-landing")
            wait_for(page + "health", web, '"ok":true')
            probe = Request(page + "api/status", headers={"X-PingAI": "workspace"})
            wait_for(probe, web, '"api":"ready"')
            api.terminate()
            api.wait(timeout=5)
            wait_for(page, web, "data-landing")
            wait_for(page + "health", web, '"ok":true')
            wait_for(probe, web, '"api":"offline"')
    print("Connected and offline states verified.")
