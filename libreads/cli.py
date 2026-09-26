"""Command line entry point: `libreads sync` and `libreads serve`."""

from __future__ import annotations

import argparse
import asyncio
import sys

from .config import ConfigError, load_config
from .sync import run_sync


def _progress(stage: str, done: int, total: int) -> None:
    if stage == "shelf":
        print("Fetching Goodreads shelf...", file=sys.stderr)
        return
    if total:
        end = "\n" if done == total else "\r"
        print(f"Checking libraries: {done}/{total}", end=end, file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="libreads")
    parser.add_argument("-c", "--config", default="config.toml")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("sync", help="Refresh the shelf and availability data")

    serve = sub.add_parser("serve", help="Run the web UI")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument(
        "--sync", action="store_true", help="Run a sync before starting the server"
    )

    args = parser.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "sync":
        return _run_sync(cfg)

    if args.sync and _run_sync(cfg) != 0:
        return 1

    import uvicorn

    from .api import create_app

    print(f"libreads on http://{args.host}:{args.port}", file=sys.stderr)
    uvicorn.run(create_app(cfg), host=args.host, port=args.port, log_level="warning")
    return 0


def _run_sync(cfg) -> int:
    try:
        report = asyncio.run(run_sync(cfg, _progress))
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(
        f"{report.shelf_size} books on shelf | {report.matched} found at your "
        f"libraries | {report.available_now} available right now"
    )
    for err in report.errors[:10]:
        print(f"  warn: {err}", file=sys.stderr)
    if len(report.errors) > 10:
        print(f"  ...and {len(report.errors) - 10} more warnings", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
