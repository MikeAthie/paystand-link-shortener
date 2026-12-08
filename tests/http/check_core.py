"""Exercise the generated-link flow through a real local Python Worker and D1."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time


PYWRANGLER = ["uv", "run", "--locked", "pywrangler"]
ENV = {**os.environ, "CI": "true", "WRANGLER_SEND_METRICS": "false"}


def request(port, method, path, payload=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        if payload is None:
            connection.request(method, path)
        else:
            connection.request(
                method, path, json.dumps(payload), {"Content-Type": "application/json"}
            )
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    finally:
        connection.close()


def expect_status(response, expected):
    status, headers, body = response
    assert status == expected, f"Expected HTTP {expected}, got {status}: {body[:500]!r}"
    return headers, body


def stop_worker(process):
    if os.name == "nt":
        if process.poll() is None:
            # The process tree can shrink during taskkill. Verify exit and port closure below.
            subprocess.run(
                ["taskkill", "/pid", str(process.pid), "/t", "/f"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
    else:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)

    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            process.kill()
        else:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=10)


@contextmanager
def running_worker(port, state):
    options = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    command = [
        *PYWRANGLER, "dev", "--ip", "127.0.0.1", "--port", str(port),
        "--persist-to", str(state), "--show-interactive-dev-session=false",
    ]
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=ENV, **options)
        passed = False
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if request(port, "GET", "/api/links")[0] == 200:
                        break
                except (OSError, HTTPException):
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("Local Worker never became ready.")
            yield
            passed = True
        finally:
            stop_worker(process)
            closed = wait_for_close(port)
            if not (passed and closed):
                log.seek(0)
                print(log.read(), flush=True)
            if not closed:
                raise RuntimeError("Local Worker kept listening after shutdown.")


def wait_for_close(port):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with socket.socket() as listener:
            listener.settimeout(0.2)
            if listener.connect_ex(("127.0.0.1", port)) != 0:
                return True
        time.sleep(0.1)
    return False


def check_core(port, state):
    destination = "HTTPS://Example.org:443/events?tag=one&tag=two#Agenda"
    location = "https://example.org/events?tag=one&tag=two#Agenda"
    with running_worker(port, state):
        _, page = expect_status(request(port, "GET", "/"), 200)
        assert b"<title>Kort" in page
        _, empty = expect_status(request(port, "GET", "/api/links"), 200)
        assert json.loads(empty) == {"links": []}

        _, error = expect_status(
            request(port, "POST", "/api/links", {"destination_url": "ftp://example.org/"}), 422
        )
        assert json.loads(error)["error"]["field"] == "destination_url"
        _, missing = expect_status(request(port, "GET", "/unknown-core"), 404)
        assert b"Short link not found" in missing

        _, created = expect_status(
            request(port, "POST", "/api/links", {"destination_url": destination}), 201
        )
        original = json.loads(created)
        assert original["created"] is True
        link = original["link"]
        assert len(link["code"]) == 8 and link["clicks"] == 0

        _, reused = expect_status(
            request(port, "POST", "/api/links", {"destination_url": location}), 200
        )
        assert json.loads(reused) == {"link": link, "created": False}

        short_path = "/" + link["code"]
        with ThreadPoolExecutor(max_workers=10) as pool:
            redirects = list(pool.map(lambda _: request(port, "GET", short_path), range(10)))
        for response in redirects:
            headers, _ = expect_status(response, 302)
            assert headers["Location"] == location
            assert headers["Cache-Control"] == "no-store"
        expect_status(request(port, "HEAD", short_path), 405)

        _, before = expect_status(request(port, "GET", "/api/links"), 200)
        assert json.loads(before) == {"links": [{**link, "clicks": 10}]}

    with running_worker(port, state):
        _, after = expect_status(request(port, "GET", "/api/links"), 200)
        assert json.loads(after) == json.loads(before)
    print("Core Worker flow passed. One destination and exactly 10 clicks persisted across restart.")


@contextmanager
def isolated_state():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    directory = tempfile.TemporaryDirectory(prefix="pystand-ci-")
    try:
        state = Path(directory.name) / "d1"
        subprocess.run(
            [*PYWRANGLER, "d1", "migrations", "apply", "shortener", "--local", "--persist-to", str(state)],
            check=True,
            timeout=90,
            env=ENV,
        )
        yield port, state
    finally:
        # Windows can briefly retain the D1 SQLite handle after process-tree shutdown.
        deadline = time.monotonic() + 8
        while True:
            try:
                directory.cleanup()
                break
            except PermissionError:
                if os.name != "nt" or time.monotonic() >= deadline:
                    raise
                time.sleep(0.25)


def main():
    with isolated_state() as (port, state):
        check_core(port, state)


if __name__ == "__main__":
    main()
