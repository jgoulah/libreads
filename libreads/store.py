"""SQLite persistence so the frontend can serve results without re-syncing."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .models import Availability, Book

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    goodreads_id   TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    author         TEXT NOT NULL DEFAULT '',
    isbn           TEXT NOT NULL DEFAULT '',
    cover_url      TEXT NOT NULL DEFAULT '',
    link           TEXT NOT NULL DEFAULT '',
    average_rating REAL,
    num_pages      INTEGER,
    year_published TEXT NOT NULL DEFAULT '',
    date_added     TEXT NOT NULL DEFAULT '',
    shelves        TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS availability (
    goodreads_id        TEXT NOT NULL,
    library_key         TEXT NOT NULL,
    library_name        TEXT NOT NULL DEFAULT '',
    media_type          TEXT NOT NULL,
    title_id            TEXT NOT NULL DEFAULT '',
    matched_title       TEXT NOT NULL DEFAULT '',
    matched_author      TEXT NOT NULL DEFAULT '',
    match_score         REAL NOT NULL DEFAULT 0,
    is_available        INTEGER NOT NULL DEFAULT 0,
    available_copies    INTEGER NOT NULL DEFAULT 0,
    owned_copies        INTEGER NOT NULL DEFAULT 0,
    holds_count         INTEGER NOT NULL DEFAULT 0,
    estimated_wait_days INTEGER,
    libby_url           TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (goodreads_id, library_key, media_type),
    FOREIGN KEY (goodreads_id) REFERENCES books(goodreads_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS availability_by_book ON availability(goodreads_id);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def replace_shelf(conn: sqlite3.Connection, books: list[Book]) -> None:
    """Make the books table exactly match the shelf, dropping removed entries.

    Details Goodreads no longer supplies are kept from earlier syncs, not blanked.
    """
    if not books:
        return
    with conn:
        conn.executemany(
            """
            INSERT INTO books (goodreads_id, title, author, isbn, cover_url, link,
                               average_rating, num_pages, year_published, date_added, shelves)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(goodreads_id) DO UPDATE SET
                title=excluded.title, link=excluded.link,
                author=COALESCE(NULLIF(excluded.author, ''), author),
                isbn=COALESCE(NULLIF(excluded.isbn, ''), isbn),
                cover_url=COALESCE(NULLIF(excluded.cover_url, ''), cover_url),
                average_rating=COALESCE(excluded.average_rating, average_rating),
                num_pages=COALESCE(excluded.num_pages, num_pages),
                year_published=COALESCE(NULLIF(excluded.year_published, ''), year_published),
                date_added=COALESCE(NULLIF(excluded.date_added, ''), date_added),
                shelves=excluded.shelves
            """,
            [
                (
                    b.goodreads_id, b.title, b.author, b.isbn, b.cover_url, b.link,
                    b.average_rating, b.num_pages, b.year_published, b.date_added, b.shelves,
                )
                for b in books
            ],
        )
        keep = [b.goodreads_id for b in books]
        placeholders = ",".join("?" * len(keep))
        conn.execute(f"DELETE FROM books WHERE goodreads_id NOT IN ({placeholders})", keep)


def save_availability(conn: sqlite3.Connection, rows: list[Availability]) -> None:
    with conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO availability (
                goodreads_id, library_key, library_name, media_type, title_id,
                matched_title, matched_author, match_score, is_available,
                available_copies, owned_copies, holds_count, estimated_wait_days, libby_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r.goodreads_id, r.library_key, r.library_name, r.media_type, r.title_id,
                    r.matched_title, r.matched_author, r.match_score, int(r.is_available),
                    r.available_copies, r.owned_copies, r.holds_count,
                    r.estimated_wait_days, r.libby_url,
                )
                for r in rows
            ],
        )


def clear_availability(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("DELETE FROM availability")


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    with conn:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def load_books(conn: sqlite3.Connection) -> list[dict]:
    """Every shelf book with its availability rows nested underneath."""
    books = {
        row["goodreads_id"]: {**dict(row), "copies": []}
        for row in conn.execute("SELECT * FROM books")
    }
    for row in conn.execute("SELECT * FROM availability ORDER BY available_copies DESC"):
        entry = books.get(row["goodreads_id"])
        if entry is None:
            continue
        item = dict(row)
        item["is_available"] = bool(item["is_available"])
        item["status"] = (
            "available" if item["available_copies"] > 0
            else "wait" if item["owned_copies"] > 0
            else "not_owned"
        )
        entry["copies"].append(item)

    result = []
    for entry in books.values():
        copies = entry["copies"]
        entry["best_status"] = (
            "available" if any(c["status"] == "available" for c in copies)
            else "wait" if any(c["status"] == "wait" for c in copies)
            else "not_found"
        )
        waits = [
            c["estimated_wait_days"]
            for c in copies
            if c["status"] == "wait" and c["estimated_wait_days"] is not None
        ]
        entry["min_wait_days"] = min(waits) if waits else None
        entry["media_types"] = sorted({c["media_type"] for c in copies})
        result.append(entry)
    return result
