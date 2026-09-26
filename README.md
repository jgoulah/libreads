# libreads

Cross-references your Goodreads **want-to-read** shelf against your library's
Libby/OverDrive catalog, so you can see which of the books you already want are
borrowable right now — and which have a 1,000-day holds queue.

It pulls your shelf from Goodreads' public RSS feed, checks each book against
every library you have a card for, and reconciles the two with a fuzzy
title/author matcher (the hard part — see [Matching](#how-it-works)). Results
are cached in SQLite and served through a filterable web UI, with a CLI for
syncing and serving. Nothing needs your library card or Goodreads password.

## Setup

```sh
cd ~/dev/libreads
python3 -m venv .venv
.venv/bin/pip install -e .
cp config.example.toml config.toml
$EDITOR config.toml
```

You need two things in `config.toml`:

**Your Goodreads user id** — the number in your profile URL
(`goodreads.com/user/show/`**`12345678`**`-name`). The shelf is read through
Goodreads' public RSS feed, so **your profile has to be public**
(Settings → Privacy). No API key exists anymore; Goodreads retired the API in
2020 and issues no new keys.

**Your library key(s)** — the subdomain in your Libby URL. If you use
`libbyapp.com/library/livebrary`, the key is `livebrary`. List as many as you
have cards for; each book is checked against all of them.

## Use

```sh
.venv/bin/libreads sync            # pull the shelf + check availability
.venv/bin/libreads serve           # web UI on http://127.0.0.1:8000
.venv/bin/libreads serve --sync    # sync first, then serve
```

The web UI filters by **Available now / Waitlist / Not carried**, by format
(eBook vs audiobook), and by library, with a text search and sortable columns
for wait time, rating, and date added. Every result links straight to the title
in Libby, and to the book on Goodreads.

A sync of an 860-book shelf against two library systems takes roughly five
minutes. Results are cached in `libreads.db`, so `serve` starts instantly and
you only re-sync when you want fresh numbers.

## How it works

- **Goodreads**: the per-shelf RSS feed at `/review/list_rss/<id>?shelf=to-read`,
  paginated 100 at a time. It carries title, author, ISBN, cover, average
  rating, page count and date added.
- **OverDrive**: the undocumented `thunder.api.overdrive.com` endpoint that
  libbyapp.com itself calls. Catalog search and availability counts need no key
  or login — a card is only required to actually borrow — so this is read-only
  and unauthenticated. It returns copies owned, copies available, holds, and
  OverDrive's own estimated wait in days.
- **Matching** (`libreads/matching.py`) is the tricky part, since the two
  services disagree constantly about titles. Titles are normalized (series
  suffixes, subtitles, "A Novel", leading articles) and scored against author
  similarity, with three guardrails learned from real misses:
  a **author veto** (same title, different author — two different books called
  *Circe*), a **companion-volume filter** (*"A Summary of Margin of Safety"* is
  not *Margin of Safety*), and a **language filter** so *Proyecto Hail Mary*
  doesn't shadow the English edition. Author comparison handles `Last, First`
  sort names, credentials (`, PhD`), initials, and Eastern/Western name order.

  On a real 860-book shelf, 1760 of 1798 matched rows score a perfect 1.00.
  Anything below 0.85 is marked with a `≈` in the UI; hover it to see what it
  matched against. Raise `match_threshold` in config if you still see junk.

## Tests

```sh
.venv/bin/python tests/test_matching.py     # or: .venv/bin/python -m pytest
```

The matcher has regression cases for each failure class above, including ones
found by auditing live sync output.

## Notes

- Nothing here needs your library card or Goodreads password.
- Be reasonable with `concurrency`; the default of 4 is deliberately modest
  since thunder is an undocumented endpoint being used as a good citizen.
- Shelf is configurable — point `shelf` at `currently-reading` or any custom
  shelf name, not just `to-read`.
