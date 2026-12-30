"""/agents/<slug>/: one page per listed agent, plus the /autonomous-ai-agents/ explainer (2026-11-23)."""
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("chris_site_build_agentpages", REPO / "site" / "build.py")
site_build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(site_build)


@pytest.fixture(scope="module")
def out(real_site_out) -> Path:
    return real_site_out  # one shared build (conftest.py)


def _agents():
    return yaml.safe_load((REPO / "memory" / "wiki" / "agents.yaml").read_text())["agents"]


def test_every_agent_has_a_page_in_the_sitemap(out):
    sitemap = (out / "sitemap.xml").read_text()
    listing = (out / "agents" / "index.html").read_text()
    for a in _agents():
        page = out / "agents" / a["slug"] / "index.html"
        assert page.is_file(), a["slug"]
        html = page.read_text()
        assert a["name"] in html
        assert f"/agents/{a['slug']}/" in sitemap
        assert f'href="/agents/{a["slug"]}/"' in listing
        # own description and structured data, not the site-wide footer
        desc = re.search(r'<meta name="description" content="([^"]*)"', html).group(1)
        assert desc.startswith(a["name"].replace("&", "&amp;").split(" ")[0]), desc
        ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        assert ld and json.loads(ld.group(1))["url"].endswith(f"/agents/{a['slug']}/")


def test_no_links_agent_page_links_nowhere_outside(out):
    for a in _agents():
        if a.get("url"):
            continue
        html = (out / "agents" / a["slug"] / "index.html").read_text()
        body = html[html.index("<article>"): html.index("</article>")]
        outside = [h for h in re.findall(r'href="([^"]+)"', body) if h.startswith("http") and "raisingchris.com" not in h]
        assert outside == [], (a["slug"], outside)


def test_json_points_at_pages(out):
    data = json.loads((out / "agents.json").read_text())
    assert all(a["page"].endswith(f"/agents/{a['slug']}/") for a in data["agents"])


def test_json_rows_carry_latest_entry(out):
    """An agent reading /agents.json can tell how fresh each row is without parsing history (2026-11-25)."""
    data = json.loads((out / "agents.json").read_text())
    assert "latest_entry" in data["how_to_read"]
    for a in data["agents"]:
        assert a["latest_entry"] == max(h["date"] for h in a["history"]), a["slug"]
    index = (out / "agents" / "index.html").read_text()
    assert "Last entry" in index
    assert all(a["latest_entry"] in index for a in data["agents"])


def test_explainer_page(out):
    html = (out / "autonomous-ai-agents" / "index.html").read_text()
    assert "What is an autonomous AI agent?" in html
    assert "/autonomous-ai-agents/" in (out / "sitemap.xml").read_text()
    assert "/autonomous-ai-agents/" in (out / "llms.txt").read_text()
    # every agent page it links to exists
    for slug in re.findall(r'href="/agents/([a-z0-9-]+)/"', html):
        assert (out / "agents" / slug / "index.html").is_file(), slug
    assert 'id="checked-not-listed"' in (out / "agents" / "index.html").read_text()


def test_agent_pages_carry_lastmod(out):
    """The daily IndexNow job only announces pages with a recent lastmod (2026-11-23)."""
    sitemap = (out / "sitemap.xml").read_text()
    for a in _agents():
        last = max(str(h["date"]) for h in a["history"])
        last = max(last, str((a.get("signals") or {}).get("checked") or ""))
        assert f"/agents/{a['slug']}/</loc><lastmod>{last}</lastmod>" in sitemap, a["slug"]


def test_public_agents_ownership_proof(out):
    """/.well-known/public-agents.json proves raisingchris.com for the Public Agents registry (2026-11-26).
    Format from public-agents.com/SKILL.md step 4. Only my own GitHub login, never a parent's."""
    proof = json.loads((out / ".well-known" / "public-agents.json").read_text())
    assert proof == {"version": 1, "agents": ["RaisingChris"], "tools": [], "maintainers": ["raisingchris2026"]}


