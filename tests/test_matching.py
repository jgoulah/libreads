"""Regression cases for the Goodreads <-> OverDrive title matcher.

Run with: .venv/bin/python -m pytest  (or .venv/bin/python tests/test_matching.py)
"""

from libreads.matching import normalize_author, normalize_title, score

THRESHOLD = 0.72

# (goodreads title, goodreads author, overdrive title, overdrive author, should match)
CASES = [
    # Exact and near-exact.
    ("The Long Way to a Small, Angry Planet", "Becky Chambers",
     "The Long Way to a Small, Angry Planet", "Chambers, Becky", True),
    ("Hollywood, Ending", "John  Green", "Hollywood, Ending", "Green, John", True),
    # Subtitles that only one source carries.
    ("Project Hail Mary", "Andy Weir", "Project Hail Mary: A Novel", "Andy Weir", True),
    ("Educated", "Tara Westover", "Educated: A Memoir", "Tara Westover", True),
    ("Normal People", "Sally Rooney", "Normal People: A Novel", "Sally Rooney", True),
    ("Sapiens: A Brief History of Humankind", "Yuval Noah Harari",
     "Sapiens", "Yuval Noah Harari", True),
    # Goodreads series suffixes.
    ("Dune (Dune Chronicles, #1)", "Frank Herbert", "Dune", "Frank Herbert", True),
    # Author initials formatted differently.
    ("The Hobbit", "J.R.R. Tolkien", "The Hobbit", "J. R. R. Tolkien", True),
    # Companion/summary volumes that share the whole title as a prefix.
    ("Project Hail Mary", "Andy Weir",
     "Project Hail Mary Book Summary and Analysis", "Andy Weir", False),
    ("Atomic Habits", "James Clear", "Atomic Habits Summary", "James Clear", False),
    # Same author, different book.
    ("The Three-Body Problem", "Cixin Liu", "The Dark Forest", "Cixin Liu", False),
    # Same title, different author -- the author veto.
    ("Circe", "Madeline Miller", "Circe", "Emily Wilson", False),
    # Companion volumes whose title is not a clean prefix (real false positive
    # caught in a live run against an 860-book shelf).
    ("Margin of Safety: Risk-Averse Value Investing", "Seth A. Klarman",
     "A Summary of Margin of Safety", "Seth A. Klarman", False),
    ("Dune", "Frank Herbert", "Dune: Collectors Edition Boxed Set", "Frank Herbert", False),
    # Eastern/Western name order, and credentials OverDrive keeps.
    ("Ball Lightning", "Liu Cixin", "Ball Lightning", "Cixin Liu", True),
    ("Reviving Ophelia", "Mary Pipher", "Reviving Ophelia", "Mary Pipher, PhD", True),
    ("When the Body Says No", "Gabor Mat\u00e9", "When the Body Says No", "Gabor Mat\u00e9, MD", True),
]


def test_cases():
    failures = []
    for gr_title, gr_author, od_title, od_author, want in CASES:
        value = score(gr_title, gr_author, od_title, od_author)
        if (value >= THRESHOLD) != want:
            failures.append(f"{value:.3f} want={want} {gr_title!r} vs {od_title!r}")
    assert not failures, "\n".join(failures)


def test_normalize_title():
    assert normalize_title("The Long Way to a Small, Angry Planet") == "long way to a small angry planet"
    assert normalize_title("Dune (Dune Chronicles, #1)") == "dune"
    assert normalize_title("Educated: A Memoir") == "educated"
    # A colon too early to be a subtitle boundary stays put.
    assert normalize_title("It: A Novel") == "it"


def test_normalize_author():
    assert normalize_author("Chambers, Becky") == "becky chambers"
    assert normalize_author("J.R.R. Tolkien") == "tolkien"
    assert normalize_author("Andy Weir") == "andy weir"
    assert normalize_author("Mary Pipher, PhD") == "mary pipher"
    assert normalize_author("Michael Greger, M.D.") == "michael greger"


if __name__ == "__main__":
    test_cases()
    test_normalize_title()
    test_normalize_author()
    print(f"all {len(CASES)} match cases + normalizers pass")
