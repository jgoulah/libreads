"""Shared data types."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Book:
    """One entry from a Goodreads shelf."""

    goodreads_id: str
    title: str
    author: str
    isbn: str = ""
    cover_url: str = ""
    link: str = ""
    average_rating: float | None = None
    num_pages: int | None = None
    year_published: str = ""
    date_added: str = ""
    shelves: str = ""


@dataclass
class Availability:
    """What one library holds for one book, in one media type."""

    goodreads_id: str
    library_key: str
    library_name: str
    media_type: str  # "ebook" | "audiobook"
    title_id: str
    matched_title: str
    matched_author: str
    match_score: float
    is_available: bool
    available_copies: int
    owned_copies: int
    holds_count: int
    estimated_wait_days: int | None
    libby_url: str

    @property
    def status(self) -> str:
        if self.available_copies > 0:
            return "available"
        if self.owned_copies > 0:
            return "wait"
        return "not_owned"


@dataclass
class SyncReport:
    shelf_size: int = 0
    matched: int = 0
    available_now: int = 0
    errors: list[str] = field(default_factory=list)