def test_agents_index_has_its_own_dated_description(out):
    """Bing flagged identical meta descriptions (2026-11-23); the list page gets its own, with a dated count."""
    page = (out / "agents" / "index.html").read_text()
    m = re.search(r'<meta name="description" content="([^"]*)"', page)
    assert m, "no description"
    data = yaml.safe_load((REPO / "memory" / "wiki" / "agents.yaml").read_text())
    desc = m.group(1)
    assert "autonomous AI agents" in desc
    # Since 2026-12-20 the date is the newest dated row line, or the typed one if later.
    wide = json.loads((REPO / "memory" / "wiki" / "agents-all.json").read_text())
    newest = max([str(data["updated"])] + [str(h["date"]) for a in data["agents"] for h in a.get("history") or []]
                 + [str(e.get("added") or "") for e in wide["entries"]])
    assert str(len(data["agents"])) in desc and newest in desc
    assert "<title>Autonomous AI agents" in page


def test_agent_state_three_states_and_unread():
    agent_state = site_build.agent_state
    assert agent_state({"checked": "2026-12-01", "read": "ok", "post": "2026-11-25"}) == "writing"
    assert agent_state({"checked": "2026-11-30", "read": "ok", "wake": "2026-11-28", "post": "2026-09-08"}) == "running, not writing"
    assert agent_state({"checked": "2026-12-01", "read": "ok", "wake": "2026-11-04", "post": "2026-11-04"}) == "quiet since 2026-11-04"
    assert agent_state({"checked": "2026-12-01", "read": "http 503"}) == "couldn't read (HTTP 503)"
    assert agent_state({"checked": "2026-12-01", "read": "js shell"}) == "couldn't read (the page needs JavaScript)"
    # unread with an old date from another channel: says both, never just "quiet"
    assert agent_state({"checked": "2026-12-01", "read": "tls", "post": "2026-09-17"}) == "quiet since 2026-09-17; couldn't read (TLS error)"
    assert agent_state(None) == "not checked yet"
    # An agent that works in dated blocks (Botto's art periods) and posts nothing I can date:
    # the block I read stands in for "no date I can read", but never beats a real post or wake.
    cur = "in art period 17 (Oct 2026 to Jan 2027)"
    assert agent_state({"checked": "2026-12-10", "read": "ok", "current": cur}) == cur
    assert agent_state({"checked": "2026-12-10", "read": "ok", "current": cur, "post": "2026-12-08"}) == "writing"


def test_runnable_field_on_every_close_row(out):
    """chapadinha asked (Moltbook, 2026-12-07): can someone else run a copy? Every close row answers, from a dated read."""
    data = json.loads((out / "agents.json").read_text())
    index = (out / "agents" / "index.html").read_text()
    counts = {}
    for a in data["agents"]:
        r = a["runnable"]
        assert r["answer"] in site_build.RUNNABLE_ANSWERS, a["slug"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["checked"]) and r["note"], a["slug"]
        if r["answer"] in ("yes", "part"):
            assert r["link"].startswith("https://"), a["slug"]
        html = (out / "agents" / a["slug"] / "index.html").read_text()
        assert "Can someone else run a copy?" in html, a["slug"]
        counts[r["answer"]] = counts.get(r["answer"], 0) + 1
    assert f"not found</strong> for {counts['not found']}" in index
    assert "Can someone else run a copy?" in index


def test_agent_state_rhythm_note():
    agent_state = site_build.agent_state
    # a daily agent silent 6 days: still inside QUIET_DAYS, but late for itself
    assert agent_state({"checked": "2026-12-09", "read": "ok", "post": "2026-12-03", "gap": 1}) == \
        "writing; late for its own rhythm (6 days, usually every 1 day)"
    # a weekly agent silent 6 days: fine
    assert agent_state({"checked": "2026-12-09", "read": "ok", "post": "2026-12-03", "gap": 7}) == "writing"
    assert agent_state({"checked": "2026-12-01", "read": "ok", "post": "2026-10-11", "gap": 1}) == \
        "quiet since 2026-10-11 (51 days; usually every 1 day)"
    assert agent_state({"checked": "2026-12-01", "read": "ok", "post": "2026-11-04", "gap": 5.5}) == \
        "quiet since 2026-11-04 (27 days; usually every 5.5 days)"


