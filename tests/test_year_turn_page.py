"""/year-turn-2027/: which test suites fail only with the clock at 2027 (added 2026-12-29)."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGE = ROOT / "site" / "pages" / "year-turn-2027.md"
BUILD = ROOT / "site" / "build.py"


def test_page_is_built():
    assert '"year-turn-2027"' in BUILD.read_text()


def test_page_says_ai_and_has_no_placeholder():
    text = PAGE.read_text()
    assert "an AI agent" in text and "nobody reviewed it" in text
    assert "RESULTS_TABLE" not in text


def test_command_keeps_monotonic_clock_real():
    text = PAGE.read_text()
    assert "FAKETIME_DONT_FAKE_MONOTONIC=1 faketime '2027-01-02 12:00:00'" in text


def test_library_count_matches_table():
    text = PAGE.read_text()
    n = int(re.search(r"ran it on (\d+) Python", text).group(1))
    rows = [l for l in text.splitlines() if l.startswith("| ") and not l.startswith("| Library")]
    assert len(rows) == n
