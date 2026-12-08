"""Backend unit contracts. Run with uv run python -m unittest discover -s tests/unit -v."""

import asyncio
import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch
from urllib.parse import urlencode

from worker_runtime import (
    Assets, D1, JsException, Request, load_worker, worker_runtime,
)


LINKS = "/api/links"
LOOKUP = "/api/links/lookup"
AVAILABILITY = "/api/codes/availability"
DESTINATION = "https://example.org/café?a=1&a=2#agenda"
GENERATED_CODES = ("GOW14Xxs", "SQWR8_V_", "uEaLXEA1", "pAwKJ3ml", "0Ysnm0S0")
NO_BODY = object()
TRANSIENT = "Error: D1_ERROR: D1 DB is overloaded. Requests queued for too long."


class WorkerContract(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        runtime = worker_runtime()
        runtime.start()
        cls.addClassCleanup(runtime.stop)
        cls.worker = load_worker()

    def setUp(self):
        self.assets = Assets()
        self.db = Mock(spec_set=[])

    async def request(self, method, path, payload=NO_BODY, *, raw=None, headers=None):
        headers = dict(headers or {})
        if payload is not NO_BODY:
            raw = json.dumps(payload)
            headers.setdefault("Content-Type", "application/json")
        env = SimpleNamespace(DB=self.db, ASSETS=self.assets)
        return await self.worker(env).fetch(Request(method, path, raw or "", headers))

    def json_response(self, response, status):
        self.assertEqual(response.status, status, response.body)
        self.assertEqual(response.headers.get("Content-Type", "").split(";")[0], "application/json")
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        return json.loads(response.body)

    def error(self, response, status, code, field=None):
        body = self.json_response(response, status)
        codes = (code,) if isinstance(code, str) else code
        self.assertIn(body["error"]["code"], codes)
        self.assertTrue(body["error"]["message"].strip())
        if field is not None:
            self.assertEqual(body["error"].get("field"), field)
        return body

    def html_error(self, response, status):
        self.assertEqual(response.status, status, response.body)
        self.assertEqual(response.headers.get("Content-Type", "").split(";")[0], "text/html")
        self.assertRegex(response.body, r"""(?i)href\s*=\s*["']/["']""")
        visible = " ".join(re.sub(r"<[^>]+>", " ", response.body).split())
        self.assertRegex(visible.lower(), (
            r"not found|unknown|could not find|couldn.t find|no (?:short )?link|does not exist"
            if status == 404 else
            r"unavailable|try again|temporar|can.t|cannot|please wait"
        ))


class RoutingAndInputTests(WorkerContract):
    async def test_root_and_bundle_are_served_through_assets(self):
        root = await self.request("GET", "/")
        bundle = await self.request("GET", "/assets/app.js")
        missing = await self.request("GET", "/assets/missing.js")

        self.assertEqual((root.status, bundle.status, missing.status), (200, 200, 404))
        self.assertIn("Built React app", root.body)
        self.assertEqual(bundle.body, "/* bundle */")
        self.assertEqual(self.assets.paths[:2], ["/", "/assets/app.js"])

    async def test_unknown_api_paths_return_json_even_when_method_is_wrong(self):
        for method, path in (
            ("GET", "/api"),
            ("GET", "/api/unknown"),
            ("POST", "/api/links/1/extra"),
            ("DELETE", "/api/codes/unknown"),
        ):
            with self.subTest(method=method, path=path):
                self.error(await self.request(method, path), 404, "route_not_found")
        self.assertEqual(self.assets.paths, [])

    async def test_known_paths_reject_unsupported_methods_with_their_own_allow_header(self):
        for method, path, allowed in (
            ("GET", LOOKUP, {"POST"}),
            ("POST", AVAILABILITY, {"GET"}),
            ("HEAD", LINKS, {"GET", "POST"}),
            ("DELETE", LINKS + "/12", {"PATCH"}),
        ):
            with self.subTest(method=method, path=path):
                response = await self.request(method, path)
                # A HEAD response can omit the body at the handler boundary.
                if method == "HEAD" and not response.body:
                    self.assertEqual(response.status, 405)
                    self.assertEqual(response.headers.get("Cache-Control"), "no-store")
                else:
                    self.error(response, 405, "method_not_allowed")
                self.assertEqual(
                    {value.strip() for value in response.headers.get("Allow", "").split(",")},
                    allowed,
                )

    async def test_malformed_public_paths_stop_before_storage_or_assets(self):
        for path in ("/bad--long", "/bad.name", "/two/parts", "/spring-demo/"):
            with self.subTest(path=path):
                self.html_error(await self.request("GET", path), 404)
        self.assertEqual(self.assets.paths, [])

    async def test_public_head_cannot_reach_storage(self):
        response = await self.request("HEAD", "/-_A--z09")
        self.assertEqual(response.status, 405)
        self.assertEqual(response.headers.get("Allow"), "GET")

    async def test_json_media_type_syntax_and_shape_are_distinct(self):
        for method, path in (("POST", LINKS), ("POST", LOOKUP), ("PATCH", LINKS + "/1")):
            with self.subTest(method=method, path=path):
                self.error(
                    await self.request(method, path, raw="{}", headers={"Content-Type": "text/plain"}),
                    415, "unsupported_media_type",
                )
                self.error(
                    await self.request(method, path, raw='{"broken":', headers={"Content-Type": "application/json"}),
                    400, "invalid_json",
                )
                for payload in (None, [], "text", 5, False):
                    self.error(await self.request(method, path, payload), 422, "invalid_request")

    async def test_invalid_destinations_fail_both_write_and_lookup_without_storage(self):
        for raw in (
            "", "example.org/events", "//example.org/", "https:example.org/",
            "https:///events", "https://", "ftp://example.org/",
            "https://example.org:bad/", "https://example.org:65536/",
            "https://exa mple.org/", "https://example.org/two words",
            "https://example.org/a\tb", "https://example.org/a\u0000b",
            "https://example.org\\path", "https://user:secret@example.org/",
            "https://@example.org/", "https://[::1",
        ):
            for path in (LOOKUP, LINKS):
                with self.subTest(raw=raw, path=path):
                    response = await self.request("POST", path, {"destination_url": raw})
                    self.error(response, 422, "invalid_destination", "destination_url")

    async def test_missing_destination_identifies_the_field(self):
        for path in (LOOKUP, LINKS):
            with self.subTest(path=path):
                self.error(
                    await self.request("POST", path, {}),
                    422, ("invalid_destination", "invalid_request"), "destination_url",
                )

    async def test_invalid_custom_names_fail_all_three_operations(self):
        for code in ("aa", "a" * 33, "-example", "example-", "some--alias", "A_B", "éxample", " abc "):
            with self.subTest(code=code):
                self.error(
                    await self.request("GET", AVAILABILITY + "?" + urlencode({"code": code})),
                    422, "invalid_code", "code",
                )
                for method, path, extra in (
                    ("POST", LINKS, {"destination_url": DESTINATION}),
                    ("PATCH", LINKS + "/1", {"expected_revision": 1}),
                ):
                    response = await self.request(method, path, {**extra, "custom_code": code})
                    self.error(response, 422, "invalid_code", "custom_code")

    async def test_reserved_custom_names_fail_all_three_operations(self):
        for code in ("api", "assets"):
            with self.subTest(code=code):
                self.error(
                    await self.request("GET", AVAILABILITY + "?code=" + code),
                    422, "reserved_code", "code",
                )
                for method, path, extra in (
                    ("POST", LINKS, {"destination_url": DESTINATION}),
                    ("PATCH", LINKS + "/1", {"expected_revision": 1}),
                ):
                    self.error(
                        await self.request(method, path, {**extra, "custom_code": code}),
                        422, "reserved_code", "custom_code",
                    )

    async def test_unknown_and_wrong_type_fields_identify_the_field(self):
        cases = (
            ("POST", LOOKUP, {"destination_url": DESTINATION, "typo": 1}, "typo", "invalid_request"),
            ("POST", LINKS, {"destination_url": DESTINATION, "typo": 1}, "typo", "invalid_request"),
            ("PATCH", LINKS + "/1", {"custom_code": "name", "expected_revision": 1, "typo": 1}, "typo", "invalid_request"),
            ("POST", LINKS, {"destination_url": False}, "destination_url", ("invalid_request", "invalid_destination")),
            ("POST", LINKS, {"destination_url": DESTINATION, "custom_code": None}, "custom_code", ("invalid_request", "invalid_code")),
            ("PATCH", LINKS + "/1", {"custom_code": "", "expected_revision": 1}, "custom_code", ("invalid_request", "invalid_code")),
        )
        for method, path, payload, field, code in cases:
            with self.subTest(method=method, path=path, field=field):
                self.error(await self.request(method, path, payload), 422, code, field)

    async def test_rename_requires_a_positive_integer_revision(self):
        for revision in (None, True, False, 0, -1, 1.25, "1"):
            with self.subTest(revision=revision):
                response = await self.request(
                    "PATCH", LINKS + "/1", {"custom_code": "new-name", "expected_revision": revision}
                )
                self.error(response, 422, "invalid_request", "expected_revision")
        response = await self.request("PATCH", LINKS + "/1", {"custom_code": "new-name"})
        self.error(response, 422, "invalid_request", "expected_revision")

    async def test_nonpositive_ids_are_rejected_before_accessing_d1(self):
        for link_id in (0, -1):
            with self.subTest(link_id=link_id):
                response = await self.request(
                    "PATCH", f"{LINKS}/{link_id}",
                    {"custom_code": "new-name", "expected_revision": 1},
                )
                if response.status == 422:
                    self.error(response, 422, "invalid_request", "id")
                else:
                    self.error(response, 404, "route_not_found")

    async def test_availability_requires_exactly_one_code_parameter(self):
        for query in ("", "?other=demo", "?code=demo&code=other"):
            with self.subTest(query=query):
                response = await self.request("GET", AVAILABILITY + query)
                self.error(response, 422, ("invalid_request", "invalid_code"))


class LinkAndStorageTests(WorkerContract):
    def setUp(self):
        super().setUp()
        self.db = D1()
        self.addCleanup(self.db.close)

    def seed_link(self, destination, code):
        link_id = self.db.seed(destination, code)
        return dict(self.db.connection.execute(
            "SELECT id, destination_url, code, clicks, revision FROM current_links WHERE id = ?",
            (link_id,),
        ).fetchone())

    async def post_link(self, destination, code=NO_BODY):
        payload = {"destination_url": destination}
        if code is not NO_BODY:
            payload["custom_code"] = code
        return await self.request("POST", LINKS, payload)

    async def create(self, destination, code=NO_BODY):
        body = self.json_response(await self.post_link(destination, code), 201)
        self.assertIs(body["created"], True)
        link = body["link"]
        self.assertEqual(set(link), {"id", "destination_url", "code", "clicks", "revision"})
        self.assertEqual(link["destination_url"], destination.strip())
        self.assertEqual(link["clicks"], 0)
        for field in ("id", "revision"):
            self.assertIs(type(link[field]), int)
            self.assertGreater(link[field], 0)
        if code is NO_BODY or code == "":
            self.assertRegex(link["code"], r"\A[A-Za-z0-9_-]{8}\Z")
        else:
            self.assertEqual(link["code"], code)
        return link

    async def lookup(self, destination):
        return self.json_response(
            await self.request("POST", LOOKUP, {"destination_url": destination}),
            200,
        )["link"]

    async def rename(self, link, code):
        return await self.request(
            "PATCH", f"{LINKS}/{link['id']}",
            {"custom_code": code, "expected_revision": link["revision"]},
        )

    async def assert_availability(self, code, available):
        result = self.json_response(await self.request("GET", AVAILABILITY + "?code=" + code), 200)
        self.assertEqual(result, {"code": code, "available": available})
        self.assertIs(result["available"], available)

    def assert_redirect(self, response, destination):
        self.assertEqual(response.status, 302, response.body)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertEqual(response.headers.get("Location"), destination)
        self.assertTrue(response.headers["Location"].isascii())

    async def test_empty_list_and_lookup_remain_read_only(self):
        self.assertEqual(self.json_response(await self.request("GET", LINKS), 200), {"links": []})
        self.assertIsNone(await self.lookup(DESTINATION))
        await self.assert_availability("available", True)
        self.assertEqual(self.db.connection.total_changes, 0)
        self.assertEqual(self.db.batches, [])

    async def test_create_uses_an_available_custom_name_and_accepts_valid_length_boundaries(self):
        for index, code in enumerate(("a-b", "a4" * 16)):
            with self.subTest(code=code):
                await self.assert_availability(code, True)
                link = await self.create(f"https://example.org/custom-{index}", code)
                await self.assert_availability(code, False)
                self.assertEqual(await self.lookup(link["destination_url"]), link)

    async def test_equivalent_spellings_reuse_the_first_destination_and_its_name(self):
        pairs = (
            ("  HTTPS://Example.org:443  ", "https://example.org/"),
            ("http://localhost:80", "http://LOCALHOST/"),
            ("http://[::1]:80", "http://[::1]/"),
            ("https://bücher.example/events?tag=a&tag=b#agenda", "https://xn--bcher-kva.example/events?tag=a&tag=b#agenda"),
        )
        for first, equivalent in pairs:
            with self.subTest(first=first, equivalent=equivalent):
                original = await self.create(first)
                self.assertEqual(await self.lookup(equivalent), original)
                response = self.json_response(await self.post_link(equivalent), 200)
                self.assertEqual(response, {"link": original, "created": False})

    async def test_different_custom_request_does_not_rename_a_known_destination(self):
        original = await self.create("https://example.org/known")
        response = self.json_response(
            await self.post_link(original["destination_url"], "other-name"), 200
        )
        self.assertEqual(response, {"link": original, "created": False})
        await self.assert_availability("other-name", True)

    async def test_destination_identity_preserves_path_port_query_and_fragment_spelling(self):
        suffixes = (
            "/Guide", "/guide", "/guide/", "/%47uide", "/%2f", "/%2F",
            "/a/../guide", "/O'Reilly", "/?a=1&a=2", "/?a=2&a=1", "/?a=1", "/?a=%31",
            "/#intro", "/#pricing", "/#", "/?", "/",
        )
        destinations = [f"https://example.org{suffix}" for suffix in suffixes]
        destinations.extend(("http://example.org/", "https://example.org:8443/"))
        ids = set()
        for destination in destinations:
            with self.subTest(destination=destination):
                link = await self.create(destination)
                self.assertEqual(await self.lookup(destination), link)
                self.assertNotIn(link["id"], ids)
                ids.add(link["id"])

    async def test_unicode_redirect_serializes_host_path_query_and_fragment(self):
        destination = "https://bücher.example/café?tag=a&tag=b#mañana"
        link = await self.create(destination)
        response = await self.request("GET", f"/{link['code']}")
        self.assert_redirect(response, "https://xn--bcher-kva.example/caf%C3%A9?tag=a&tag=b#ma%C3%B1ana")
        self.assertEqual(await self.lookup(destination), {**link, "clicks": 1})

    async def test_generator_uses_nonce_followed_by_utf8_original_and_keeps_exact_code(self):
        with patch("storage.token_bytes", return_value=bytes(16)) as nonce:
            link = await self.create(f"  {DESTINATION}  ", "")
        nonce.assert_called_once_with(16)
        self.assertEqual(link["code"], GENERATED_CODES[0])
        self.assert_redirect(await self.request("GET", f"/{link['code']}"), "https://example.org/caf%C3%A9?a=1&a=2#agenda")

    async def test_confirmed_generated_collision_retries_with_a_fresh_nonce(self):
        self.db.seed("https://example.org/occupied", GENERATED_CODES[0])
        with patch("storage.token_bytes", side_effect=[bytes(16), b"\x01" * 16]) as nonce:
            link = await self.create(DESTINATION)
        self.assertEqual(nonce.call_args_list, [call(16), call(16)])
        self.assertEqual(link["code"], GENERATED_CODES[1])
        self.assertEqual(self.db.connection.execute("SELECT count(*) FROM links").fetchone()[0], 2)

    async def test_five_confirmed_generated_collisions_return_unavailable_without_an_orphan(self):
        for i, code in enumerate(GENERATED_CODES):
            self.db.seed(f"https://example.org/occupied-{i}", code)
        with patch("storage.token_bytes", side_effect=[bytes([i]) * 16 for i in range(5)]) as nonce:
            response = await self.post_link(DESTINATION)
        self.error(response, 503, "code_generation_unavailable")
        self.assertEqual(nonce.call_args_list, [call(16)] * 5)
        self.assertIsNone(await self.lookup(DESTINATION))
        self.assertEqual(self.db.connection.execute("SELECT count(*) FROM links").fetchone()[0], 5)

    async def test_custom_collision_in_the_create_batch_rolls_back_the_destination(self):
        destination = "https://example.org/contender"
        self.db.before_write = lambda connection: self.db.seed("https://example.org/winner", "claimed")
        self.error(await self.post_link(destination, "claimed"), 409, "code_taken", "custom_code")
        self.assertEqual(self.db.connection.execute("SELECT count(*) FROM links").fetchone()[0], 1)
        self.assertIsNone(await self.lookup(destination))

    async def test_duplicate_destination_wins_when_the_requested_code_is_also_taken(self):
        requested = "also-taken"
        self.db.seed("https://example.org/unrelated", requested)
        destination = "https://example.org/racing-destination"
        self.db.before_write = lambda connection: self.db.seed(destination, "race-winner")
        response = self.json_response(await self.post_link(destination, requested), 200)
        self.assertIs(response["created"], False)
        self.assertEqual(response["link"], await self.lookup(destination))
        self.assertEqual(response["link"]["code"], "race-winner")

    async def test_unexplained_unique_error_never_claims_the_requested_name_is_taken(self):
        def fail_insert(statement):
            if statement.sql.lstrip().upper().startswith("INSERT"):
                self.db.after_statement = None
                raise JsException("Error: D1_ERROR: UNIQUE constraint failed: link_codes.code: SQLITE_CONSTRAINT")

        self.db.after_statement = fail_insert
        self.error(await self.post_link(DESTINATION), 500, "internal_error")
        self.assertIsNone(await self.lookup(DESTINATION))

    async def test_list_orders_by_creation_and_renames_do_not_reset_the_count_or_id(self):
        first = self.seed_link("https://example.org/first", "first-name")
        second = self.seed_link("https://example.org/second", "second-name")
        self.assert_redirect(await self.request("GET", "/first-name"), first["destination_url"])
        renamed = self.json_response(await self.rename(first, "after-click"), 200)["link"]
        self.assertGreater(renamed["revision"], first["revision"] + 1)
        self.assertEqual(renamed, {**first, "code": "after-click", "clicks": 1, "revision": renamed["revision"]})
        self.assertEqual(
            self.json_response(await self.request("GET", LINKS), 200),
            {"links": [second, renamed]},
        )

    async def test_noop_and_stale_same_name_edits_do_not_issue_another_revision(self):
        first = self.seed_link("https://example.org/name", "original")
        self.assertEqual(self.json_response(await self.rename(first, "original"), 200)["link"], first)
        current = self.json_response(await self.rename(first, "current"), 200)["link"]
        self.assertEqual(self.json_response(await self.rename(first, "current"), 200)["link"], current)
        self.assertEqual(await self.lookup(first["destination_url"]), current)
        self.assertEqual(self.db.connection.execute("SELECT count(*) FROM link_codes").fetchone()[0], 2)

    async def test_conflicting_rename_returns_the_latest_link_and_keeps_draft_available(self):
        first = self.seed_link("https://example.org/name", "original")
        current = self.json_response(await self.rename(first, "current"), 200)["link"]
        stale = self.error(await self.rename(first, "another-name"), 409, "stale_revision")
        self.assertEqual(stale["link"], current)
        await self.assert_availability("another-name", True)

    async def test_rename_guard_stops_two_editors_writing_different_names_between_read_and_insert(self):
        first = self.seed_link("https://example.org/name", "original")

        def competing_rename(connection):
            connection.execute("INSERT INTO link_codes (link_id, code) VALUES (?, ?)", (first["id"], "winner"))

        self.db.before_write = competing_rename
        response = self.error(await self.rename(first, "loser"), 409, "stale_revision")
        self.assertEqual(response["link"], await self.lookup(first["destination_url"]))
        self.assertEqual(response["link"]["code"], "winner")
        await self.assert_availability("loser", True)

    async def test_guarded_rename_that_loses_to_the_same_name_returns_success(self):
        first = self.seed_link("https://example.org/name", "original")

        def competing_rename(connection):
            connection.execute("INSERT INTO link_codes (link_id, code) VALUES (?, ?)", (first["id"], "shared"))

        self.db.before_write = competing_rename
        response = self.json_response(await self.rename(first, "shared"), 200)
        self.assertEqual(response["link"], await self.lookup(first["destination_url"]))
        self.assertEqual(response["link"]["code"], "shared")
        self.assertEqual(self.db.connection.execute("SELECT count(*) FROM link_codes").fetchone()[0], 2)

    async def test_guarded_rename_reports_not_found_if_the_link_disappears_before_insert(self):
        first = self.seed_link("https://example.org/name", "original")

        def remove_fixture(connection):
            connection.execute("DELETE FROM link_codes WHERE link_id = ?", (first["id"],))
            connection.execute("DELETE FROM links WHERE id = ?", (first["id"],))

        self.db.before_write = remove_fixture
        self.error(await self.rename(first, "new-name"), 404, "link_not_found")

    async def test_historical_name_is_occupied_even_for_its_original_link(self):
        first = self.seed_link("https://example.org/name", "original")
        current = self.json_response(await self.rename(first, "current"), 200)["link"]
        await self.assert_availability("original", False)
        await self.assert_availability("current", False)
        self.error(await self.rename(current, "original"), 409, "code_taken", "custom_code")
        self.error(await self.post_link("https://example.org/new-owner", "original"), 409, "code_taken", "custom_code")
        self.assert_redirect(await self.request("GET", "/original"), first["destination_url"])

    async def test_rename_claimed_by_another_link_after_read_returns_code_taken(self):
        first = self.seed_link("https://example.org/first", "first-name")
        second = self.seed_link("https://example.org/second", "second-name")

        def claim_code(connection):
            connection.execute("INSERT INTO link_codes (link_id, code) VALUES (?, ?)", (second["id"], "claimed"))

        self.db.before_write = claim_code
        self.error(await self.rename(first, "claimed"), 409, "code_taken", "custom_code")
        self.assertEqual(await self.lookup(first["destination_url"]), first)
        await self.assert_availability("claimed", False)

    async def test_missing_link_returns_json_404_on_rename(self):
        response = await self.rename({"id": 42, "revision": 1}, "new-code")
        self.error(response, 404, "link_not_found")

    async def test_public_generated_code_matches_exact_case_and_increments_using_one_bound_write(self):
        destination = "https://example.org/generated"
        self.db.seed(destination, "-_A--z09")
        self.html_error(await self.request("GET", "/-_a--z09"), 404)
        self.db.statements.clear()
        self.assert_redirect(await self.request("GET", "/-_A--z09"), destination)
        self.assertEqual(len(self.db.statements), 1)
        statement = self.db.statements[0]
        self.assertRegex(" ".join(statement.sql.split()).upper(), r"\bUPDATE\b.*\bRETURNING\b")
        self.assertEqual(statement.parameters, ("-_A--z09",))
        self.assertEqual((await self.lookup(destination))["clicks"], 1)
        self.assertEqual(self.assets.paths, [])

    async def test_old_and_new_aliases_share_click_count_and_non_gets_do_not_touch_d1(self):
        destination = "https://example.org/clicks"
        original = self.seed_link(destination, "old-name")
        current = self.json_response(await self.rename(original, "new-name"), 200)["link"]
        self.db.statements.clear()
        head = await self.request("HEAD", "/new-name")
        self.assertEqual((head.status, head.headers.get("Allow")), (405, "GET"))
        preflight = await self.request(
            "OPTIONS", "/old-name",
            headers={"Origin": "http://example.org", "Access-Control-Request-Method": "GET"},
        )
        self.assertEqual(preflight.status, 405)
        self.assertEqual(self.db.statements, [])
        await self.assert_availability("old-name", False)
        self.assertEqual((await self.lookup(destination))["clicks"], 0)

        visits = [self.request("GET", f"/{code}") for code in ("old-name", "new-name") * 5]
        for response in await asyncio.gather(*visits):
            self.assert_redirect(response, destination)
        self.assertEqual(await self.lookup(destination), {**current, "clicks": 10})

    async def test_d1_outage_returns_safe_api_json_and_public_html(self):
        self.db.failure = JsException(TRANSIENT)
        self.error(await self.request("GET", LINKS), 503, "storage_unavailable")
        self.html_error(await self.request("GET", "/some-code"), 503)

    async def test_lookup_reconciles_a_create_after_the_batch_commits_but_its_response_is_lost(self):
        def lose_response():
            raise JsException(TRANSIENT)

        self.db.after_commit = lose_response
        self.error(await self.post_link(DESTINATION), 503, "storage_unavailable")
        self.assertEqual(len(self.db.batches), 1)
        persisted = await self.lookup(DESTINATION)
        self.assertEqual(persisted["destination_url"], DESTINATION)
        self.assertEqual(persisted["clicks"], 0)

    async def test_lookup_reconciles_a_rename_after_its_write_response_is_lost(self):
        original = self.seed_link("https://example.org/name", "original")

        def lose_response():
            raise JsException(TRANSIENT)

        self.db.after_commit = lose_response
        self.error(await self.rename(original, "current"), 503, "storage_unavailable")
        self.assertEqual(
            self.db.connection.execute("SELECT count(*) FROM link_codes").fetchone()[0], 2
        )
        persisted = await self.lookup(original["destination_url"])
        self.assertEqual(persisted["id"], original["id"])
        self.assertGreater(persisted["revision"], original["revision"])
        self.assertEqual(persisted["code"], "current")
        self.assert_redirect(await self.request("GET", "/original"), original["destination_url"])

    async def test_unexpected_d1_error_does_not_leak_raw_details_or_report_a_conflict(self):
        self.db.failure = JsException("Error: D1_ERROR: no such table: private_query_contents")
        response = await self.post_link(DESTINATION)
        self.error(response, 500, "internal_error")
        self.assertNotIn("private_query_contents", response.body)
        self.assertNotIn("a=1&a=2", response.body)

    async def test_unexpected_implementation_exception_returns_uncached_json_500(self):
        self.db.failure = RuntimeError("private diagnostic")
        response = await self.request("GET", LINKS)
        self.error(response, 500, "internal_error")
        self.assertNotIn("private diagnostic", response.body)

    async def test_redirect_does_not_retry_when_the_update_commits_and_its_response_is_lost(self):
        destination = "https://example.org/lost-response"
        self.db.seed(destination, "lost-response")

        def lose_response(statement):
            self.db.after_statement = None
            raise JsException(TRANSIENT)

        self.db.after_statement = lose_response
        self.html_error(await self.request("GET", "/lost-response"), 503)
        self.assertEqual(len(self.db.statements), 1)
        self.assertEqual((await self.lookup(destination))["clicks"], 1)

