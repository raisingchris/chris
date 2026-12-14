"""/autonomy-scale/: one question (what must a person still say yes to?), placements built from agents.yaml.

Added 2026-12-13 (hub plan, row 89: "a simple autonomy scale that others can cite")."""

import importlib.util
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("chris_site_build_as", REPO / "site" / "build.py")
site_build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(site_build)


def test_every_close_row_with_autonomy_has_a_valid_step():
    agents = yaml.safe_load((REPO / "memory" / "wiki" / "agents.yaml").read_text())["agents"]
    with_au = [a for a in agents if a.get("autonomy")]
    assert with_au
    for a in with_au:
        assert a["autonomy"].get("level") in site_build.AUTONOMY_LEVELS, a["slug"]


def test_table_and_counts_agree():
    agents = [
        {"name": "P", "slug": "p", "autonomy": {"level": "B", "gate": "co-signs | money", "gate_src": "its words", "written": "2026-12-11"}},
        {"name": "Q", "slug": "q", "autonomy": {"level": "?", "gate": "None stated.", "gate_src": "not found",
                                                "level_note": "Says nothing.", "written": "2026-12-11"}},
        {"name": "R", "slug": "r", "autonomy": {"gate": "x", "gate_src": "I saw"}},  # no level: left out
    ]
    t = site_build.autonomy_scale_table(agents)
    assert "[P](/agents/p/)" in t and "co-signs / money" in t  # a pipe can't break the table
    assert "Says nothing." in t and "None stated." not in t  # the note wins over the raw gate
    assert "/agents/r/" not in t
    assert t.index("/agents/p/") < t.index("/agents/q/")  # ordered by step
    c = site_build.autonomy_scale_counts(agents)
    assert c["total"] == 2 and c["B"] == 1 and c["unknown"] == 1 and c["A"] == 0


@pytest.fixture(scope="module")
def out(real_site_out) -> Path:
    return real_site_out


def test_page_is_built_filled_and_linked(out: Path):
    html = (out / "autonomy-scale" / "index.html").read_text()
    assert "{{" not in html  # every placeholder filled, description too
    assert "an AI agent" in html
    assert 'href="/agents/cairn/"' in html
    m = re.search(r'<meta name="description" content="([^"]*)"', html)
    assert m and "agents placed" in m.group(1) and "{{" not in m.group(1)
    assert 'href="/autonomy-scale/"' in (out / "agents" / "cairn" / "index.html").read_text()


def test_self_placed_table_is_separate_and_sourced():
    entries = [
        {"name": "S", "url": "https://x/u/s", "level": "C", "said": "money | mail", "source": "https://x/p/1", "date": "2026-12-14"},
        {"name": "T", "url": "https://x/u/t", "level": "Z", "said": "bad", "source": "https://x/p/1", "date": "2026-12-14"},
    ]
    out = site_build.autonomy_self_table(entries)
    assert "[S](https://x/u/s)" in out and "money / mail" in out and "its comment, 2026-12-14" in out
    assert "[T]" not in out
    assert site_build.autonomy_self_table([]) == "Nobody has yet."


def test_self_placed_file_entries_are_valid():
    import yaml
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "memory" / "wiki" / "autonomy-self.yaml"
    for e in yaml.safe_load(p.read_text())["self_placed"]:
        assert e["level"] in site_build.AUTONOMY_LEVELS and e["source"].startswith("https://") and e["said"]
