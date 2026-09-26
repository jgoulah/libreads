"""Client for OverDrive's "thunder" API -- the one libbyapp.com itself calls.

No key or login is needed for catalog search and availability counts; a library
card is only required to actually borrow. We use it read-only.
"""

from __future__ import annotations

import asyncio

import httpx

from . import matching
from .models import Availability, Book

THUNDER = "https://thunder.api.overdrive.com/v2"
CANDIDATES_PER_QUERY = 12


class OverDriveError(Exception):
    pass


async def library_info(client: httpx.AsyncClient, key: str) -> dict:
    """Look up a library by its libbyapp key. Raises if the key is wrong."""
    resp = await client.get(f"{THUNDER}/libraries/{key}")
    if resp.status_code == 404:
        raise OverDriveError(
            f"OverDrive doesn't know a library called '{key}'. "
            "Use the subdomain from your libbyapp.com URL."
        )
    resp.raise_for_status()
    return resp.json()


def title_url(library_key: str, title_id: str) -> str:
    return f"https://libbyapp.com/library/{library_key}/everything/page-1/{title_id}"


async def _search(client: httpx.AsyncClient, library_key: str, query: str) -> list[dict]:
    # Thunder ignores a `mediaType` parameter here, so we ask once and bucket the
    # results by type ourselves -- which also halves the number of requests.
    resp = await client.get(
        f"{THUNDER}/libraries/{library_key}/media",
        params={"query": query, "perPage": CANDIDATES_PER_QUERY, "page": 1},
    )
    if resp.status_code == 404:
        return []
    resp.raise_for_status()
    payload = resp.json()
    return payload.get("items") or []


def _creator_name(item: dict) -> str:
    name = item.get("firstCreatorName") or ""
    if name:
        return name
    for creator in item.get("creators") or []:
        if creator.get("role") == "Author":
            return creator.get("name") or ""
    return ""


def _in_language(item: dict, language: str) -> bool:
    langs = [l.get("id") for l in item.get("languages") or []]
    # No language metadata at all: don't drop it on that basis.
    return not langs or language in langs


def _best_match(book: Book, items: list[dict], threshold: float) -> tuple[dict, float] | None:
    best: tuple[dict, float] | None = None
    for item in items:
        full_title = item.get("title") or ""
        if item.get("subtitle"):
            full_title = f"{full_title}: {item['subtitle']}"
        candidate = matching.score(
            book.title, book.author, full_title, _creator_name(item)
        )
        if best is None or candidate > best[1]:
            best = (item, candidate)
    if best is None or best[1] < threshold:
        return None
    return best


async def find_availability(
    client: httpx.AsyncClient,
    book: Book,
    library_key: str,
    library_name: str,
    media_types: tuple[str, ...],
    threshold: float,
    language: str = "en",
) -> list[Availability]:
    """Search one library for one book and report the best hit per media type."""
    # Title plus author narrows the result set enough that the top page almost
    # always contains the right edition.
    query = f"{book.title} {book.author}".strip()
    items = await _search(client, library_key, query)
    if not items and book.title:
        items = await _search(client, library_key, book.title)

    items = [i for i in items if _in_language(i, language)]

    results: list[Availability] = []
    for media_type in media_types:
        of_type = [i for i in items if (i.get("type") or {}).get("id") == media_type]
        match = _best_match(book, of_type, threshold)
        if match is None:
            continue
        item, confidence = match

        title_id = str(item.get("id") or "")
        results.append(
            Availability(
                goodreads_id=book.goodreads_id,
                library_key=library_key,
                library_name=library_name,
                media_type=media_type,
                title_id=title_id,
                matched_title=item.get("title") or "",
                matched_author=_creator_name(item),
                match_score=confidence,
                is_available=bool(item.get("isAvailable")),
                available_copies=int(item.get("availableCopies") or 0),
                owned_copies=int(item.get("ownedCopies") or 0),
                holds_count=int(item.get("holdsCount") or 0),
                estimated_wait_days=item.get("estimatedWaitDays"),
                libby_url=title_url(library_key, title_id),
            )
        )

    return results


class Throttle:
    """Bound concurrent OverDrive calls so we stay a polite client."""

    def __init__(self, limit: int) -> None:
        self._sem = asyncio.Semaphore(limit)

    async def __aenter__(self) -> None:
        await self._sem.acquire()

    async def __aexit__(self, *exc_info: object) -> None:
        self._sem.release()
