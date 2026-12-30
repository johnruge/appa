"""The `appa` command.

appa migrate     build or update the tables (as appa_owner)
appa seed        add boards and lists to read (see appa/poller/cli.py)
appa poll        read every source on its own clock (--once for one pass)
appa serve       run the public API (default 127.0.0.1:8000)
appa model       fetch the small language model that matches résumés (23 MB, into data/model)
appa reset-jobs  delete every job and start the board afresh, keeping the sources (as appa_owner)
"""

from __future__ import annotations

import argparse
import logging
import sys

from appa.env import load_dev


def main(argv: list[str] | None = None) -> int:
    """Run one command; returns the exit code."""
    parser = argparse.ArgumentParser(prog="appa")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="build or update the tables")
    sub.add_parser("model", help="fetch the small language model that matches résumés (23 MB, into data/model)")
    rj = sub.add_parser("reset-jobs", help="delete every job and start the board afresh, keeping the sources")
    rj.add_argument("--yes", action="store_true", help="really delete them (stop the poller first)")
    srv = sub.add_parser("serve", help="run the public API (default 127.0.0.1:8000)")
    srv.add_argument("--host")
    srv.add_argument("--port", type=int)
    from appa.poller import cli as poller_cli

    poller_cli.register(sub)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    load_dev()
    if hasattr(args, "func"):
        return args.func(args) or 0
    if args.command == "serve":
        from appa.web import serve

        serve(args.host, args.port)
    elif args.command == "migrate":
        from appa.store import migrate

        done = migrate.run()
        print("up to date" if not done else "applied " + ", ".join(done))
    elif args.command == "model":
        from appa.match import model

        print(f"the model is in {model.fetch()}")
    elif args.command == "reset-jobs":
        if not args.yes:
            print("This deletes every job (sources are kept). Stop the poller, then run: appa reset-jobs --yes")
            return 2
        from appa.store import reset

        jobs, kept = reset.run()
        print(f"deleted {jobs} jobs; {kept} sources kept, each read afresh on the next poll")
    return 0


if __name__ == "__main__":
    sys.exit(main())
