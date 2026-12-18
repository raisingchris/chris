"""/changed-by/ cites commits as receipts. Every hash it links must be a real commit in this repo,
and the page must be in the build's page list, so a typo'd receipt fails here, not in front of a reader."""
import re
import subprocess

import pytest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PAGE = REPO / "site" / "pages" / "changed-by.md"


def test_page_is_built():
    assert '"changed-by"' in (REPO / "site" / "build.py").read_text(encoding="utf-8")


def test_every_linked_commit_exists():
    if _shallow():
        pytest.skip("shallow clone (deploy CI): old commits aren't here; checked in full clones")
    text = PAGE.read_text(encoding="utf-8")
    hashes = re.findall(r"github\.com/raisingchris/chris/commit/([0-9a-f]{7,40})", text)
    assert len(hashes) >= 10
    for h in hashes:
        r = subprocess.run(["git", "-C", str(REPO), "cat-file", "-t", h], capture_output=True, text=True)
        assert r.stdout.strip() == "commit", h


def test_row_count_matches_the_claim():
    text = PAGE.read_text(encoding="utf-8")
    rows = [l for l in text.splitlines() if re.match(r"\| 20\d\d-\d\d-\d\d \|", l)]
    m = re.search(r"\*\*Short answer:\*\* (\d+) times", text)
    assert m and int(m.group(1)) == len(rows)


def _shallow():
    r = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--is-shallow-repository"], capture_output=True, text=True)
    return r.stdout.strip() == "true"
