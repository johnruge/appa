"""Build the web app: FastAPI routes inside the Door, and serve() for `appa serve`."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException

from appa.search import BadQuery
from appa.store import db
from appa.web import matching, mcp, replies
from appa.web.api import add_routes
from appa.web.door import Door, trusted_from_env
from appa.web.metrics import Metrics

log = logging.getLogger("appa.web")


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """Keep the résumé-matching rows in memory while the server runs; close the database pool when it stops."""
    matching.keeper.start()
    yield
    matching.keeper.stop()
    db.close()


def _bad_query(_request, exc: BadQuery):
    """A 400 whose message (written to be safe to show) says what to fix."""
    return replies.error(400, "bad_request", str(exc))


def _http(_request, exc: HTTPException):
    """Framework errors (404, 405) in our error shape, without their own wording."""
    if exc.status_code == 405:
        return replies.error(405, "method_not_allowed", "That method isn't supported here.")
    if exc.status_code == 404:
        return replies.error(404, "not_found", "There is nothing here.")
    return replies.error(exc.status_code, "bad_request", "The request wasn't understood.")


def _failed(_request, exc: Exception):
    """Any other failure: a short sentence for the person; the Door logs the class and where."""
    if isinstance(exc, PoolTimeout):
        return replies.error(503, "busy", "The site is busy. Try again in a moment.", {"Retry-After": "5"})
    if isinstance(exc, psycopg.errors.QueryCanceled):
        return replies.error(503, "too_slow", "That search took too long. Try fewer words or filters.")
    if isinstance(exc, (psycopg.OperationalError, db.NoDatabase)):
        return replies.error(503, "unavailable", "The site can't reach its database right now.")
    return replies.error(500, "internal", "Something went wrong.")


def build_api(metrics: Metrics | None = None) -> FastAPI:
    """The FastAPI app with its routes and error handlers, not yet behind the Door."""
    api = FastAPI(
        title="appa job board",
        docs_url=None,  # no generated pages or schema yet: each would be one more unlisted route
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )
    api.router.redirect_slashes = False
    add_routes(api)
    api.add_api_route("/mcp", mcp.answer, methods=["POST"])
    api.add_exception_handler(BadQuery, _bad_query)
    api.add_exception_handler(HTTPException, _http)
    api.add_exception_handler(Exception, _failed)
    api.state.metrics = metrics or Metrics()
    return api


def create_app(trusted=None, metrics: Metrics | None = None) -> Door:
    """The ASGI app. trusted: proxy networks whose X-Forwarded-For counts (default: TRUSTED_PROXY).
    Refuses (RouteNotListed) if a route is on neither the public nor the protected list."""
    api = build_api(metrics)
    return Door(api, trusted=trusted_from_env() if trusted is None else trusted, metrics=api.state.metrics)


def serve(host: str | None = None, port: int | None = None) -> None:
    """Run the API with uvicorn: host/port, else WEB_HOST/WEB_PORT, else 127.0.0.1:8000."""
    import uvicorn

    host = host or os.environ.get("WEB_HOST", "").strip() or "127.0.0.1"
    port = port or int(os.environ.get("WEB_PORT", "").strip() or 8000)
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = create_app()
    log.info("serving the API on %s:%d", host, port)
    uvicorn.run(
        app,
        host=host,
        port=port,
        proxy_headers=False,  # the Door decides whose X-Forwarded-For to believe
        server_header=False,
        access_log=False,  # uvicorn's access log has addresses and query strings
        log_config=None,
        timeout_keep_alive=5,
        limit_concurrency=200,
    )
