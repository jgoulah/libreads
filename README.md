# libreads

Cross-references your Goodreads **want-to-read** shelf against your library's
Libby/OverDrive catalog, so you can see which of the books you already want are
borrowable right now — and which have a 1,000-day holds queue.

It pulls your shelf from Goodreads' public shelf widgets, checks each book against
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
Goodreads' public shelf widgets, so **your profile has to be public**
(Settings → Privacy). No API key exists anymore; Goodreads retired the API in
2020 and issues no new keys.

**Your library key(s)** — the subdomain in your Libby URL. If you use
`libbyapp.com/library/livebrary`, the key is `livebrary`. List as many as you
have cards for; each book is checked against all of them.

## Running it

**1. Unit tests** — instant, no network. Good first check that the install works:

```sh
.venv/bin/python tests/test_matching.py
```

Expect `all 17 match cases + normalizers pass`.

**2. Sync** — pulls your shelf and checks every book against every library:

```sh
.venv/bin/libreads sync
```

It prints `Checking libraries: N/M` as it goes and ends with a summary line.
Budget a few minutes: an 860-book shelf against two library systems takes
roughly five.

**3. Serve** — the web UI on <http://127.0.0.1:8000>:

```sh
.venv/bin/libreads serve
.venv/bin/libreads serve --sync    # sync first, then serve
.venv/bin/libreads serve --port 9000 --host 0.0.0.0
```

Results are cached in `libreads.db`, so `serve` starts instantly and you
re-sync only when you want fresh numbers. You can also re-sync from the UI with
the **Sync** button, which streams progress in place.

Point `-c` at an alternate config to run more than one shelf or profile:

```sh
.venv/bin/libreads -c other.toml sync
```

## Using the web UI

**Available now** is the filter that matters — the books you already want that
you can borrow this minute. Stack it with the format dropdown (eBook vs
audiobook) and the library dropdown to narrow further, and use the search box
to filter by title or author.

Click any column header to sort. **Wait** sorted ascending is the useful one for
finding books about to come free. Every library name in the *Where* column links
straight into Libby; titles link back to Goodreads.

## Checking the matches

The matcher is heuristic, so spot-check a few books you know your library
carries against Libby itself the first time you run it.

Watch for the **`≈`** marker next to a library name — that flags a match scoring
below 0.85, where confidence is lower. Hover it to see which OverDrive title it
actually matched against.

If you see wrong matches, raise `match_threshold` in `config.toml` (default
`0.72`; try `0.80`). If books you know are available show as *Not carried*,
lower it.

If you use a **consortium** (Mid-Hudson, Livebrary and similar), availability can
depend on which member library issued your card, so its numbers may not match
what you see when signed in.

## How it works

- **Goodreads**: the embeddable shelf widgets at `/review/grid_widget/<id>` and
  `/review/custom_widget/<id>`, since the RSS feeds were shut off in October
  2026. They carry title, author and cover, but not rating or date added, so
  those columns are blank for books added since then. Shelves over 200 books are
  pieced together from several sort orders, and a sync warns if some may be missing.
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

`tests/test_matching.py` carries a regression case for each failure class
above, including ones found by auditing live sync output against a real shelf.
Add a case there whenever you hit a bad match.

## Notes

- Nothing here needs your library card or Goodreads password.
- Be reasonable with `concurrency`; the default of 4 is deliberately modest
  since thunder is an undocumented endpoint being used as a good citizen.
- Shelf is configurable — point `shelf` at `currently-reading` or any custom
  shelf name, not just `to-read`.
