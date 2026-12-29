"""The public API (FastAPI) behind Caddy: create_app() for tests, serve(host, port) for `appa serve`."""

from appa.web.app import create_app, serve

__all__ = ["create_app", "serve"]
