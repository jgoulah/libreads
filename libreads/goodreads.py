"""Read a Goodreads shelf through its public RSS feed.

The Goodreads API was retired in 2020 and no new keys are issued, but the
per-shelf RSS feed is still served for public profiles. It is paginated at a
max of 100 items per page.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from .models import Book

RSS_URL = "https://www.goodreads.com/review/list_rss/{user_id}"
PER_PAGE = 100
MAX_PAGES = 100  # 10k books; a safety stop, not an expected limit.


class GoodreadsError(Exception):
    pass


def _text(item: ET.Element, tag: str) -> str:
    node = item.find(tag)
    if node is None or node.text is None:
        return ""
    return node.text.strip()


def _float(item: ET.Element, tag: str) -> float | None:
    raw = _text(item, tag)
    try:
        return float(raw)
    except ValueError:
        return None


def _int(item: ET.Element, tag: str) -> int | None:
    raw = _text(item, tag)
    try:
        return int(raw)
    except ValueError:
        return None


def _parse_page(xml: str) -> list[Book]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:  # pragma: no cover - defensive
        raise GoodreadsError(f"Goodreads returned unparseable XML: {exc}") from exc

    books: list[Book] = []
    for item in root.iter("item"):
        book_id = _text(item, "book_id")
        title = _text(item, "title")
        if not book_id or not title:
            continue
        # Goodreads doubles up spaces in author names fairly often.
        author = " ".join(_text(item, "author_name").split())
        books.append(
            Book(
                goodreads_id=book_id,
                title=title,
                author=author,
                isbn=_text(item, "isbn"),
                cover_url=_text(item, "book_large_image_url")
                or _text(item, "book_medium_image_url")
                or _text(item, "book_image_url"),
                link=f"https://www.goodreads.com/book/show/{book_id}",
                average_rating=_float(item, "average_rating"),
                num_pages=_int(item, "num_pages"),
                year_published=_text(item, "book_published"),
                date_added=_text(item, "user_date_added"),
                shelves=_text(item, "user_shelves"),
            )
        )
    return books


async def fetch_shelf(
    client: httpx.AsyncClient, user_id: str, shelf: str = "to-read"
) -> list[Book]:
    """Fetch every book on `shelf`, following pagination until a page is short."""
    books: list[Book] = []
    seen: set[str] = set()

    for page in range(1, MAX_PAGES + 1):
        resp = await client.get(
            RSS_URL.format(user_id=user_id),
            params={"shelf": shelf, "per_page": PER_PAGE, "page": page},
        )
        if resp.status_code == 404:
            raise GoodreadsError(
                f"Goodreads user {user_id} not found, or the profile is private."
            )
        resp.raise_for_status()

        page_books = _parse_page(resp.text)
        if not page_books:
            break

        new = [b for b in page_books if b.goodreads_id not in seen]
        if not new:
            # Goodreads serves the last page again past the end; stop on a repeat.
            break
        seen.update(b.goodreads_id for b in new)
        books.extend(new)

        if len(page_books) < PER_PAGE:
            break

    if not books:
        raise GoodreadsError(
            f"Shelf '{shelf}' for user {user_id} came back empty. "
            "Check the user id and that the profile is public."
        )
    return books
