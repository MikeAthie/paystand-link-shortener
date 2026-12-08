"""Black-box tests for a running local Python Worker.

Set PYSTAND_HTTP_ORIGIN to the Worker origin and use a disposable local D1
database. Tests create uniquely named links and leave them in that database.
"""

import http.client
import json
import os
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from threading import Barrier
from typing import NamedTuple
from urllib.parse import urlencode, urlsplit
from uuid import uuid4


class Response(NamedTuple):
    status: int
    headers: http.client.HTTPMessage
    body: bytes


class WorkerContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        origin = os.environ.get("PYSTAND_HTTP_ORIGIN")
        if not origin:
            raise unittest.SkipTest("Set PYSTAND_HTTP_ORIGIN for a disposable local Worker.")
        endpoint = urlsplit(origin)
        if (
            endpoint.scheme != "http"
            or endpoint.hostname not in {"localhost", "127.0.0.1", "::1"}
            or endpoint.username is not None
            or endpoint.path not in {"", "/"}
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError("PYSTAND_HTTP_ORIGIN must be a loopback HTTP origin without a path.")
        cls.host = endpoint.hostname
        cls.port = endpoint.port

    def setUp(self):
        self.fixture = uuid4().hex[:20]

    def destination(self, label):
        return f"https://example.invalid/pystand/{self.fixture}/{label}?source=contract#target"

    def code(self, label):
        return f"ct-{self.fixture}-{label}"

    def request(self, method, path, body=None, headers=None):
        # HTTPConnection gives each request its own connection and never follows 302s.
        connection = http.client.HTTPConnection(self.host, self.port, timeout=10)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return Response(response.status, response.headers, response.read())
        finally:
            connection.close()

    def assert_status(self, response, expected, method, path):
        self.assertEqual(response.status, expected, f"{method} {path}: {response.body[:500]!r}")

    def assert_uncached(self, response):
        directives = response.headers.get("Cache-Control", "").lower().split(",")
        self.assertIn("no-store", [directive.strip() for directive in directives])

    def json_response(self, response, status, method, path):
        self.assert_status(response, status, method, path)
        self.assertEqual(response.headers.get_content_type(), "application/json")
        self.assert_uncached(response)
        return json.loads(response.body)

    def api(self, method, path, status, payload=None):
        if payload is None:
            response = self.request(method, path)
        else:
            response = self.request(
                method, path, json.dumps(payload).encode(), {"Content-Type": "application/json"}
            )
        return self.json_response(response, status, method, path)

    def assert_error(self, response, code, field=None):
        error = response["error"]
        self.assertEqual(error["code"], code)
        self.assertIsInstance(error["message"], str)
        self.assertTrue(error["message"].strip())
        if field is not None:
            self.assertEqual(error["field"], field)

    def create(self, destination, code=None):
        payload = {"destination_url": destination}
        if code is not None:
            payload["custom_code"] = code
        response = self.api("POST", "/api/links", 201, payload)
        self.assertIs(response["created"], True)
        link = response["link"]
        self.assertEqual(link["destination_url"], destination)
        self.assertEqual(link["clicks"], 0)
        for field in ("id", "revision"):
            self.assertIs(type(link[field]), int)
            self.assertGreater(link[field], 0)
        if code is None:
            self.assertRegex(link["code"], r"\A[A-Za-z0-9_-]{8}\Z")
        else:
            self.assertEqual(link["code"], code)
        return link

    def lookup(self, destination):
        return self.api("POST", "/api/links/lookup", 200, {"destination_url": destination})["link"]

    def listed_link(self, destination):
        links = self.api("GET", "/api/links", 200)["links"]
        matches = [link for link in links if link["destination_url"] == destination]
        self.assertEqual(len(matches), 1)
        return matches[0]

    def assert_availability(self, code, available):
        path = "/api/codes/availability?" + urlencode({"code": code})
        response = self.api("GET", path, 200)
        self.assertEqual(response["code"], code)
        self.assertIs(response["available"], available)

    def rename(self, link, code, status):
        return self.api(
            "PATCH",
            f"/api/links/{link['id']}",
            status,
            {"custom_code": code, "expected_revision": link["revision"]},
        )

    def renamed_fixture(self):
        original = self.create(self.destination("rename"), self.code("old"))
        current = self.rename(original, self.code("new"), 200)["link"]
        self.assertGreater(current["revision"], original["revision"])
        self.assertEqual(
            current, {**original, "code": self.code("new"), "revision": current["revision"]}
        )
        return original, current

    def assert_redirect(self, response, code, destination):
        self.assert_status(response, 302, "GET", f"/{code}")
        self.assertEqual(response.headers.get("Location"), destination)
        self.assert_uncached(response)

    def test_create_and_exact_duplicate_reuse(self):
        destination = self.destination("duplicate")
        original = self.create(destination)
        requested_code = self.code("other")
        response = self.api(
            "POST",
            "/api/links",
            200,
            {"destination_url": destination, "custom_code": requested_code},
        )
        self.assertIs(response["created"], False)
        self.assertEqual(response["link"], original)
        self.assertEqual(self.listed_link(destination), original)
        self.assert_availability(requested_code, True)

    def test_create_validates_input_at_http_boundary(self):
        path = "/api/links"
        invalid_bodies = (
            (b'{"destination_url":', "application/json", 400, "invalid_json"),
            (
                json.dumps({"destination_url": self.destination("media")}).encode(),
                "text/plain",
                415,
                "unsupported_media_type",
            ),
        )
        for body, content_type, status, code in invalid_bodies:
            with self.subTest(error=code):
                response = self.request("POST", path, body, {"Content-Type": content_type})
                self.assert_error(self.json_response(response, status, "POST", path), code)

        invalid_cases = (
            (
                {"destination_url": "ftp://example.invalid/file"},
                "invalid_destination",
                "destination_url",
            ),
            (
                {"destination_url": self.destination("invalid"), "custom_code": "bad code"},
                "invalid_code",
                "custom_code",
            ),
        )
        for payload, code, field in invalid_cases:
            with self.subTest(field=field):
                self.assert_error(self.api("POST", path, 422, payload), code, field)

    def test_create_rejects_a_name_claimed_after_an_availability_check(self):
        claimed_code = self.code("taken")
        self.assert_availability(claimed_code, True)
        owner = self.create(self.destination("owner"), claimed_code)

        contender = self.destination("contender")
        response = self.api(
            "POST", "/api/links", 409, {"destination_url": contender, "custom_code": claimed_code}
        )
        self.assert_error(response, "code_taken", "custom_code")
        self.assertIsNone(self.lookup(contender))
        self.assertEqual(self.lookup(owner["destination_url"]), owner)

    def test_stale_rename_to_current_code_replays_success(self):
        original, current = self.renamed_fixture()
        replay = self.rename(original, current["code"], 200)
        self.assertEqual(replay["link"], current)
        self.assertEqual(self.lookup(current["destination_url"]), current)

    def test_stale_rename_to_different_code_returns_latest_link(self):
        original, current = self.renamed_fixture()
        draft = self.code("draft")
        conflict = self.rename(original, draft, 409)
        self.assert_error(conflict, "stale_revision")
        self.assertEqual(conflict["link"], current)
        self.assertEqual(self.lookup(current["destination_url"]), current)
        self.assert_availability(draft, True)

    def test_unknown_code_returns_readable_html_404(self):
        path = f"/{self.code('missing')}"
        response = self.request("GET", path)
        self.assert_status(response, 404, "GET", path)
        self.assertEqual(response.headers.get_content_type(), "text/html")
        visible_text = unescape(re.sub(r"<[^>]+>", " ", response.body.decode("utf-8")))
        self.assertRegex(
            " ".join(visible_text.split()),
            r"(?i)not found|unknown|does not exist|could not find|couldn[’']t find|no (?:short )?link",
        )

    def test_redirects_share_clicks_and_only_successful_gets_increment_them(self):
        original, current = self.renamed_fixture()
        destination = current["destination_url"]
        old_code, new_code = original["code"], current["code"]

        self.assert_redirect(self.request("GET", f"/{old_code}"), old_code, destination)
        after_first_get = {**current, "clicks": 1}
        self.assertEqual(self.lookup(destination), after_first_get)

        path = f"/{new_code}"
        head = self.request("HEAD", path)
        self.assert_status(head, 405, "HEAD", path)
        self.assertEqual(head.headers.get("Allow"), "GET")
        self.assert_availability(old_code, False)
        self.assert_availability(new_code, False)
        self.assertEqual(self.lookup(destination), after_first_get)
        before = self.listed_link(destination)
        self.assertEqual(before, after_first_get)

        codes = (old_code, new_code) * 5
        start = Barrier(len(codes), timeout=10)

        def redirect_at_start(code):
            start.wait()
            return self.request("GET", f"/{code}")

        with ThreadPoolExecutor(max_workers=len(codes)) as pool:
            for code, response in zip(codes, pool.map(redirect_at_start, codes)):
                self.assert_redirect(response, code, destination)

        after = {**before, "clicks": before["clicks"] + len(codes)}
        self.assertEqual(self.listed_link(destination), after)
        self.assertEqual(self.lookup(destination), after)


if __name__ == "__main__":
    unittest.main()
