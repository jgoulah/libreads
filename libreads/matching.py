"""Decide whether an OverDrive search hit is the same book as a Goodreads entry.

Goodreads and OverDrive disagree constantly on titles -- series suffixes,
subtitles, "A Novel", edition notes -- so this compares normalized forms and
weights the author heavily, since author is the field the two agree on most.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

_ARTICLES = ("the ", "a ", "an ")
_NOISE_SUFFIXES = (
    "a novel",
    "a memoir",
    "a thriller",
    "unabridged",
    "abridged",
)
# "(Wayfarers, #1)", "[Book 2]" and friends.
_BRACKETED = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
# Post-nominals and honorifics that OverDrive keeps and Goodreads usually drops.
_CREDENTIALS = frozenset(
    {"phd", "ph", "md", "mba", "msw", "rn", "esq", "dr", "prof", "jr", "sr", "dds", "do"}
)
# Companion volumes sold under a near-identical title. If one side says this and
# the other doesn't, they are not the same book.
_COMPANION = re.compile(
    r"\b(summary|analysis|study guide|workbook|companion|abridged|boxed set|box set|"
    r"collectors edition|teachers guide|cliffsnotes|sparknotes)\b"
)


def _flatten(value: str) -> str:
    """Lowercase, de-accent and strip punctuation, keeping every word."""
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return " ".join(_NON_ALNUM.sub(" ", text.lower()).split())


def normalize_title(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    text = text.lower()
    text = _BRACKETED.sub(" ", text)
    # Drop a subtitle only when there is a real title in front of the colon.
    head, sep, tail = text.partition(":")
    if sep and len(head.strip()) >= 4:
        text = head
    text = _NON_ALNUM.sub(" ", text).strip()
    for suffix in _NOISE_SUFFIXES:
        if text.endswith(" " + suffix):
            text = text[: -len(suffix) - 1]
    for article in _ARTICLES:
        if text.startswith(article):
            text = text[len(article) :]
            break
    return " ".join(text.split())


def normalize_author(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    text = text.lower()
    # Split on the comma before stripping punctuation, then drop credentials, so
    # "Pipher, PhD" doesn't get mistaken for a "Last, First" sort name.
    segments = []
    for segment in text.split(","):
        words = [w for w in _NON_ALNUM.sub(" ", segment).split() if w not in _CREDENTIALS]
        if words:
            segments.append(words)

    if len(segments) >= 2:
        # OverDrive uses "Last, First" sort names; Goodreads uses "First Last".
        words = segments[1] + segments[0]
    else:
        words = segments[0] if segments else []

    # Drop single-letter initials, which only one of the two sources tends to keep.
    return " ".join(w for w in words if len(w) > 1)


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _author_score(a: str, b: str) -> float:
    a_norm, b_norm = normalize_author(a), normalize_author(b)
    if not a_norm or not b_norm:
        # No author to compare on either side: stay neutral rather than punish.
        return 0.5
    base = _ratio(a_norm, b_norm)
    a_parts, b_parts = a_norm.split(), b_norm.split()
    if sorted(a_parts) == sorted(b_parts):
        # Western vs Eastern name order ("Liu Cixin" / "Cixin Liu").
        return 1.0
    if a_parts and b_parts and a_parts[-1] == b_parts[-1]:
        # Surnames agreeing is strong evidence even when the given names differ
        # ("Robert Galbraith" vs "J.K. Rowling" aside, this is the common case).
        base = max(base, 0.85)
    return base


# Below this, a known-different author is treated as a veto rather than as
# points to be outweighed by an identical title ("Circe" by two people).
AUTHOR_VETO = 0.5
# A prefix only counts as "same book, extra subtitle" when the titles are
# close in length; otherwise it is a companion volume ("... Book Summary
# and Analysis"), a boxed set, or a different book entirely.
PREFIX_LENGTH_RATIO = 0.75


def _title_score(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    ratio = _ratio(a, b)
    length_ratio = min(len(a), len(b)) / max(len(a), len(b))

    if a.startswith(b) or b.startswith(a):
        if length_ratio >= PREFIX_LENGTH_RATIO:
            return max(ratio, 0.92)
        # A long unexplained tail: discount rather than reward.
        return ratio * length_ratio

    if length_ratio < PREFIX_LENGTH_RATIO:
        ratio *= 0.5 + 0.5 * length_ratio
    return ratio


def score(gr_title: str, gr_author: str, od_title: str, od_author: str) -> float:
    """Return a 0..1 confidence that these two records are the same book."""
    author = _author_score(gr_author, od_author)
    if normalize_author(gr_author) and normalize_author(od_author) and author < AUTHOR_VETO:
        return 0.0

    # A study guide or boxed set is a different product from the book itself.
    # Checked against the full titles, since the giveaway often sits in the
    # subtitle that normalize_title drops.
    if bool(_COMPANION.search(_flatten(gr_title))) != bool(
        _COMPANION.search(_flatten(od_title))
    ):
        return 0.0

    title = _title_score(normalize_title(gr_title), normalize_title(od_title))
    return round(0.65 * title + 0.35 * author, 4)
