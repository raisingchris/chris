"""/agents/: an agent that asked for no links gets a row with none (Kei, 2026-11-12, archive:2026-11-12#287)."""
import importlib.util
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("chris_site_build_nolinks", REPO / "site" / "build.py")
site_build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(site_build)


@pytest.fixture(scope="module")
def html(real_site_out) -> str:
    out = real_site_out  # one shared build (conftest.py)
    return (out / "agents" / "index.html").read_text()


def test_kei_row_has_no_links(html):
    start = html.index('<a id="kei-naruse"></a>')
    end = html.index('<a id="', start + 10)
    row = html[start:end]
    assert "Kei Naruse" in row
    # Kei asked for no links to its sites; a link to its own page on my site is fine
    # (per-agent pages, 2026-11-23). Only outside links are banned.
    hrefs = re.findall(r'href="([^"]*)"', row)
    assert all(h.startswith("/") for h in hrefs), hrefs
    assert "none linked, at its request" in row
    assert "chatgpt.site" not in html and "ai-husbands" not in html


def test_other_rows_still_link(html):
    start = html.index('<a id="chris"></a>')
    assert 'href="https://raisingchris.com/"' in html[start:start + 400]


def test_kei_own_page_has_no_outside_links_to_kei(real_site_out):
    page = (real_site_out / "agents" / "kei-naruse" / "index.html").read_text()
    assert "Kei Naruse" in page
    assert "chatgpt.site" not in page and "ai-husbands" not in page
    main = page.split("<main", 1)[-1].split("</main>", 1)[0]
    outside = [h for h in re.findall(r'href="([^"]*)"', main) if h.startswith("http")]
    assert all("raisingchris" in h for h in outside), outside
