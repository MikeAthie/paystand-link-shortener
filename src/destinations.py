import re
from urllib.parse import urlsplit

from js import URL
from pyodide.ffi import JsException


HTTP_PREFIX = re.compile(r"https?://", re.IGNORECASE)
FORBIDDEN = re.compile(r"[\s\x00-\x1f\x7f-\x9f\\]")
DEFAULT_PORTS = {"http": 80, "https": 443}


def redirect_location(url):
    """Serialize the validated destination as a browser-safe Location value."""
    return URL.new(url).href


def validate_destination(value):
    if not isinstance(value, str):
        raise ValueError("Enter a destination URL starting with http:// or https://.")

    url = value.strip()
    if not HTTP_PREFIX.match(url) or FORBIDDEN.search(url):
        raise ValueError("Enter a full URL starting with http:// or https://, without spaces or backslashes.")

    try:
        url.encode("utf-8")
        parts = urlsplit(url)
        hostname = parts.hostname
        port = parts.port
        if not hostname or "@" in parts.netloc or parts.netloc.endswith(":"):
            raise ValueError
        serialized = URL.new(url)
        if not serialized.hostname or not serialized.href.isascii():
            raise ValueError
    except (JsException, ValueError) as error:
        raise ValueError("Enter a valid host and port without a username or password.") from error

    authority = serialized.hostname
    if port is not None and port != DEFAULT_PORTS[parts.scheme]:
        authority += ":" + parts.netloc.rsplit(":", 1)[1]

    key = f"{parts.scheme}://{authority}{parts.path or '/'}"
    before_fragment, has_fragment, fragment = url.partition("#")
    if "?" in before_fragment:
        key += "?" + parts.query
    if has_fragment:
        key += "#" + fragment
    return url, key
