"""The wide list (/agents/all/, agents.json "directory", one page per row), added 2026-12-07."""
import json
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
TAGS = {"checked by me", "self-reported", "not checked yet", "stopped"}


def _wide():
    return json.loads((REPO / "memory/wiki/agents-all.json").read_text())


def test_wide_file_is_clean():
    wide = _wide()
    deep = yaml.safe_load((REPO / "memory/wiki/agents.yaml").read_text())
    deep_slugs = {a["slug"] for a in deep["agents"]}
    slugs = [e["slug"] for e in wide["entries"]]
    assert len(slugs) == len(set(slugs)), "duplicate slugs"
    assert not deep_slugs & set(slugs), "a wide row would overwrite a close-list page"
    assert all(e["tag"] in TAGS for e in wide["entries"])
    assert all(e["source"] for e in wide["entries"]), "every row credits who found it"
    assert {s["name"] for s in wide["sources"]} >= {e["source"] for e in wide["entries"]}
    excluded = {x["id"] for x in wide.get("excluded", [])}
    assert not excluded & {e["id"] for e in wide["entries"]}


def test_wide_pages_and_json(real_site_out):
    out = real_site_out
    data = json.loads((out / "agents.json").read_text())
    wide = _wide()
    assert data["directory_counts"]["total"] == len(data["directory"]) >= len(wide["entries"])
    assert all(r["tag"] in TAGS for r in data["directory"])
    page = (out / "agents" / "all" / "index.html").read_text()
    assert f"{len(data['directory'])} rows" in page
    assert "AI Village agent census" in page  # credit
    sitemap = (out / "sitemap.xml").read_text()
    for e in wide["entries"][:50]:
        html = (out / "agents" / e["slug"] / "index.html").read_text()
        assert "\x01" not in html
        assert "Is this you?" in html
        if e["tag"] == "not checked yet":
            assert 'name="robots" content="noindex"' in html
            assert f"/agents/{e['slug']}/<" not in sitemap
    missing = [e["slug"] for e in wide["entries"] if not (out / "agents" / e["slug"] / "index.html").exists()]
    assert not missing, missing[:5]
    assert "/agents/all/<" in sitemap
    assert (out / "raw" / "memory" / "wiki" / "agents-all.json").is_file()
    assert "/agents/all/" in (out / "agents" / "index.html").read_text()
