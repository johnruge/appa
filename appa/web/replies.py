"""JSON replies: errors as {"error": {"code", "message"}}, and cacheable answers with an ETag.

Error messages are sentences written for the person using the site. They never carry internal details:
no exception text, no SQL, no stack traces.
"""

from __future__ import annotations

import hashlib
import json

from starlette.requests import Request
from starlette.responses import Response

JSON = "application/json"
NO_STORE = "no-store"

# Caddy's encode step may add the encoding to an ETag it compresses ("abc-gzip").
_ENCODINGS = ("-zstd", "-gzip", "-br")


def body(payload) -> bytes:
    """The payload as compact JSON bytes (keys in a fixed order, so the ETag is stable)."""
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False, sort_keys=True).encode()


def error(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> Response:
    """An error reply that is never cached."""
    h = {"Cache-Control": NO_STORE, **(headers or {})}
    return Response(body({"error": {"code": code, "message": message}}), status, headers=h, media_type=JSON)


def _tags(header: str) -> set[str]:
    """The entity tags in an If-None-Match header, compared weakly (W/ and encoding suffixes dropped)."""
    out = set()
    for raw in header.split(",")[:32]:
        tag = raw.strip().removeprefix("W/").strip('"')
        for enc in _ENCODINGS:
            tag = tag.removesuffix(enc)
        if tag:
            out.add(tag)
    return out


def cached(request: Request, payload, max_age: int) -> Response:
    """A 200 with Cache-Control and a weak ETag, or a bodyless 304 when the browser already has it."""
    data = body(payload)
    tag = hashlib.sha256(data).hexdigest()[:32]
    headers = {
        "ETag": f'W/"{tag}"',
        "Cache-Control": f"public, max-age={max_age}, stale-while-revalidate={max_age * 10}",
    }
    sent = request.headers.get("if-none-match", "")
    if sent and (sent.strip() == "*" or tag in _tags(sent)):
        return Response(status_code=304, headers=headers)
    return Response(data, 200, headers=headers, media_type=JSON)


def plain(payload, status: int = 200) -> Response:
    """A JSON reply that is never cached."""
    return Response(body(payload), status, headers={"Cache-Control": NO_STORE}, media_type=JSON)
