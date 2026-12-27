"""Orchestrate: pull the shelf, then fan out availability lookups per library."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Callable

import httpx

from . import goodreads, overdrive, store
from .config import Config
from .models import Availability, Book, SyncReport

USER_AGENT = "libreads/0.1 (personal library availability checker)"
ProgressFn = Callable[[str, int, int], None]


def _noop(_stage: str, _done: int, _total: int) -> None:
    pass


async def _lookup_book(
    client: httpx.AsyncClient,
    throttle: overdrive.Throttle,
    book: Book,
    cfg: Config,
    report: SyncReport,
) -> list[Availability]:
    rows: list[Availability] = []
    for library in cfg.libraries:
        async with throttle:
            try:
                rows.extend(
                    await overdrive.find_availability(
                        client,
                        book,
                        library.key,
                        library.name,
                        cfg.media_types,
                        cfg.match_threshold,
                        cfg.language,
                    )
                )
            except (httpx.HTTPError, ValueError) as exc:
                report.errors.append(f"{library.key}: {book.title}: {exc}")
    return rows


async def run_sync(cfg: Config, progress: ProgressFn = _noop) -> SyncReport:
    report = SyncReport()
    conn = store.connect(cfg.db_path)

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ) as client:
            progress("shelf", 0, 0)
            books = await goodreads.fetch_shelf(
                client, cfg.goodreads_user_id, cfg.shelf, report.errors
            )
            report.shelf_size = len(books)
            store.replace_shelf(conn, books)

            # Fail fast and clearly on a bad library key rather than letting every
            # per-book lookup 404 in turn.
            for library in cfg.libraries:
                await overdrive.library_info(client, library.key)

            throttle = overdrive.Throttle(cfg.concurrency)
            done = 0
            progress("availability", done, len(books))

            all_rows: list[Availability] = []
            tasks = [
                asyncio.create_task(_lookup_book(client, throttle, b, cfg, report))
                for b in books
            ]
            for coro in asyncio.as_completed(tasks):
                all_rows.extend(await coro)
                done += 1
                progress("availability", done, len(books))

        store.clear_availability(conn)
        store.save_availability(conn, all_rows)

        report.matched = len({r.goodreads_id for r in all_rows})
        report.available_now = len(
            {r.goodreads_id for r in all_rows if r.available_copies > 0}
        )
        store.set_meta(conn, "last_sync", datetime.now(timezone.utc).isoformat())
        store.set_meta(conn, "shelf_size", str(report.shelf_size))
        return report
    finally:
        conn.close()
