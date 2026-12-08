"""Exercise the link storage contract against the initial D1 migration in SQLite."""

import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest


MIGRATION = Path(__file__).resolve().parents[2] / "migrations" / "0001_links.sql"
DESTINATION = "HTTPS://Example.org:443"
DESTINATION_KEY = "https://example.org/"
OTHER_DESTINATION = "https://example.net/"


class StorageContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        override = os.environ.get("PYSTAND_TEST_MIGRATION")
        migration = Path(override) if override else MIGRATION
        if not override and not migration.is_file():
            raise unittest.SkipTest("waiting for migrations/0001_links.sql")
        cls.migration_sql = migration.read_text(encoding="utf-8-sig")

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "links.sqlite3"
        self.db = self.open_database()
        self.db.executescript(self.migration_sql)

    def open_database(self):
        db = sqlite3.connect(self.database_path)
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def create_link(self, destination_url, destination_key, code):
        with self.db:
            self.db.execute(
                "INSERT INTO links (destination_url, destination_key) VALUES (?, ?)",
                (destination_url, destination_key),
            )
            self.db.execute(
                """
                INSERT INTO link_codes (code, link_id)
                SELECT ?, id FROM links WHERE destination_key = ?
                """,
                (code, destination_key),
            )
        return self.current_link(destination_key)

    def current_link(self, destination_key):
        return self.db.execute(
            """
            SELECT id, destination_url, code, clicks, revision
            FROM current_links WHERE destination_key = ?
            """,
            (destination_key,),
        ).fetchone()

    def issue_alias(self, code, link_id, expected_revision):
        with self.db:
            return self.db.execute(
                """
                INSERT INTO link_codes (code, link_id)
                SELECT ?, l.id FROM links AS l
                WHERE l.id = ?
                  AND (
                      SELECT c.seq FROM link_codes AS c
                      WHERE c.link_id = l.id ORDER BY c.seq DESC LIMIT 1
                  ) = ?
                RETURNING seq
                """,
                (code, link_id, expected_revision),
            ).fetchone()

    def count_redirect(self, code):
        with self.db:
            return self.db.execute(
                """
                UPDATE links SET clicks = clicks + 1
                WHERE id = (SELECT link_id FROM link_codes WHERE code = ?)
                RETURNING destination_url
                """,
                (code,),
            ).fetchone()

    def test_destination_keys_are_unique_and_compared_exactly(self):
        key = "https://example.org/Guide"
        distinct_key = "https://example.org/guide"
        original = self.create_link("https://Example.org/Guide", key, "guide-one")

        with self.assertRaises(sqlite3.IntegrityError):
            self.create_link(key, key, "guide-two")

        self.assertEqual(dict(self.current_link(key)), dict(original))
        lower_case = self.create_link(distinct_key, distinct_key, "guide-two")
        self.assertNotEqual(original["id"], lower_case["id"])
        self.assertEqual(self.current_link(key)["id"], original["id"])
        self.assertEqual(self.current_link(distinct_key)["id"], lower_case["id"])
        self.assertIsNone(self.current_link("https://example.org/GUIDE"))

    def test_code_namespace_includes_current_and_historical_codes(self):
        original = self.create_link(DESTINATION, DESTINATION_KEY, "AbCd_12-")
        self.assertIsNotNone(
            self.issue_alias("summer-demo", original["id"], original["revision"])
        )
        other = self.create_link(OTHER_DESTINATION, OTHER_DESTINATION, "other-demo")

        for claimed_code in ("AbCd_12-", "summer-demo"):
            with self.subTest(code=claimed_code):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.issue_alias(claimed_code, other["id"], other["revision"])
                self.assertEqual(
                    dict(self.current_link(OTHER_DESTINATION)), dict(other)
                )

    def test_code_lookup_is_exact_case(self):
        self.create_link(DESTINATION, DESTINATION_KEY, "AbCd_12-")
        self.assertIsNone(self.count_redirect("ABCD_12-"))
        self.assertEqual(self.current_link(DESTINATION_KEY)["clicks"], 0)

        self.create_link(OTHER_DESTINATION, OTHER_DESTINATION, "abcd_12-")
        self.assertEqual(self.count_redirect("AbCd_12-")["destination_url"], DESTINATION)
        self.assertEqual(
            self.count_redirect("abcd_12-")["destination_url"], OTHER_DESTINATION
        )
        self.assertIsNone(self.count_redirect("ABCD_12-"))
        self.assertEqual(self.current_link(DESTINATION_KEY)["clicks"], 1)
        self.assertEqual(self.current_link(OTHER_DESTINATION)["clicks"], 1)

    def test_codes_require_an_existing_link(self):
        for link_id, error_name in (
            (None, "SQLITE_CONSTRAINT_NOTNULL"),
            (999, "SQLITE_CONSTRAINT_FOREIGNKEY"),
        ):
            with self.subTest(link_id=link_id):
                with self.assertRaises(sqlite3.IntegrityError) as error, self.db:
                    self.db.execute(
                        "INSERT INTO link_codes (code, link_id) VALUES (?, ?)",
                        ("orphan-demo", link_id),
                    )
                self.assertEqual(error.exception.sqlite_errorname, error_name)

        self.assertIsNone(self.count_redirect("orphan-demo"))
        self.assertIsNotNone(self.create_link(DESTINATION, DESTINATION_KEY, "real-demo"))

    def test_alias_updates_current_code_and_revision_under_the_same_link_id(self):
        original = self.create_link(DESTINATION, DESTINATION_KEY, "spring-demo")
        other = self.create_link(OTHER_DESTINATION, OTHER_DESTINATION, "other-demo")

        issued = self.issue_alias("summer-demo", original["id"], original["revision"])
        self.assertIsNotNone(issued)
        self.assertNotEqual(issued["seq"], original["revision"])
        current = self.current_link(DESTINATION_KEY)
        self.assertEqual(
            dict(current),
            dict(original, code="summer-demo", revision=issued["seq"]),
        )
        self.assertEqual(dict(self.current_link(OTHER_DESTINATION)), dict(other))
        self.assertIsNone(
            self.issue_alias("stale-demo", original["id"], original["revision"])
        )
        self.assertEqual(dict(self.current_link(DESTINATION_KEY)), dict(current))

    def test_historical_and_current_codes_share_one_count(self):
        original = self.create_link(DESTINATION, DESTINATION_KEY, "spring-demo")
        self.assertEqual(self.count_redirect("spring-demo")["destination_url"], DESTINATION)
        issued = self.issue_alias("summer-demo", original["id"], original["revision"])
        self.assertIsNotNone(issued)

        for code in ("spring-demo", "summer-demo"):
            self.assertEqual(self.count_redirect(code)["destination_url"], DESTINATION)
        self.assertIsNone(self.count_redirect("missing-demo"))

        rows = self.db.execute(
            "SELECT id, destination_url, code, clicks, revision FROM current_links"
        ).fetchall()
        self.assertEqual(
            [tuple(row) for row in rows],
            [(original["id"], DESTINATION, "summer-demo", 3, issued["seq"])],
        )

    def test_initial_code_collision_rolls_back_the_destination(self):
        original = self.create_link(DESTINATION, DESTINATION_KEY, "spring-demo")
        with self.assertRaises(sqlite3.IntegrityError) as error:
            self.create_link(OTHER_DESTINATION, OTHER_DESTINATION, "spring-demo")
        self.assertEqual(error.exception.sqlite_errorname, "SQLITE_CONSTRAINT_UNIQUE")

        # An orphan destination would be invisible in current_links.
        self.assertIsNone(
            self.db.execute(
                "SELECT id FROM links WHERE destination_key = ?", (OTHER_DESTINATION,)
            ).fetchone()
        )
        self.assertEqual(dict(self.current_link(DESTINATION_KEY)), dict(original))
        self.assertIsNotNone(
            self.create_link(OTHER_DESTINATION, OTHER_DESTINATION, "other-demo")
        )

    def test_link_aliases_and_count_persist_after_reopen(self):
        original = self.create_link(DESTINATION, DESTINATION_KEY, "spring-demo")
        self.assertIsNotNone(
            self.issue_alias("summer-demo", original["id"], original["revision"])
        )
        self.assertIsNotNone(self.count_redirect("spring-demo"))
        self.assertIsNotNone(self.count_redirect("summer-demo"))
        before_close = dict(self.current_link(DESTINATION_KEY))

        self.db.close()
        self.db = self.open_database()
        self.assertEqual(dict(self.current_link(DESTINATION_KEY)), before_close)
        self.assertEqual(self.count_redirect("spring-demo")["destination_url"], DESTINATION)
        self.assertEqual(self.count_redirect("summer-demo")["destination_url"], DESTINATION)
        self.assertEqual(
            dict(self.current_link(DESTINATION_KEY)), dict(before_close, clicks=4)
        )


if __name__ == "__main__":
    unittest.main()