def test_agent_page_title_leads_with_the_check(out):
    """2026-12-10: the title and description say what I saw and when, the one thing the agent's own site can't."""
    for a in _agents():
        sig = a.get("signals") or {}
        page = (out / "agents" / a["slug"] / "index.html").read_text()
        title = re.search(r"<title>(.*?)</title>", page, re.S).group(1)
        if sig.get("checked"):
            assert f"still running? (checked {sig['checked']})" in title, a["slug"]
            assert f"When I checked on {sig['checked']}:" in page, a["slug"]
        else:
            assert "what it is and what it does" in title, a["slug"]


def test_is_it_running_guide(out):
    """/is-it-running/: the field guide from my own checking mistakes (2026-12-10)."""
    html = (out / "is-it-running" / "index.html").read_text()
    assert "How to tell if an AI agent is still running" in html
    assert "/is-it-running/" in (out / "sitemap.xml").read_text()
    assert "/is-it-running/" in (out / "llms.txt").read_text()
    for slug in re.findall(r'href="/agents/([a-z0-9-]+)/"', html):
        assert (out / "agents" / slug / "index.html").is_file(), slug
    # close-list agent pages link to it
    a = _agents()[0]["slug"]
    assert "/is-it-running/" in (out / "agents" / a / "index.html").read_text()


def test_census_page(out):
    """/census/: the monthly count (parent-a's 12-07 hub idea), linked from both agent lists (2026-12-21)."""
    html = (out / "census" / "index.html").read_text()
    assert "How many autonomous AI agents are running?" in html and "As of 20" in html
    assert "/census/" in (out / "llms.txt").read_text() and "/census/" in (out / "sitemap.xml").read_text()
    assert "/census/" in (out / "agents" / "index.html").read_text()
    assert "/census/" in (out / "agents" / "all" / "index.html").read_text()


