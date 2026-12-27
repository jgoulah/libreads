"""Parsing and assembly of the Goodreads shelf widgets, without the network."""

import asyncio

import httpx
import pytest

from libreads import store
from libreads.goodreads import GoodreadsError, fetch_shelf
from libreads.models import Book


def _script(markup):
    escaped = markup.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"')
    escaped = escaped.replace("</", "<\\/").replace("\n", "\\n")
    return f"  var widget_code = '{escaped}'\n  var widget_div = null\n"


def _entry(n, author=False):
    cover = f"https://i.gr-assets.com/books/144{n}l/{n}._SX98_.jpg"
    if n == 2:
        cover = "https://s.gr-assets.com/assets/nophoto/book/111x148.png"
    out = (
        f'<div><a title="It&#39;s Book {n} (Series, #1)" rel="nofollow" '
        f'href="https://www.goodreads.com/review/show/9{n}?a=b">'
        f'<img alt="x" border="0" src="{cover}" /></a></div>\n'
    )
    if author:
        out += f'<div class="gr_custom_author_7">\n by <a href="#">Ann  O\'Author {n}</a></div>'
    return out


def _fetch(total, warnings=None, body=None):
    seen_ids = []

    def handler(request):
        p = request.url.params
        seen_ids.append(p["widget_id"])
        if body is not None:
            return httpx.Response(200, text=_script(body))
        ns = sorted(range(1, total + 1), reverse=p["order"] == "d")[: int(p["num_books"])]
        custom = "custom_widget" in request.url.path
        return httpx.Response(200, text=_script("".join(_entry(n, custom) for n in ns)))

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_shelf(client, "1", "to-read", warnings)

    books = asyncio.run(go())
    assert len(set(seen_ids)) == len(seen_ids), "widget ids must never be reused"
    return books


def test_fields():
    books = {b.goodreads_id: b for b in _fetch(3)}
    assert books["1"].title == "It's Book 1 (Series, #1)"
    assert books["1"].author == "Ann O'Author 1"
    assert books["1"].link == "https://www.goodreads.com/book/show/1"
    assert books["review-92"].cover_url == ""


def test_shelf_larger_than_one_custom_widget():
    warnings = []
    books = _fetch(150, warnings)
    assert len(books) == 150 and all(b.author for b in books)
    assert not warnings


def test_possible_truncation_warns():
    warnings = []
    _fetch(500, warnings)
    assert len(warnings) == 2


def test_empty_and_bad_user():
    with pytest.raises(GoodreadsError, match="empty"):
        _fetch(0)
    with pytest.raises(GoodreadsError, match="not found"):
        _fetch(0, body="This goodreads\n  widget is not correct. Get the corrected code")


def test_resync_keeps_details_the_widget_lacks():
    conn = store.connect(":memory:")
    old = Book("1", "T", "A", isbn="123", average_rating=4.1, date_added="Mon, 14 Sep 2026")
    store.replace_shelf(conn, [old, Book("2", "Gone", "B")])
    store.replace_shelf(conn, [Book("1", "New T", "A")])
    rows = conn.execute("SELECT * FROM books").fetchall()
    assert len(rows) == 1
    assert (rows[0]["title"], rows[0]["isbn"]) == ("New T", "123")
    assert (rows[0]["average_rating"], rows[0]["date_added"]) == (4.1, "Mon, 14 Sep 2026")
