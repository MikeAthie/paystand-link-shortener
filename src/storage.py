from base64 import urlsafe_b64encode
from secrets import token_bytes

from pyodide.ffi import JsException


LINK_FIELDS = "id, destination_url, code, clicks, revision"
FIND_DESTINATION = f"SELECT {LINK_FIELDS} FROM current_links WHERE destination_key = ?"
MAX_CODE_ATTEMPTS = 5


class CodeGenerationUnavailable(Exception):
    pass


async def find_destination(db, key):
    row = await db.prepare(FIND_DESTINATION).bind(key).first()
    return row


async def list_links(db):
    rows = await db.prepare(f"SELECT {LINK_FIELDS} FROM current_links ORDER BY id DESC").all()
    return rows.results


async def create_link(db, destination, key):
    existing = await find_destination(db, key)
    if existing is not None:
        return existing, False

    for _ in range(MAX_CODE_ATTEMPTS):
        code = urlsafe_b64encode(token_bytes(6)).decode("ascii")
        statements = [
            db.prepare(
                "INSERT INTO links (destination_url, destination_key) VALUES (?, ?)"
            ).bind(destination, key),
            db.prepare(
                "INSERT INTO link_codes (code, link_id) SELECT ?, id FROM links WHERE destination_key = ?"
            ).bind(code, key),
            db.prepare(FIND_DESTINATION).bind(key),
        ]
        try:
            results = await db.batch(statements)
        except JsException as error:
            detail = str(error)
            if "UNIQUE constraint failed" not in detail:
                raise
            existing = await find_destination(db, key)
            if existing is not None:
                return existing, False
            if "UNIQUE constraint failed: link_codes.code" not in detail:
                raise
        else:
            return results[2].results[0], True

    raise CodeGenerationUnavailable


async def count_redirect(db, code):
    return await db.prepare(
        """
        UPDATE links SET clicks = clicks + 1
        WHERE id = (SELECT link_id FROM link_codes WHERE code = ?)
        RETURNING destination_url
        """
    ).bind(code).first("destination_url")
