"""Run integration or browser acceptance checks with disposable local D1 state."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from check_core import ENV, expect_status, isolated_state, request, running_worker


def integration(port, state):
    destination = "https://example.org/events?tag=one&tag=two#Agenda"
    with running_worker(port, state):
        _, body = expect_status(
            request(port, "POST", "/api/links", {"destination_url": destination, "custom_code": "spring-demo"}), 201
        )
        initial = json.loads(body)["link"]
        expect_status(request(port, "GET", "/spring-demo"), 302)

        path = f"/api/links/{initial['id']}"
        change = {"custom_code": "summer-demo", "expected_revision": initial["revision"]}
        _, body = expect_status(request(port, "PATCH", path, change), 200)
        renamed = json.loads(body)["link"]
        assert renamed["id"] == initial["id"]
        assert renamed["revision"] != initial["revision"]
        for code in ("spring-demo", "summer-demo"):
            headers, _ = expect_status(request(port, "GET", "/" + code), 302)
            assert headers["Location"] == destination

        _, before = expect_status(request(port, "GET", "/api/links"), 200)
        expected = {**renamed, "code": "summer-demo", "clicks": 3}
        assert json.loads(before) == {"links": [expected]}

    with running_worker(port, state):
        _, after = expect_status(request(port, "GET", "/api/links"), 200)
        assert json.loads(after) == {"links": [expected]}
        expect_status(request(port, "GET", "/spring-demo"), 302)
        _, fourth = expect_status(request(port, "GET", "/api/links"), 200)
        assert json.loads(fourth) == {"links": [{**expected, "clicks": 4}]}
        print("Rename persistence verified: one destination, three clicks after restart, then four via its old code.", flush=True)

        subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests/http", "-v"],
            check=True,
            timeout=90,
            env={**ENV, "PYSTAND_HTTP_ORIGIN": f"http://127.0.0.1:{port}"},
        )


def browser(port, state):
    with running_worker(port, state):
        subprocess.run(
            ["node", "node_modules/@playwright/test/cli.js", "test", "--config", "playwright.e2e.config.ts"],
            check=True,
            timeout=120,
            env={**ENV, "PYSTAND_E2E_ORIGIN": f"http://127.0.0.1:{port}"},
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("integration", "browser"))
    suite = parser.parse_args().suite
    if not Path("frontend/dist/index.html").is_file():
        parser.error("Build the frontend with npm run build first.")
    with isolated_state() as (port, state):
        if suite == "integration":
            integration(port, state)
        else:
            browser(port, state)


if __name__ == "__main__":
    main()
