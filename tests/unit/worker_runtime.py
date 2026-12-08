"""Exercise the Worker entry point with Node's URL, SQLite, and runtime doubles.

These fixtures do not reproduce Pyodide conversion or live D1 error objects.
"""

import importlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qsl


ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://localhost:8787"
MIGRATION = ROOT / "migrations" / "0001_links.sql"


class Headers(dict):
    def __init__(self, values=()):
        super().__init__((name.lower(), value) for name, value in dict(values).items())

    def get(self, name, default=None):
        return super().get(name.lower(), default)

    def __getitem__(self, name):
        return super().__getitem__(name.lower())


class Request:
    def __init__(self, method, path, body, headers):
        self.method = method
        self.url = ORIGIN + path
        self.headers = Headers(headers)
        self.body = body
        self.js_object = self

    async def text(self):
        return self.body

    async def json(self):
        return json.loads(self.body)


class Response:
    def __init__(self, body=None, *, status=200, headers=None):
        self.body = body or ""
        self.status = status
        self.headers = Headers(headers or {})

    @classmethod
    def json(cls, payload, *, status=200, headers=None):
        values = Headers(headers or {})
        values.setdefault("content-type", "application/json")
        return cls(json.dumps(payload), status=status, headers=values)


class WorkerEntrypoint:
    def __init__(self, env):
        self.env = env


class JsException(Exception):
    pass


class SearchParams:
    def __init__(self, search):
        self.pairs = parse_qsl(search.removeprefix("?"), keep_blank_values=True)

    def get(self, name):
        return next((value for key, value in self.pairs if key == name), None)

    def getAll(self, name):
        return [value for key, value in self.pairs if key == name]


class URL:
    # Use Node's WHATWG URL so the fixture does not duplicate URL serialization.
    @staticmethod
    @lru_cache(maxsize=256)
    def new(raw):
        result = subprocess.run(
            [
                "node", "-e",
                """
                const fs = require("node:fs");
                const raw = JSON.parse(fs.readFileSync(0, "utf8"));
                let url;
                try {
                  url = new URL(raw);
                } catch (error) {
                  process.exit(2);
                }
                const fields = ["href", "protocol", "origin", "host", "hostname",
                                "port", "pathname", "search", "hash", "username", "password"];
                process.stdout.write(JSON.stringify(Object.fromEntries(
                  fields.map(field => [field, url[field]])
                )));
                """,
            ],
            input=json.dumps(raw),
            capture_output=True,
            encoding="utf-8",
            timeout=5,
        )
        if result.returncode == 2:
            raise JsException("TypeError: Invalid URL")
        result.check_returncode()
        fields = json.loads(result.stdout)
        return SimpleNamespace(**fields, searchParams=SearchParams(fields["search"]))


def worker_runtime():
    workers = ModuleType("workers")
    workers.WorkerEntrypoint = WorkerEntrypoint
    workers.Response = Response
    js = ModuleType("js")
    js.URL = URL
    js.Object = SimpleNamespace(fromEntries=dict)
    ffi = ModuleType("pyodide.ffi")
    ffi.JsException = JsException
    ffi.to_js = lambda value, **options: value
    pyodide = ModuleType("pyodide")
    pyodide.ffi = ffi
    return patch.dict(sys.modules, {
        "workers": workers,
        "js": js,
        "pyodide": pyodide,
        "pyodide.ffi": ffi,
    })


def load_worker():
    with (ROOT / "wrangler.toml").open("rb") as config:
        entry = ROOT / tomllib.load(config)["main"]
    if not entry.is_file():
        raise AssertionError(f"The configured Worker entry point is missing: {entry}")
    sys.path.insert(0, str(entry.parent))
    try:
        return importlib.import_module(entry.stem).Default
    finally:
        sys.path.pop(0)


class Assets:
    def __init__(self):
        self.paths = []

    async def fetch(self, request):
        path = request.url.removeprefix(ORIGIN).split("?", 1)[0]
        self.paths.append(path)
        content = {"/": "<main>Built React app</main>", "/assets/app.js": "/* bundle */"}
        body = content.get(path)
        return Response(body, status=200 if body is not None else 404)


class Row(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error

    def to_py(self):
        return dict(self)


@dataclass(frozen=True)
class Statement:
    db: object
    sql: str
    parameters: tuple = ()

    @property
    def writes(self):
        # The callbacks model a second request arriving just before a write.
        return re.search(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\b", self.sql, re.IGNORECASE)

    def bind(self, *parameters):
        return Statement(self.db, self.sql, parameters)

    async def run(self):
        return self.db.execute(self)

    async def all(self):
        return self.db.execute(self)

    async def first(self, column=None):
        rows = self.db.execute(self).results
        if not rows:
            return None
        row = rows[0]
        return row if column is None else row[column]


class D1:
    """Executes the Worker's SQL in SQLite, with deterministic fault injection."""

    def __init__(self):
        migration = Path(os.environ.get("PYSTAND_TEST_MIGRATION", MIGRATION))
        self.connection = sqlite3.connect(":memory:", isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        try:
            self.connection.execute("PRAGMA foreign_keys = ON")
            self.connection.executescript(migration.read_text(encoding="utf-8-sig"))
        except BaseException:
            self.connection.close()
            raise
        self.statements = []
        self.batches = []
        self.before_write = None
        self.after_commit = None
        self.after_statement = None
        self.failure = None

    def close(self):
        self.connection.close()

    def prepare(self, sql):
        return Statement(self, sql)

    def execute(self, statement):
        self.statements.append(statement)
        in_batch = self.connection.in_transaction
        if not in_batch and statement.writes:
            self.run_before_write()
        if self.failure is not None:
            raise self.failure
        try:
            cursor = self.connection.execute(statement.sql, statement.parameters)
            rows = [Row(row) for row in cursor.fetchall()]
        except sqlite3.IntegrityError as error:
            raise JsException(f"Error: D1_ERROR: {error}: SQLITE_CONSTRAINT") from error
        if self.after_statement is not None:
            self.after_statement(statement)
        changes = max(0, cursor.rowcount)
        if not in_batch and changes:
            self.run_after_commit()
        return Row(success=True, results=rows, meta=Row(changes=changes))

    async def batch(self, statements):
        statements = tuple(statements)
        self.batches.append(statements)
        if any(statement.writes for statement in statements):
            self.run_before_write()
        self.connection.execute("BEGIN")
        try:
            results = [self.execute(statement) for statement in statements]
            self.connection.execute("COMMIT")
        except BaseException:
            self.connection.execute("ROLLBACK")
            raise
        if any(result.meta.changes for result in results):
            self.run_after_commit()
        return results

    def run_before_write(self):
        if self.before_write is not None:
            callback, self.before_write = self.before_write, None
            callback(self.connection)

    def run_after_commit(self):
        if self.after_commit is not None:
            callback, self.after_commit = self.after_commit, None
            callback()

    def seed(self, destination, code):
        link_id = self.connection.execute(
            "INSERT INTO links (destination_url, destination_key) VALUES (?, ?)",
            (destination, destination),
        ).lastrowid
        self.connection.execute(
            "INSERT INTO link_codes (link_id, code) VALUES (?, ?)", (link_id, code)
        )
        return link_id

