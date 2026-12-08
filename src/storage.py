from base64 import urlsafe_b64encode
from hashlib import sha256
from secrets import token_bytes

from pyodide.ffi import JsException


LINK_FIELDS = "id, destination_url, code, clicks, revision"
FIND_DESTINATION = f"SELECT {LINK_FIELDS} FROM current_links WHERE destination_key = ?"
FIND_LINK = f"SELECT {LINK_FIELDS} FROM current_links WHERE id = ?"
MAX_CODE_ATTEMPTS = 5
DESTINATION_COLLISION = "UNIQUE constraint failed: links.destination_key"
CODE_COLLISION = "UNIQUE constraint failed: link_codes.code"


class CodeGenerationUnavailable(Exception):
    pass


class CodeTaken(Exception):
    pass


class StaleRevision(Exception):
    def __init__(self, link):
        super().__init__("The link has changed.")
        self.link = link


async def find_destination(db, key):
    return await db.prepare(FIND_DESTINATION).bind(key).first()


async def list_links(db):
    rows = await db.prepare(f"SELECT {LINK_FIELDS} FROM current_links ORDER BY id DESC").all()
    return rows.results


async def is_code_available(db, code):
    taken = await db.prepare(
        "SELECT EXISTS(SELECT 1 FROM link_codes WHERE code = ?) AS taken"
    ).bind(code).first("taken")
    return not taken


def generate_code(destination):
    digest = sha256(token_bytes(16) + destination.encode("utf-8")).digest()
    return urlsafe_b64encode(digest[:6]).decode("ascii")


async def create_link(db, destination, key, custom_code=None):
    existing = await find_destination(db, key)
    if existing is not None:
        return existing, False

    generated = custom_code is None
    attempts = MAX_CODE_ATTEMPTS if generated else 1
    for _ in range(attempts):
        code = generate_code(destination) if generated else custom_code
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
            if DESTINATION_COLLISION not in detail and CODE_COLLISION not in detail:
                raise
            existing = await find_destination(db, key)
            if existing is not None:
                return existing, False
            if CODE_COLLISION not in detail or await is_code_available(db, code):
                raise
            if not generated:
                raise CodeTaken(code) from error
        else:
            return results[2].results[0], True

    raise CodeGenerationUnavailable


async def rename_link(db, link_id, custom_code, expected_revision):
    existing = await db.prepare(FIND_LINK).bind(link_id).first()
    if existing is None or existing.code == custom_code:
        return existing
    if existing.revision != expected_revision:
        raise StaleRevision(existing)

    statements = [
        db.prepare(
            """
            INSERT INTO link_codes (code, link_id)
            SELECT ?1, id FROM current_links
            WHERE id = ?2 AND revision = ?3 AND code <> ?1
            RETURNING seq
            """
        ).bind(custom_code, link_id, expected_revision),
        db.prepare(FIND_LINK).bind(link_id),
    ]
    try:
        inserted, current = await db.batch(statements)
    except JsException as error:
        if CODE_COLLISION not in str(error):
            raise
        latest = await db.prepare(FIND_LINK).bind(link_id).first()
        if latest is None or latest.code == custom_code:
            return latest
        if not await is_code_available(db, custom_code):
            raise CodeTaken(custom_code) from error
        raise

    if len(current.results) == 0:
        return None
    link = current.results[0]
    if len(inserted.results) or link.code == custom_code:
        return link
    raise StaleRevision(link)


async def count_redirect(db, code):
    return await db.prepare(
        """
        UPDATE links SET clicks = clicks + 1
        WHERE id = (SELECT link_id FROM link_codes WHERE code = ?)
        RETURNING destination_url
        """
    ).bind(code).first("destination_url")