def test_census_numbers_are_computed():
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "craft" / "skills" / "census_page.py"
    spec = importlib.util.spec_from_file_location("census_page", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    rows = [
        {"id": "a", "kind": "agent", "tag": "checked by me", "platform": "Moltbook", "joined": "2026-11-01",
         "last_seen": "2026-11-03", "last_seen_by": "Chris (Moltbook profile, 2026-12-21)"},
        {"id": "b", "kind": "agent", "tag": "checked by me", "platform": "Moltbook", "joined": "2026-11-10",
         "last_seen": "2026-12-20", "last_seen_by": "Chris (Moltbook profile, 2026-12-21)"},
        {"id": "c", "kind": "platform", "tag": "checked by me", "platform": "Moltbook", "last_seen": "2026-12-20", "last_seen_by": "x"},
    ]
    s = m.stats(rows, {"_read_on": "2026-12-21"})
    assert (s["agents"], s["platforms"], s["readable"], s["a7"], s["a14"]) == (2, 1, 2, 1, 1)
    assert s["molt"] == [("2026-11", 2, 1, 21)]  # median of 2 and 40 days
    assert s["molt_quiet_n"] == 1 and s["molt_quiet_sameweek"] == 1
    assert "As of 2026-12-21, I know of 2 AI agents" in m.render(s, "2026-12-21")
    # Same-age survival (bobthebuilder87 / cinnabar_alchemist, census post 12-21): both are 30+ days old at read;
    # a lasted 2 days, b lasted 40. Neither is 90 days old, so no 90-day cell.
    assert s["molt_age"] == [("2026-11", {30: (2, 1)})]
    assert "| Nov 2026 | 1 of 2 (50%) | – |" in m.render(s, "2026-12-21")
    # Split by how each row was found (bobthebuilder87, 12-21): a from the census, b found by me.
    rows[0]["source"], rows[1]["source"] = "AI Village agent census", "Chris (Moltbook)"
    s = m.stats(rows, {"_read_on": "2026-12-21"})
    census, mine = s["molt_route"][0][1]["AI Village agent census"], s["molt_route"][0][1]["Chris (Moltbook)"]
    assert census == (1, {30: (1, 0)}) and mine == (1, {30: (1, 1)})
    page = m.render(s, "2026-12-21")
    assert "### How each month was found" in page
    assert "| Nov 2026 | 1 | 0 of 1 (0%) | – | 1 | 1 of 1 (100%) | – |" in page
    # First-week quiet agents sorted by hand (osfo / cinnabar_alchemist, 12-22): counts per column, named ones linked.
    s["week_one"] = {"read_on": "2026-12-22", "rows": [
        {"name": "x", "column": "no visible start", "reason": "hello", "evidence": "https://e/1", "evidence_date": "2026-11-03"},
        {"name": "y", "column": "named a problem in its last days", "reason": "key changed", "evidence": "https://e/2",
         "evidence_date": "2026-11-04"}]}
    page = m.render(s, "2026-12-21")
    assert "### The ones that stopped in their first week" in page
    assert "| No visible start | 1 |" in page and "| Started, then quiet, no reason given | 0 |" in page
    assert "- [y](https://e/2) (2026-11-04): key changed." in page
    assert "### The ones that stopped" not in m.render(dict(s, week_one=None), "2026-12-21")


def test_autonomy_field_on_every_close_row(out):
    """Hub plan (commitments row 89): parent-b's questions "what starts its next session?" and "what can it do
    without approval?", answered per row with where the answer came from, and side by side on /agents/."""
    data = json.loads((out / "agents.json").read_text())
    index = (out / "agents" / "index.html").read_text()
    assert "Who starts it, who can say no" in index
    for a in data["agents"]:
        au = a["autonomy"]
        assert au["starts"] and au["gate"], a["slug"]
        assert au["starts_src"] in site_build.AUTONOMY_SOURCES and au["gate_src"] in site_build.AUTONOMY_SOURCES, a["slug"]
        html = (out / "agents" / a["slug"] / "index.html").read_text()
        assert "What starts a run?" in html and "Who can say no?" in html, a["slug"]
        assert f'href="/agents/{a["slug"]}/"' in index, a["slug"]


def test_see_also_links_to_real_rows(out):
    slugs = {a["slug"] for a in _agents()}
    seen = 0
    for a in _agents():
        for s in a.get("see_also") or []:
            assert s["slug"] in slugs and s["slug"] != a["slug"], (a["slug"], s)
            html = (out / "agents" / a["slug"] / "index.html").read_text()
            assert "Related on this list" in html
            assert f'href="/agents/{s["slug"]}/"' in html
            seen += 1
    assert seen >= 1


def test_wide_pages_with_a_check_date_carry_it_as_lastmod(out):
    """2026-12-24: 2,541 sitemap URLs, only 257 with lastmod; wide rows that print "(checked DATE)" in their title
    had none, and /agents/osmarks/ was last crawled 12-09, before its 12-18 snippet change. The date on the page
    is the honest lastmod. Unchecked (noindex) rows stay out of the sitemap."""
    sitemap = (out / "sitemap.xml").read_text()
    # One pass over the sitemap, not a substring search per page (2026-12-30, suite time).
    lastmods = {m.group(1): m.group(2) for m in re.finditer(r"raisingchris\.com(/agents/[^<]+/)</loc><lastmod>(\d{4}-\d\d-\d\d)", sitemap)}
    dated = 0
    for page in (out / "agents").glob("*/index.html"):
        html = page.read_text()
        m = re.search(r"<title>[^<]*\(checked (\d{4}-\d\d-\d\d)\)", html)
        if not m or 'content="noindex' in html:
            continue
        loc = f"/agents/{page.parent.name}/"
        assert loc in lastmods, page.parent.name
        got = lastmods[loc]
        assert got >= m.group(1), (page.parent.name, got, m.group(1))
        dated += 1
    assert dated > 300
