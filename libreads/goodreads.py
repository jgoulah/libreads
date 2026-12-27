"""Read a Goodreads shelf through its public embeddable widgets.

Goodreads retired its API in 2020 and its shelf RSS feeds in October 2026, and
shelf pages now need a login. The "add my shelf to your blog" widgets are still
served publicly, as JavaScript wrapping an HTML string. Two are combined here:

- grid_widget: up to 200 books, with full titles (series included), no authors.
- custom_widget: up to 100 books, with authors.

Neither paginates, so bigger shelves are covered by asking for several sort
orders. Neither carries ISBN, average rating, page count or date added.
"""

from __future__ import annotations

import html
import re
import time

import httpx

from .models import Book

WIDGET_URL = "https://www.goodreads.com/review/{kind}/{user_id}.libreads"
GRID_MAX = 200
CUSTOM_MAX = 100
SORTS = (("date_added", "d"), ("date_added", "a"), ("title", "a"), ("title", "d"))

_WIDGET_CODE = re.compile(r"var widget_code = '((?:[^'\\]|\\.)*)'", re.S)
_COVER = re.compile(
    r'<a title="(?P<title>[^"]*)"[^>]*href="[^"]*/review/show/(?P<review_id>\d+)[^"]*"[^>]*>'
    r'\s*<img[^>]*?src="(?P<cover>[^"]*)"'
)
_AUTHOR = re.compile(r'class="gr_custom_author_[^"]*">\s*by\s*<a[^>]*>(.*?)</a>', re.S)
# Cover files are named after the book: .../books/1440816389l/214091._SX98_.jpg
_COVER_BOOK_ID = re.compile(r"/books/[^/]+/(\d+)\.")
_COVER_SIZE = re.compile(r"\._S[XY]\d+_")


class GoodreadsError(Exception):
    pass


def _unwrap(script: str) -> str:
    """Pull the HTML out of the widget's JavaScript string literal."""
    match = _WIDGET_CODE.search(script)
    if not match:
        raise GoodreadsError("Goodreads returned an unrecognized widget response.")
    return re.sub(
        r"\\(.)", lambda m: "\n" if m[1] == "n" else m[1], match[1], flags=re.S
    )


def _parse_books(markup: str, shelf: str) -> dict[str, Book]:
    """Parse either widget's markup into books keyed by Goodreads review id."""
    books: dict[str, Book] = {}
    covers = list(_COVER.finditer(markup))
    for i, match in enumerate(covers):
        end = covers[i + 1].start() if i + 1 < len(covers) else len(markup)
        author = _AUTHOR.search(markup, match.end(), end)
        review_id = match["review_id"]
        cover = html.unescape(match["cover"])
        book_id = _COVER_BOOK_ID.search(cover)
        books[review_id] = Book(
            # Books without a cover only expose the id of the shelf entry.
            goodreads_id=book_id[1] if book_id else f"review-{review_id}",
            title=html.unescape(match["title"]).strip(),
            # Goodreads doubles up spaces in author names fairly often.
            author=" ".join(html.unescape(author[1]).split()) if author else "",
            cover_url=_COVER_SIZE.sub("._SY475_", cover) if book_id else "",
            link=f"https://www.goodreads.com/book/show/{book_id[1]}"
            if book_id
            else f"https://www.goodreads.com/review/show/{review_id}",
            shelves=shelf,
        )
    return books


async def _fetch_widget(
    client: httpx.AsyncClient,
    kind: str,
    user_id: str,
    shelf: str,
    limit: int,
    sort: str,
    order: str,
) -> dict[str, Book]:
    resp = await client.get(
        WIDGET_URL.format(kind=kind, user_id=user_id),
        params={
            "shelf": shelf,
            "num_books": limit,
            "sort": sort,
            "order": order,
            "cover_size": "medium",
            "show_author": 1,
            "show_cover": 1,
            "show_title": 1,
            # Goodreads caches by widget id and ignores every other parameter on
            # a hit, so a reused (or missing) id returns some older response.
            "widget_id": time.time_ns() // 1000,
        },
    )
    resp.raise_for_status()
    markup = _unwrap(resp.text)
    if "widget is not correct" in markup:
        raise GoodreadsError(
            f"Goodreads user {user_id} not found, or the profile is private."
        )
    return _parse_books(markup, shelf)


async def fetch_shelf(
    client: httpx.AsyncClient,
    user_id: str,
    shelf: str = "to-read",
    warnings: list[str] | None = None,
) -> list[Book]:
    """Fetch every book on `shelf`, noting anything incomplete in `warnings`."""
    warnings = warnings if warnings is not None else []

    books: dict[str, Book] = {}
    for sort, order in SORTS:
        page = await _fetch_widget(
            client, "grid_widget", user_id, shelf, GRID_MAX, sort, order
        )
        books = {**page, **books}
        if len(page) < GRID_MAX:
            break
    else:
        warnings.append(
            f"Goodreads only lists {GRID_MAX} books at a time; "
            f"found {len(books)}, but the shelf may hold more."
        )

    if not books:
        raise GoodreadsError(
            f"Shelf '{shelf}' for user {user_id} came back empty. "
            "Check the shelf name and that the profile is public."
        )

    for sort, order in SORTS:
        page = await _fetch_widget(
            client, "custom_widget", user_id, shelf, CUSTOM_MAX, sort, order
        )
        for review_id, detail in page.items():
            if review_id in books:
                books[review_id].author = detail.author
        if len(page) < CUSTOM_MAX or all(b.author for b in books.values()):
            break

    missing = sum(not b.author for b in books.values())
    if missing:
        warnings.append(f"No author found for {missing} books; matches may be weaker.")
    return list(books.values())
