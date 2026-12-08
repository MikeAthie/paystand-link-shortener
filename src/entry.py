import re
from json import JSONDecodeError
from urllib.parse import urlsplit

from pyodide.ffi import JsException
from workers import Response, WorkerEntrypoint

from destinations import redirect_location, validate_destination
from storage import CodeGenerationUnavailable, count_redirect, create_link, find_destination, list_links


PUBLIC_CODE = re.compile(r"/(?:[A-Za-z0-9_-]{8}|[a-z0-9]+(?:-[a-z0-9]+)*)")
API_METHODS = {"/api/links": "GET, POST", "/api/links/lookup": "POST"}
NO_STORE = {"Cache-Control": "no-store"}


def json_response(body, status=200, headers=None):
    return Response.json(body, status=status, headers={**NO_STORE, **(headers or {})})


def api_error(status, code, message, field=None, headers=None):
    error = {"code": code, "message": message}
    if field is not None:
        error["field"] = field
    return json_response({"error": error}, status, headers)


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
    detail = str(error).lower()
    return any(term in detail for term in ("sqlite_busy", "overloaded", "timed out", "disconnected"))


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        path = urlsplit(request.url).path
        if path == "/" or path.startswith("/assets/"):
            return await self.env.ASSETS.fetch(request.js_object)
        if path == "/api" or path.startswith("/api/"):
            try:
                return await self.handle_api(request, path)
            except CodeGenerationUnavailable:
                return api_error(503, "code_generation_unavailable", "Could not generate a short link. Try again.")
            except JsException as error:
                if known_storage_failure(error):
                    return api_error(503, "storage_unavailable", "Could not reach the link store. Try again.")
                print(f"Link API failed ({type(error).__name__})")
                return api_error(500, "internal_error", "Could not complete the request. Try again.")

        if not 4 <= len(path) <= 33 or not PUBLIC_CODE.fullmatch(path) or path == "/assets":
            return public_error(404, "Short link not found", "Check the address and try again.")
        if request.method != "GET":
            return public_error(405, "Method not allowed", "Open this short link in your browser.", {"Allow": "GET"})

        try:
            destination = await count_redirect(self.env.DB, path[1:])
            if destination is not None:
                return Response(
                    None, status=302, headers={**NO_STORE, "Location": redirect_location(destination)}
                )
        except JsException as error:
            if known_storage_failure(error):
                return public_error(503, "Links temporarily unavailable", "Please try again in a moment.")
            print(f"Redirect failed ({type(error).__name__})")
            return public_error(500, "Could not open this link", "Please try again in a moment.")
        return public_error(404, "Short link not found", "Check the address and try again.")

    async def handle_api(self, request, path):
        methods = API_METHODS.get(path)
        if methods is None:
            return api_error(404, "route_not_found", "This API route does not exist.")
        if request.method not in methods.split(", "):
            return api_error(405, "method_not_allowed", "This method is not supported.", headers={"Allow": methods})

        db = self.env.DB
        if request.method == "GET":
            return json_response({"links": await list_links(db)})

        content_type = (request.headers.get("Content-Type") or "").partition(";")[0].strip().lower()
        if content_type != "application/json":
            return api_error(415, "unsupported_media_type", "Send the request as JSON.")
        try:
            payload = await request.json()
        except (JSONDecodeError, JsException, UnicodeDecodeError):
            return api_error(400, "invalid_json", "Send a valid JSON object.")
        if not isinstance(payload, dict):
            return api_error(422, "invalid_request", "Provide the destination in a JSON object.")
        accepted_fields = {"destination_url", "custom_code"} if path == "/api/links" else {"destination_url"}
        if payload.keys() - accepted_fields:
            return api_error(422, "invalid_request", "Remove unrecognized fields and try again.")
        if payload.get("custom_code", "") != "":
            return api_error(422, "invalid_code", "Leave the custom name blank to generate a short link.", "custom_code")
        try:
            destination, key = validate_destination(payload.get("destination_url"))
        except ValueError as error:
            return api_error(422, "invalid_destination", str(error), "destination_url")

        if path == "/api/links/lookup":
            return json_response({"link": await find_destination(db, key)})
        link, created = await create_link(db, destination, key)
        return json_response({"link": link, "created": created}, 201 if created else 200)
