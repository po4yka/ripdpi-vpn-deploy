"""HTTP transport that keeps authenticated requests on their admitted origin."""

from __future__ import annotations

import ipaddress
import re
from urllib import parse, request


class NoRedirect(request.HTTPRedirectHandler):
    """Refuse every redirect.

    Without an error class, urllib raises its HTTPError for the 3xx response.
    With one, the handler closes the response and raises error(message).
    """

    def __init__(self, error: type[Exception] | None = None, message: str = "redirect-refused"):
        super().__init__()
        self.error, self.message = error, message

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self.error is None:
            return None
        if fp is not None:
            fp.close()
        raise self.error(self.message)


def open_no_redirect(outbound, *, timeout, error: type[Exception] | None = None,
                     message: str = "redirect-refused"):
    return request.build_opener(NoRedirect(error, message)).open(outbound, timeout=timeout)


def https_origin(value: str) -> str:
    """Admit an HTTPS origin, without credentials, path or URL control fields."""
    if (any(ord(char) <= 32 or ord(char) == 127 for char in value)
            or any(char in value for char in "?#\\%")):
        raise ValueError("https-origin")
    origin = parse.urlsplit(value)
    host = origin.hostname
    if (
        origin.scheme != "https" or not host or origin.username is not None
        or origin.password is not None or origin.path not in {"", "/"}
        or origin.query or origin.fragment
        or (origin.port is not None and not 1 <= origin.port <= 65535)
    ):
        raise ValueError("https-origin")
    authority = f"[{host}]" if ":" in host else host
    if origin.port is not None:
        authority += f":{origin.port}"
    if origin.netloc.lower() != authority.lower():
        raise ValueError("https-origin")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host):
            raise ValueError("https-origin") from None
        if any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
               for label in host.split(".")):
            raise ValueError("https-origin")
    return value.rstrip("/")
