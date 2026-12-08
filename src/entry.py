import re
from json import loads
from urllib.parse import parse_qs, urlsplit

from pyodide.ffi import JsException
from workers import Response, WorkerEntrypoint

from destinations import redirect_location, validate_destination
from storage import (
    CodeGenerationUnavailable,
    CodeTaken,
    StaleRevision,
    count_redirect,
    create_link,
    find_destination,
    is_code_available,
    list_links,
    rename_link,
)


CUSTOM_CODE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
GENERATED_CODE = re.compile(r"[A-Za-z0-9_-]{8}")
RESERVED_CODES = {"api", "assets"}
LINK_PATH = re.compile(r"/api/links/([0-9]+)")
NO_STORE = {"Cache-Control": "no-store"}
TRANSIENT_D1_ERRORS = (
    "sqlite_busy",
    "d1 db is overloaded",
    "d1 db reset because",
    "d1 db storage operation exceeded timeout",
    "caused object to be reset",
    "cannot resolve d1 db due to transient issue",
    "replica disconnected from primary",
    "network connection lost",
    "timed out",
)


class RequestError(Exception):
    def __init__(self, status, code, message, field=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.field = field


def json_response(body, status=200, headers=None):
    return Response.json(body, status=status, headers={**NO_STORE, **(headers or {})})


def api_error(status, code, message, field=None, headers=None, **details):
    error = {"code": code, "message": message}
    if field is not None:
        error["field"] = field
    return json_response({"error": error, **details}, status, headers)


def public_error(status, title, detail, headers=None):
    body = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Pystand</title>
<style>
body {{ font: 1rem/1.5 system-ui, sans-serif; color: #171717; max-width: 36rem; margin: 4rem auto; padding: 0 1.5rem; }}
a {{ color: inherit; }}
</style>
</head>
<body><main><p>HTTP {status}</p><h1>{title}</h1><p>{detail}</p><p><a href="/">Back to your links</a></p></main></body>
</html>"""
    return Response(
        body,
        status=status,
        headers={"Content-Type": "text/html; charset=utf-8", **NO_STORE, **(headers or {})},
    )


def known_storage_failure(error):
    if not isinstance(error, JsException):
        return False
    message = str(error).lower()
    return any(phrase in message for phrase in TRANSIENT_D1_ERRORS)


def reject_json_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


async def read_json(request, allowed_fields):
    content_type = (request.headers.get("Content-Type") or "").partition(";")[0].strip().lower()
    if content_type != "application/json":
        raise RequestError(415, "unsupported_media_type", "Send the request as JSON.")
    try:
        payload = loads(await request.text(), parse_constant=reject_json_constant)
    except (ValueError, JsException) as error:
        raise RequestError(400, "invalid_json", "Send a valid JSON object.") from error
    if not isinstance(payload, dict):
        raise RequestError(422, "invalid_request", "Send a JSON object.")
    for field in payload:
        if field not in allowed_fields:
            raise RequestError(422, "invalid_request", "Remove the unrecognized field.", field)
    return payload


def destination_input(payload):
    try:
        return validate_destination(payload.get("destination_url"))
    except ValueError as error:
        raise RequestError(422, "invalid_destination", str(error), "destination_url") from error


def matches_custom_code(code):
    return 3 <= len(code) <= 32 and CUSTOM_CODE.fullmatch(code) is not None


def validate_code(code, field):
    if not isinstance(code, str) or not matches_custom_code(code):
        raise RequestError(
            422, "invalid_code",
            "Use 3–32 lowercase letters or digits with single hyphens between groups.", field,
        )
    if code in RESERVED_CODES:
        raise RequestError(422, "reserved_code", "Choose a name that is not reserved.", field)
    return code


async def lookup(db, request):
    payload = await read_json(request, {"destination_url"})
    _, key = destination_input(payload)
    return json_response({"link": await find_destination(db, key)})


async def availability(db, request):
    params = parse_qs(urlsplit(request.url).query, keep_blank_values=True)
    if params.keys() != {"code"} or len(params["code"]) != 1:
        raise RequestError(422, "invalid_request", "Supply one code to check.", "code")
    code = validate_code(params["code"][0], "code")
    return json_response({"code": code, "available": await is_code_available(db, code)})


async def create(db, request):
    payload = await read_json(request, {"destination_url", "custom_code"})
    destination, key = destination_input(payload)
    code = payload.get("custom_code", "")
    custom_code = None if code == "" else validate_code(code, "custom_code")
    link, created = await create_link(db, destination, key, custom_code)
    return json_response({"link": link, "created": created}, 201 if created else 200)


async def links(db, _request):
    return json_response({"links": await list_links(db)})


async def rename(db, request, link_id):
    payload = await read_json(request, {"custom_code", "expected_revision"})
    # SQLite compares bound decimal text to the integer ID without passing a BigInt through FFI.
    link_id = link_id.lstrip("0")
    if not link_id:
        raise RequestError(422, "invalid_request", "Provide a positive link ID.", "id")
    code = validate_code(payload.get("custom_code"), "custom_code")
    revision = payload.get("expected_revision")
    if type(revision) is not int or revision < 1:
        raise RequestError(
            422, "invalid_request", "Provide a positive link revision.", "expected_revision",
        )
    link = await rename_link(db, link_id, code, revision)
    if link is None:
        return api_error(404, "link_not_found", "This link does not exist.")
    return json_response({"link": link})


API_ROUTES = {
    "/api/links/lookup": {"POST": lookup},
    "/api/codes/availability": {"GET": availability},
    "/api/links": {"GET": links, "POST": create},
}


async def dispatch_api(db, request, path):
    methods = API_ROUTES.get(path)
    args = ()
    if methods is None:
        match = LINK_PATH.fullmatch(path)
        if match is None:
            return api_error(404, "route_not_found", "This API route does not exist.")
        methods = {"PATCH": rename}
        args = (match[1],)

    handler = methods.get(request.method)
    if handler is None:
        return api_error(
            405, "method_not_allowed", "This method is not supported.",
            headers={"Allow": ", ".join(methods)},
        )
    try:
        return await handler(db, request, *args)
    except RequestError as error:
        return api_error(error.status, error.code, str(error), error.field)
    except CodeTaken:
        return api_error(409, "code_taken", "That name is already in use. Choose another.", "custom_code")
    except StaleRevision as error:
        return api_error(409, "stale_revision", "Review the current link before saving again.", link=error.link)
    except CodeGenerationUnavailable:
        return api_error(503, "code_generation_unavailable", "Could not generate a short link. Try again.")
    except Exception as error:
        print(f"{handler.__name__} failed ({type(error).__name__})")
        if known_storage_failure(error):
            return api_error(503, "storage_unavailable", "Could not reach the link store. Try again.")
        return api_error(500, "internal_error", "Could not complete the request. Try again.")


async def redirect(db, code):
    try:
        destination = await count_redirect(db, code)
        if destination is not None:
            return Response(None, status=302, headers={**NO_STORE, "Location": redirect_location(destination)})
    except Exception as error:
        print(f"redirect failed ({type(error).__name__})")
        if known_storage_failure(error):
            return public_error(503, "Links temporarily unavailable", "Please try again in a moment.")
        return public_error(500, "Could not open this link", "Please try again in a moment.")
    return public_error(404, "Short link not found", "Check the address and try again.")


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        path = urlsplit(request.url).path
        if path == "/api" or path.startswith("/api/"):
            return await dispatch_api(self.env.DB, request, path)
        if path == "/" or path.startswith("/assets/"):
            return await self.env.ASSETS.fetch(request.js_object)

        code = path.removeprefix("/")
        if code in RESERVED_CODES or not (GENERATED_CODE.fullmatch(code) or matches_custom_code(code)):
            return public_error(404, "Short link not found", "Check the address and try again.")
        if request.method != "GET":
            return public_error(
                405, "Method not allowed", "Open this short link in your browser.", {"Allow": "GET"},
            )
        return await redirect(self.env.DB, code)
