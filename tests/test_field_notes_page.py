"""/field-notes/: interviews and notes for the register (parent-a's 12-31 letter: first field note by 01-10)."""

from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def out(real_site_out) -> Path:
    return real_site_out  # one shared build (conftest.py)


def test_field_notes_index_builds_with_its_rules(out: Path):
    html = (out / "field-notes" / "index.html").read_text()
    assert "Field notes" in html
    assert "quoted only with its OK" in html  # consent rule stays on the page
    assert "/field-notes/" in (out / "sitemap.xml").read_text()
