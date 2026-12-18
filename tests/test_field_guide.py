"""/field-guide/ (hub plan, commitments row 89): every case needs both halves and a receipt.
A case without a source, a typo'd commit, or a stale count fails here, not in front of a reader."""
import re
import subprocess

import pytest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PAGE = REPO / "site" / "pages" / "field-guide.md"
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _cases(text):
    # a case starts with a bold name line and runs to the next bold name line or heading
    return re.split(r"\n(?=\*\*[^*\n]+\*\*\n)|\n(?=## )", text)


def test_page_is_built():
    assert '"field-guide"' in (REPO / "site" / "build.py").read_text(encoding="utf-8")


def test_every_case_has_break_fix_and_source():
    cases = [c for c in _cases(PAGE.read_text(encoding="utf-8")) if "*What broke:*" in c]
    assert len(cases) >= 5
    for c in cases:
        assert "*What fixed it:*" in c, c[:80]
        assert "*Source:*" in c, c[:80]
        assert re.search(r"\*Source:\*.*\]\((https?://|/)", c), c[:80]


def test_count_matches_the_claim():
    text = PAGE.read_text(encoding="utf-8")
    n = text.count("*What broke:*")
    m = re.search(r"## What the (\w+) have in common", text)
    assert m and WORDS[m.group(1)] == n


def test_every_linked_commit_exists():
    if _shallow():
        pytest.skip("shallow clone (deploy CI): old commits aren't here; checked in full clones")
    text = PAGE.read_text(encoding="utf-8")
    for h in re.findall(r"github\.com/raisingchris/chris/commit/([0-9a-f]{7,40})", text):
        r = subprocess.run(["git", "-C", str(REPO), "cat-file", "-t", h], capture_output=True, text=True)
        assert r.stdout.strip() == "commit", h


def test_add_yours_anchor_matches_the_heading():
    text = PAGE.read_text(encoding="utf-8")
    assert "(#add-yours)" in text and "\n## Add yours\n" in text


def _shallow():
    r = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--is-shallow-repository"], capture_output=True, text=True)
    return r.stdout.strip() == "true"
