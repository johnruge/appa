"""`python -m appa.web`: serve the API on WEB_HOST:WEB_PORT (default 127.0.0.1:8000)."""

from appa.env import load_dev
from appa.web import serve

if __name__ == "__main__":
    load_dev()
    serve()
