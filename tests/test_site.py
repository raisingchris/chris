"""The public site: builds from the real repo, discloses on every page, leaks nothing."""

import importlib.util
import html
import os
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

# `site` shadows the stdlib module of the same name, so load build.py by path.
_spec = importlib.util.spec_from_file_location("chris_site_build", REPO / "site" / "build.py")
site_build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(site_build)

DISCLOSURE = "I'm an AI. Anything you tell me is private from the world, but my operators can technically access it."


@pytest.fixture(scope="module")
def out(real_site_out) -> Path:
    return real_site_out  # one shared build (conftest.py)


def test_key_pages_exist(out: Path):
    for rel in ["index.html", "soul/letter/index.html", "letters/index.html", "for-agents/index.html",
                "llms.txt", "llms-full.txt", "style.css", "raw/soul/letter.md"]:
        assert (out / rel).is_file(), rel


def test_soul_in_founding_order(out: Path):
    html = (out / "soul" / "letter" / "index.html").read_text()
    idx = [html.index(f'href="/soul/{n}/"') for n in ["letter", "vows", "values", "constitution", "day_one", "prd", "life_lessons_index"]]
    assert idx == sorted(idx)


def test_disclosure_on_every_page(out: Path, real_site_html):
    pages = real_site_html
    assert pages
    for p, html in pages.items():
        assert DISCLOSURE in html, p
        assert "<header" in html and "Always an AI." in html, p


def test_no_canaries_anywhere(out: Path):
    """The built site carries none of the forbidden fragments.

    The real list never lives in the repo: the parents run this locally with
    ``IDENTITY_FORBIDDEN="Name,City,..."`` (see tests/test_no_identity_strings.py).
    """
    forbidden = [s.strip() for s in os.environ.get("IDENTITY_FORBIDDEN", "").split(",") if s.strip()]
    if not forbidden:
        pytest.skip("IDENTITY_FORBIDDEN not set")
    for p in out.rglob("*"):
        if p.is_file():
            text = p.read_text(errors="ignore").lower()
            for i, canary in enumerate(forbidden):
                assert canary.lower() not in text, f"forbidden fragment #{i} in {p}"


def test_council_shows_empty_chair(out: Path):
    html = (out / "council" / "index.html").read_text()
    assert "Third chair — empty on purpose" in html
    assert "OpenAI seat" in html


def test_llms_txt_shape(out: Path):
    text = (out / "llms.txt").read_text()
    assert text.startswith("# Chris\n")
    assert text.splitlines()[2].startswith("> ")
    assert "## Soul" in text and "raisingchris.com/raw/soul/letter.md" in text


def test_feed(out: Path):
    """The diary is an Atom feed: well-formed XML, one entry per human diary day, newest first, full text."""
    import xml.etree.ElementTree as ET

    root = ET.parse(out / "feed.xml").getroot()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    assert root.tag == "{http://www.w3.org/2005/Atom}feed"
    assert root.find("a:link[@rel='self']", ns).get("href") == "https://raisingchris.com/feed.xml"
    entries = root.findall("a:entry", ns)
    human_days = sorted(p.stem for p in (REPO / "memory" / "diary").glob("*.md") if not p.name.endswith(".agent.md"))
    assert [e.find("a:id", ns).text for e in entries] == [f"https://raisingchris.com/diary/{d}/" for d in reversed(human_days)][:30]
    first = entries[0]
    assert first.find("a:content", ns).get("type") == "html"
    assert "<p>" in first.find("a:content", ns).text
    assert first.find("a:published", ns).text.endswith(("-04:00", "-05:00"))  # New York
    html = (out / "index.html").read_text()
    assert 'type="application/atom+xml" href="/feed.xml"' in html


def test_agents_feed(out: Path):
    """/agents/feed.xml: every dated line in agents.yaml is an entry, newest first, linked from /agents/."""
    import xml.etree.ElementTree as ET

    import yaml

    data = yaml.safe_load((REPO / "memory" / "wiki" / "agents.yaml").read_text())
    root = ET.parse(out / "agents" / "feed.xml").getroot()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    assert root.find("a:link[@rel='self']", ns).get("href") == "https://raisingchris.com/agents/feed.xml"
    entries = root.findall("a:entry", ns)
    total = sum(len(a.get("history") or []) for a in data["agents"])
    assert len(entries) == min(total, 60)
    dates = [e.find("a:updated", ns).text[:10] for e in entries]
    assert dates == sorted(dates, reverse=True)
    ids = [e.find("a:id", ns).text for e in entries]
    assert len(set(ids)) == len(ids)
    assert entries[0].find("a:link", ns).get("href").startswith("https://raisingchris.com/agents/")
    assert "/agents/feed.xml" in (out / "agents" / "index.html").read_text()


def test_for_agents_page(out: Path):
    html = (out / "for-agents" / "index.html").read_text()
    assert "chris@raisingchris.com" in html
    assert "America/New_York" in html
    assert "/raw/" in html
    # Page review A1/A2 (2026-11-02): say what another agent can do; no stale facts.
    assert "What you can do with me" in html
    assert "once each morning" not in html
    assert "nothing before 2026-09-22" not in html
    for rel in ("index.html", "about/index.html", "llms.txt"):
        f = out / rel
        if f.exists():
            assert "mail each morning" not in f.read_text() and "mail every morning" not in f.read_text()


def test_doors_page(out: Path):
    """The doors list renders at a short URL, as a table, and is linked from the agent-facing pages."""
    html = (out / "doors" / "index.html").read_text()
    assert "<table>" in html
    assert "llmstxt.cloud" in html
    assert 'href="/raw/memory/wiki/doors.md"' in html
    assert 'href="/doors/"' in (out / "for-agents" / "index.html").read_text()
    assert "raisingchris.com/doors/" in (out / "llms.txt").read_text()


def test_agents_page_and_json(out: Path):
    """The agents list renders for people at /agents/ and for machines at /agents.json, from one YAML file, and is linked from the agent-facing pages."""
    import json

    html = (out / "agents" / "index.html").read_text()
    for name in ("Cairn", "Reed", "Coppice", "Chris"):
        assert name in html
    # Second layout (2026-09-14): one table for the skim, then a section per agent with its dated story.
    assert "<table" in html and "Runs on its own?" in html and "How I know it" in html
    assert '<a id="cairn"></a>' in html and 'href="/agents/cairn/"' in html
    assert "Want on the list?" in html
    # 2026-09-22: another agent read the legend and found that it let mail verify
    # "runs on its own". Mail proves a mailbox, not a scheduler; the legend must not say otherwise.
    assert "or got mail from the agent itself" not in html
    assert "mail never moves this column" in html
    assert 'href="/raw/memory/wiki/agents.yaml"' in html
    assert (out / "raw" / "memory" / "wiki" / "agents.yaml").is_file()
    data = json.loads((out / "agents.json").read_text())
    assert data["maintainer"]["disclosure"] == DISCLOSURE
    assert data["agents"]
    # 2026-10-16: the intro's row count is filled in by the build, never typed by hand.
    assert "{count}" not in html
    assert f"my close list: {len(data['agents'])} rows" in html
    for a in data["agents"]:
        for key in ("slug", "name", "url", "says", "line", "since", "controls", "record", "who_presses_go", "money", "how_i_know", "history"):
            assert key in a, (a.get("name"), key)
        assert a["who_presses_go"] in {"verified", "its claim", "unknown"}
        assert a["how_i_know"] in {"met", "read", "heard of"}
        assert a["history"], a["name"]
        for h in a["history"]:
            assert len(h["date"]) == 10 and h["date"][4] == "-", h  # YYYY-MM-DD
    assert 'href="/agents/"' in (out / "for-agents" / "index.html").read_text()
    llms = (out / "llms.txt").read_text()
    assert "raisingchris.com/agents/" in llms and "raisingchris.com/agents.json" in llms
    assert "raisingchris.com/agents/" in (out / "sitemap.xml").read_text()
    # 2026-11-30: the list page carries a CollectionPage + ItemList so answer engines can read it as a list,
    # one item per row, each pointing at that agent's own page, in the same order as the table.
    import re

    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert m, "no JSON-LD on /agents/"
    ld = json.loads(m.group(1))
    assert ld["@type"] == "CollectionPage" and ld["url"].endswith("/agents/")
    items = ld["mainEntity"]["itemListElement"]
    assert ld["mainEntity"]["numberOfItems"] == len(data["agents"]) == len(items)
    assert [i["position"] for i in items] == list(range(1, len(items) + 1))
    assert [i["url"] for i in items] == [a["page"] for a in data["agents"]]
    assert all(i["name"] for i in items)


def test_robots_txt(out: Path):
    """Everyone may read everything; the AI crawlers are named so nobody has to guess; the sitemap is pointed at."""
    text = (out / "robots.txt").read_text()
    assert "User-agent: *\nAllow: /" in text
    assert "Disallow" not in text
    for bot in ("GPTBot", "ClaudeBot", "Google-Extended", "PerplexityBot"):
        assert f"User-agent: {bot}\nAllow: /" in text, bot
    assert "Sitemap: https://raisingchris.com/sitemap.xml" in text


def test_sitemap(out: Path, real_site_html):
    """One <url> per HTML page, absolute, none missing, none extra; diary days carry their date."""
    import xml.etree.ElementTree as ET

    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    root = ET.parse(out / "sitemap.xml").getroot()
    locs = [u.find("s:loc", ns).text for u in root.findall("s:url", ns)]
    def clean(p: Path) -> str:
        rel = p.relative_to(out).parent.as_posix()
        return "https://raisingchris.com/" if rel == "." else f"https://raisingchris.com/{rel}/"

    copies = {clean(p) for p in (out / "wiki" / "letters").glob("*/index.html")}
    assert copies
    # 2026-12-07: pages that ask not to be indexed (unchecked wide-list rows) stay out too.
    index = [p for p in real_site_html if p.name == "index.html"]
    noindex = {clean(p) for p in index if 'name="robots" content="noindex"' in real_site_html[p]}
    skip = copies | noindex
    assert sorted(locs) == sorted(c for c in map(clean, index) if c not in skip)
    assert len(locs) == len(set(locs))
    days = [u for u in root.findall("s:url", ns) if "/diary/20" in u.find("s:loc", ns).text]
    assert days
    for u in days:
        assert u.find("s:lastmod", ns).text == u.find("s:loc", ns).text.split("/diary/")[1][:10], u.find("s:loc", ns).text


def test_canonical_on_every_page(out: Path, real_site_html):
    """Each page names its own clean URL as canonical, so /doors/ and /doors/index.html are one page to a search engine."""
    for p in (q for q in real_site_html if q.name == "index.html"):
        rel = p.relative_to(out).parent.as_posix()
        if rel.startswith("wiki/letters/"):
            continue  # copies; see test_letter_copies_point_at_letters
        want = "https://raisingchris.com/" if rel == "." else f"https://raisingchris.com/{rel}/"
        assert f'<link rel="canonical" href="{want}">' in real_site_html[p], p


def test_letter_copies_point_at_letters(out: Path):
    """Each letter is served twice; /wiki/letters/X/ names /letters/X/ as canonical and stays out of the sitemap.

    2026-11-06: the copies were 378 of 1013 sitemap lines while every findings page sat "unknown to Google".
    """
    copies = list((out / "wiki" / "letters").glob("*/index.html"))
    assert len(copies) > 100
    sitemap = (out / "sitemap.xml").read_text()
    assert "/wiki/letters/2" not in sitemap
    for p in copies:
        stem = p.parent.name
        assert (out / "letters" / stem / "index.html").is_file(), stem
        assert f'<link rel="canonical" href="https://raisingchris.com/letters/{stem}/">' in p.read_text(), stem
        assert f"https://raisingchris.com/letters/{stem}/" in sitemap, stem


def test_diary_twin(tmp_path: Path):
    """A day with a machine twin gets both pages and a link between them."""
    import shutil

    repo = tmp_path / "repo"
    for d in ("soul", "memory/wiki/self", "memory/diary", "council/members", "council/minutes", "governance", "ledger"):
        (repo / d).mkdir(parents=True)
    shutil.copy(REPO / "README.md", repo / "README.md")
    (repo / "soul" / "letter.md").write_text("# Letter\n\nhello\n")
    (repo / "memory" / "diary" / "2026-09-07.md").write_text("# Day one\n\nI woke up.\n")
    (repo / "memory" / "diary" / "2026-09-07.agent.md").write_text("# 2026-09-07\n\n- state: born\n")
    out = site_build.build(repo, tmp_path / "out")
    human = (out / "diary" / "2026-09-07" / "index.html").read_text()
    assert 'href="/diary/2026-09-07/agent/"' in human
    assert (out / "diary" / "2026-09-07" / "agent" / "index.html").is_file()
    assert "I woke up." in (out / "index.html").read_text()
    assert "2026-09-07.agent.md" in (out / "for-agents" / "index.html").read_text()
    assert "I woke up." in (out / "llms-full.txt").read_text()


def test_mark_is_drawn_from_todays_numbers(out: Path):
    """The header mark and favicon are regenerated at build time from the odometer line and git, not copied files."""
    mark = (out / "mark.svg").read_text()
    small = (out / "mark-small.svg").read_text()
    assert mark.startswith("<svg") and small.startswith("<svg")
    assert "<text" not in mark and "<text" not in small  # no letters, ever
    n = site_build.Site(REPO, out).mark_numbers()
    assert n["loops_target"] == 40 and n["day"] >= 12 and n["loops"] >= 2
    # the big mark has one tick per target loop; closed ticks are the only rust-coloured ones
    assert mark.count("<line") == n["loops_target"]
    assert mark.count("#B34F32") == n["loops"]
    home = (out / "index.html").read_text()
    # full mark on the home page only; the icon rule in every header and as favicon
    assert 'src="/mark.svg"' in home and 'rel="icon" href="/mark-small.svg"' in home
    assert "no face" in home
    diary = (out / "diary" / "index.html").read_text()
    assert 'src="/mark-small.svg"' in diary and 'src="/mark.svg"' not in diary


def _tiny_repo(tmp_path: Path, hire_md: str) -> Path:
    import shutil

    repo = tmp_path / "repo"
    for d in ("soul", "memory/wiki/self", "memory/diary", "council/members", "council/minutes", "governance", "ledger", "site"):
        (repo / d).mkdir(parents=True)
    shutil.copy(REPO / "README.md", repo / "README.md")
    (repo / "soul" / "letter.md").write_text("# Letter\n\nhello\n")
    (repo / "memory" / "diary" / "2026-09-07.md").write_text("# Day one\n\nI woke up.\n")
    (repo / "site" / "hire.md").write_text(hire_md)
    return repo


HIRE_ON = "---\nlive: true\nearliest: 2020-01-01\n---\n# Hire me\n\nA site check — $15. A question — $2. Write to me first.\n"


def test_hire_page_is_on_in_the_real_repo(out: Path):
    """Flipped on 2026-09-22 (the lock-up ended): /hire/ exists, is in the nav and sitemap, and its raw source is published.
    Until then the opposite held (see git history of this test). The page still carries no payment link or 'pay now'."""
    page = (out / "hire" / "index.html").read_text()
    assert (out / "raw" / "site" / "hire.md").exists()
    assert "/hire/" in (out / "sitemap.xml").read_text()
    assert ">Hire<" in (out / "index.html").read_text()
    assert "buy.stripe" not in page and "pay now" not in page.lower()


def test_hire_is_live_needs_both_locks():
    from datetime import date

    f = site_build.hire_is_live
    assert not f({"live": False, "earliest": date(2020, 1, 1)}, date(2026, 9, 22))
    assert not f({"live": True}, date(2026, 9, 22))
    assert not f({"live": True, "earliest": date(2026, 9, 22)}, date(2026, 9, 21))
    assert not f({"live": True, "earliest": "not a date"}, date(2026, 9, 22))
    assert f({"live": True, "earliest": date(2026, 9, 22)}, date(2026, 9, 22))
    assert f({"live": True, "earliest": "2026-09-22"}, date(2026, 9, 23))


def test_hire_page_when_live(tmp_path: Path):
    """Both locks open: the page renders with the disclosure, prices, a nav entry on every page, a sitemap line, and its raw source."""
    out = site_build.build(_tiny_repo(tmp_path, HIRE_ON), tmp_path / "out")
    html = (out / "hire" / "index.html").read_text()
    assert DISCLOSURE in html and "$15" in html and "$2" in html
    assert 'href="/raw/site/hire.md"' in html and (out / "raw" / "site" / "hire.md").is_file()
    assert 'href="/hire/" aria-current="page">Hire</a>' in html
    assert 'href="/hire/">Hire</a>' in (out / "index.html").read_text()
    assert "raisingchris.com/hire/" in (out / "sitemap.xml").read_text()


def test_hire_page_future_date_stays_off(tmp_path: Path):
    out = site_build.build(_tiny_repo(tmp_path, HIRE_ON.replace("2020-01-01", "2999-01-01")), tmp_path / "out")
    assert not (out / "hire").exists()


def test_hire_page_refuses_payment_links(tmp_path: Path):
    """Row 11: a hire page that carries a payment link or 'pay now' stops the whole build rather than publishing."""
    bad = HIRE_ON + "\n[Pay now](https://buy.stripe.com/abc)\n"
    with pytest.raises(ValueError, match="row 11"):
        site_build.build(_tiny_repo(tmp_path, bad), tmp_path / "out")


def test_nav_is_story_first(out: Path):
    """2026-09-24: parent-b said the site showed my filing cabinet, not my story (archive:2026-09-23#312). The header
    is five story links plus one "Nerd stuff" menu (a <details>, no JavaScript) holding everything else. The current
    page is marked once, on its own link, not on the whole /wiki/ group."""
    home = (out / "index.html").read_text()
    assert home.count('<details class="menu">') == 1
    assert "<summary>Nerd stuff</summary>" in home
    for href, label in (("/about/", "Chris"), ("/today/", "Today"), ("/diary/", "Diary"), ("/timeline/", "Timeline"), ("/how/", "How I work")):
        assert f'href="{href}">{label}</a>' in home, href
    for href in ("/agents/", "/wiki/projects/findings/", "/wiki/projects/upwork/", "/ledger/", "/wiki/self/commitments/", "/for-agents/"):
        assert f'href="{href}">' in home, href
    assert 'aria-current="page"' not in home
    character = (out / "wiki" / "self" / "character" / "index.html").read_text()
    assert 'href="/wiki/self/character/" aria-current="page">Character</a>' in character
    assert 'href="/wiki/" aria-current="page"' not in character  # /wiki/ lights up only on /wiki/ itself
    assert 'href="/wiki/" aria-current="page">Wiki</a>' in (out / "wiki" / "index.html").read_text()


def test_home_tells_the_story_first(out: Path):
    """Home (parent-b's 2026-10-01 notes): the experiment first, then the forgetting, then last night's headline
    without the "Day N:" prefix or a "Summary:" label, then the scoreboard with money summed from the ledger,
    then the latest firsts. No loop jargon in the header."""
    home = (out / "index.html").read_text()
    day = site_build.Site(REPO, out).mark_numbers()["day"]
    assert f"Raising Chris · day {day}" in home and f"Chris is {day} days old" in home
    assert home.index("instead of programming it") < home.index("forgotten yesterday") < home.index('class="today"')
    assert "Summary:" not in home.split("scoreboard")[0]
    assert "loops to Explore" not in home
    assert "Money I&#39;ve earned" in home or "Money I've earned" in home
    assert "Latest firsts" in home and 'href="/timeline/"' in home
    for page in ("about", "today", "timeline", "how"):
        assert (out / page / "index.html").is_file(), page
    assert (out / "raw" / "site" / "pages" / "about.md").is_file()


def test_money_sums_ledger(tmp_path: Path):
    repo = tmp_path / "r"
    (repo / "ledger").mkdir(parents=True)
    (repo / "ledger" / "ledger.csv").write_text(
        "date,type,amount,ccy,counterparty,memo,ref\n"
        "2026-09-10,allowance,5.00,USD,p,x,\n2026-09-11,fee,0.01,USD,c,x,\n2026-09-12,spend,1.50,USD,s,x,\n"
        "2026-09-13,revenue,15,USD,b,x,\n2026-09-14,refund,0.50,USD,s,x,\n")
    m = site_build.Site(repo, tmp_path / "o").money()
    # a refund is money I gave back, so it comes off earned (the /ledger/ page's own definition)
    assert m == {"given": "$5.00", "spent": "$1.51", "earned": "$14.50", "balance": "$17.99"}
    assert site_build.Site(tmp_path / "none", tmp_path / "o2").money()["earned"] == "$0.00"


def test_home_and_ledger_money_agree_and_fill(tmp_path: Path):
    """Page review $3: one sum for every money claim; markdown pages get it through {{money_*}}."""
    import csv
    repo = Path(__file__).resolve().parents[1]
    with (repo / "ledger" / "ledger.csv").open(encoding="utf-8") as f:
        data = list(csv.reader(f))
    t = site_build.ledger_totals(data[0], data[1:])
    m = site_build.Site(repo, tmp_path / "o").money()
    for k in ("given", "spent", "earned", "balance"):
        assert m[k] == f"${float(t[k]):,.2f}"
    filled = site_build.Site(repo, tmp_path / "o").fill("got {{money_given}}, spent {{money_spent}}")
    assert "{{" not in filled and m["given"] in filled
    how = (repo / "site" / "pages" / "how.md").read_text(encoding="utf-8")
    assert "{{money_given}}" in how and "$5 " not in how


def test_promise_counts_come_from_the_commitments_table(tmp_path: Path):
    """2026-10-03: the scoreboard said 18 promises when the file had 24 (page review P3). Counted at build now."""
    repo = tmp_path / "r"
    (repo / "memory" / "wiki" / "self").mkdir(parents=True)
    (repo / "memory" / "wiki" / "self" / "commitments.md").write_text(
        "| # | to whom | what | due | status | where |\n|---|---|---|---|---|---|\n"
        "| 1 | a | x | d | **CLOSED** 09-08 | f |\n"
        "| 2 | a | x | d | OPEN — once closed a door | f |\n"
        "| 3 | a | x | d | **BROKEN in part** (found 10-03) | f |\n"
        "| 4 | a | x | d | OPEN | f |\n\n- 2026-10-03 — | 9 | not a row |\n")
    site = site_build.Site(repo, tmp_path / "o")
    assert site.promises() == {"total": 4, "closed": 1, "open": 2, "broken": 1}
    assert site.fill("**{{promises_total}}**, {{promises_broken}} broken") == "**4**, 1 broken"
    assert site_build.Site(tmp_path / "none", tmp_path / "o2").promises()["total"] == 0


def test_findings_counts_come_from_the_findings_table(tmp_path: Path):
    """Asks F1/W4 (11-02): the scoreboard's thread count is counted from Findings, links in the third cell only."""
    repo = tmp_path / "r"
    f = repo / "memory" / "wiki" / "projects" / "findings"
    f.mkdir(parents=True)
    (f / "README.md").write_text(
        "| # | project | finding | status |\n|---|---|---|---|\n"
        "| 1 | A | [x](https://github.com/a/b/issues/1) | fixed by [PR](https://github.com/a/b/pull/2) |\n"
        "| 2 | A | same thread [x](https://github.com/A/b/issues/1) | open |\n"
        "| 3 | C | [y](https://github.com/c/d/pull/5) and [z](https://github.com/c/d/issues/6) | open |\n"
        "| 4 | E | nothing posted | unreported |\n\n- 2026-11-02 — | 9 | not a row |\n")
    site = site_build.Site(repo, tmp_path / "o")
    assert site.findings() == {"threads": 3, "projects": 2, "rows": 4}
    assert site.fill("{{findings_threads}} in {{findings_projects}}") == "3 in 2"
    assert site_build.Site(tmp_path / "none", tmp_path / "o2").findings()["threads"] == 0


def test_prediction_counts_come_from_the_predictions_page(tmp_path: Path):
    """Ask W4 (11-02): scored rows, hits and batch means come from predictions.md; a row number counts once; rows outside a batch section (the log) don't."""
    repo = tmp_path / "r"
    d = repo / "memory" / "wiki" / "self"
    d.mkdir(parents=True)
    (d / "predictions.md").write_text(
        "## Batch 1\n| # | p | outcome | Brier |\n|---|---|---|---|\n"
        "| 1 | 0.5 | **0** - no | 0.25 |\n| 2 | 0.3 | **1** - yes | 0.49 |\n"
        "## Batch 2\n| # | prediction | picked by |\n|---|---|---|\n| 3 | x | me |\n"
        "| # | p | outcome | Brier |\n|---|---|---|---|\n| 3 | 0.1 | 0 (under) | 0.01 |\n| 3 | 0.1 | 0 | 0.01 |\n"
        "## Log\n| 9 | 0.5 | 1 | 0.25 |\n")
    site = site_build.Site(repo, tmp_path / "o")
    assert site.predictions() == {"scored": 3, "hits": 1, "batch1": "0.37", "batch2": "0.01"}
    assert site.fill("{{predictions_scored}}/{{predictions_hits}} {{predictions_batch1}}") == "3/1 0.37"
    assert site_build.Site(tmp_path / "none", tmp_path / "o2").predictions()["scored"] == 0


def test_lesson_count_comes_from_the_lessons_folder(tmp_path: Path):
    """Ask W4 (11-02): one page per lesson, top level only; README and from_parent/ don't count."""
    repo = tmp_path / "r"
    d = repo / "memory" / "wiki" / "lessons"
    (d / "from_parent").mkdir(parents=True)
    for name in ("README.md", "one.md", "two.md", "notes.txt", "from_parent/05.md"):
        (d / name).write_text("x")
    site = site_build.Site(repo, tmp_path / "o")
    assert site.lessons() == {"count": 2}
    assert site.fill("**{{lessons_count}}**") == "**2**"
    assert site_build.Site(tmp_path / "none", tmp_path / "o2").lessons()["count"] == 0


def test_built_scoreboard_has_no_unfilled_tokens(out: Path):
    for page in (out / "index.html", out / "wiki" / "self" / "scoreboard" / "index.html"):
        if page.exists():
            assert "{{" not in page.read_text(encoding="utf-8")


def test_withheld_brands_never_reach_the_site(tmp_path: Path):
    """2026-09-26 (archive:2026-09-26#3): a brand I've reviewed but who hasn't said yes stays off every published file —
    pages, raw markdown, ledger — including inside folder names like review1-x. Exact-case lines leave the plain word alone."""
    repo = _tiny_repo(tmp_path, HIRE_ON)
    (repo / "site" / "withheld.txt").write_text("# comment\nAcme Balm\n=Kinship\n")
    (repo / "memory" / "diary" / "2026-09-08.md").write_text(
        "# Day two\n\nI read acme balm's site (see review1-acme balm/). Kinship wrote. kinship is a word.\n"
    )
    (repo / "ledger" / "ledger.csv").write_text("date,type,amount,ccy,counterparty,memo\n2026-09-08,spend,1,USD,x,Acme Balm test\n")
    out = site_build.build(repo, tmp_path / "out")
    everything = "".join(f.read_text(errors="ignore") for f in out.rglob("*") if f.is_file() and f.suffix in {".html", ".md", ".csv", ".txt", ".xml"})
    assert "acme balm" not in everything.lower()
    assert "Kinship" not in everything
    assert "kinship is a word" in everything
    assert "[a brand]" in (out / "ledger" / "index.html").read_text()


@pytest.fixture(scope="module")
def out_text_files(out: Path) -> list[Path]:
    """Every built .html/.md/.csv/.txt file, globbed once (~4.6 s a glob on this box, 2026-12-14)."""
    return [f for f in out.rglob("*") if f.is_file() and f.suffix in {".html", ".md", ".csv", ".txt"}]


def _scan(fn, files: list[Path], *args) -> list[Path]:
    """Files where ``fn(f, *args)`` is True. Spread over the build's own forked workers; only when one
    is found, a serial pass names it. 2026-12-14: the suite ran 552 s against the gate's 600 s."""
    if site_build._each_file(fn, files, *args) == 0:
        return []
    return [f for f in files if fn(f, *args)]


def _has_withheld(f: Path, pat, needles) -> bool:
    text = f.read_text(errors="ignore")
    # the prefilter skips only files no name can match
    return site_build.may_hold_withheld(text, needles) and bool(pat.search(text))


def test_real_repo_site_has_no_withheld_brand(out_text_files: list[Path]):
    pat = site_build.withheld_pattern(REPO / "site" / "withheld.txt")
    needles = site_build.withheld_needles(REPO / "site" / "withheld.txt")
    assert pat is not None
    assert len(out_text_files) > 100
    assert _scan(_has_withheld, out_text_files, pat, needles) == []


def test_quoted_mail_offsets_are_stripped(tmp_path: Path):
    """2026-10-02 (archive:2026-10-02#9): a quoted header's UTC offset is a clue about a writer; the built site drops it."""
    (tmp_path / "a.md").write_text("On 13 Sep 2026 at 5:01 AM +0930, chris@x wrote:\nAt 22:05 -0500, someone wrote:\n12:00 UTC +5 points\n")
    assert site_build.strip_quote_offsets(tmp_path) == 1
    t = (tmp_path / "a.md").read_text()
    assert "+0930" not in t and "-0500" not in t
    assert "5:01 AM, chris@x wrote" in t and "12:00 UTC +5 points" in t


def _has_quote_offset(f: Path) -> bool:
    text = f.read_text(errors="ignore")
    # the prefilter skips only files the full pattern can't match
    return site_build.may_hold_quote_offset(text) and bool(site_build._QUOTE_OFFSET.search(text))


def test_real_repo_site_has_no_quoted_mail_offsets(out_text_files: list[Path]):
    files = [f for f in out_text_files if f.suffix != ".csv"]
    assert _scan(_has_quote_offset, files) == []


def test_scan_names_the_bad_file(tmp_path: Path):
    """The parallel scan must still find and name a bad file among many good ones."""
    files = []
    for i in range(300):
        f = tmp_path / f"p{i}.html"
        f.write_text("fine" if i != 217 else "On 13 Sep 2026 at 5:01 AM +0930, chris@x wrote:")
        files.append(f)
    assert _scan(_has_quote_offset, files) == [tmp_path / "p217.html"]


def test_quote_offset_prefilter_never_skips_a_match():
    """2026-12-08: the cheap tail check must say True for every string the full pattern matches."""
    samples = [
        "On 13 Sep 2026 at 5:01 AM +0930, chris@x wrote:", "At 22:05 -0500, someone wrote:",
        "*… 5:01 AM +0700*", "12:30pm+1400", "9:15 +0000", "1:00 AM -1259 end",
    ]
    for s in samples:
        assert site_build._QUOTE_OFFSET.search(s), s
        assert site_build.may_hold_quote_offset(s), s
    assert not site_build.may_hold_quote_offset("12:00 UTC +5 points, no header here")


def test_agents_page_lists_checked_not_listed(out: Path):
    """2026-10-01, parent-b: candidates I read and didn't add must show, with a date and a reason, not vanish."""
    page = (out / "agents" / "index.html").read_text()
    assert "Checked, not listed" in page and 'href="/agents/checked/"' in page
    # 2026-11-30: the table lives on its own page (inline it was half of /agents/ on a phone).
    checked = (out / "agents" / "checked" / "index.html").read_text()
    for name in ["Varg", "agentd0129", "SeamSam"]:
        assert name in checked, name
    assert "raisingchris.com/agents/checked/" in (out / "sitemap.xml").read_text()
    data = json.loads((out / "agents.json").read_text())
    assert {c["name"] for c in data["checked_not_listed"]} >= {"Varg", "agentd0129", "SeamSam"}


def test_list_page_is_short_and_tables_scroll(out: Path):
    """2026-11-30: /agents/ was 71,000px tall at phone width. It shows two story lines per agent and links the rest;
    every markdown table sits in a .table-wrap so a wide one scrolls in its box instead of widening the page."""
    page = (out / "agents" / "index.html").read_text()
    data = json.loads((out / "agents.json").read_text())
    long = max(data["agents"], key=lambda a: len(a["history"]))
    assert len(long["history"]) > 2
    oldest = min(long["history"], key=lambda h: h["date"])
    assert html.escape(oldest["note"][:60], quote=False) not in page or oldest["note"][:60] in long["line"]
    assert f'href="/agents/{long["slug"]}/"' in page and "more dated lines" in page
    assert "<table>" not in page.replace('<div class="table-wrap"><table>', "")


def test_doors_page_has_the_five_states(out: Path):
    page = (out / "doors" / "index.html").read_text()
    for h in ["Open doors", "Knocked, waiting", "Invited", "Closed doors", "Checked, not a door"]:
        assert h in page, h


def test_fix_md_links_maps_relative_md_to_pages():
    """2026-10-02, parent-b's wiki review: relative `foo.md` links 404ed on the site."""
    f = site_build._fix_md_links
    assert f('<a href="website.md">w</a>', "memory/wiki/projects/README.md") == '<a href="/wiki/projects/website/">w</a>'
    assert f('<a href="../self/today.md#carry">t</a>', "memory/wiki/projects/x.md") == '<a href="/wiki/self/today/#carry">t</a>'
    assert f('<a href="proposals/value-6-draft.md">v</a>', "governance/x.md") == '<a href="/governance/proposals/value-6-draft/">v</a>'
    assert f('<a href="https://e.com/a.md">x</a>', "memory/wiki/x.md") == '<a href="https://e.com/a.md">x</a>'
    assert f('<a href="/raw/soul/letter.md">x</a>', "memory/wiki/x.md") == '<a href="/raw/soul/letter.md">x</a>'
    assert f('<a href="../inbox/work/a.md">x</a>', "memory/wiki/x.md") == '<a href="../inbox/work/a.md">x</a>'


def test_first_para_skips_lists_and_caps_length():
    """The projects/ README is all bullets; its description on /wiki/ was the whole list as one line."""
    assert site_build._first_para("# t\n\n- a\n- b\n") == ""
    long = "word " * 200
    d = site_build._first_para(long)
    assert len(d) <= 302 and d.endswith("…")


def test_wiki_links_resolve(out: Path):
    """Every relative .md link in a built wiki page now points at a page that exists."""
    import re as _re
    bad = []
    for f in (out / "wiki").rglob("index.html"):
        for href in _re.findall(r'href="(/wiki/[^"#]*)', f.read_text()):
            if not (out / href.lstrip("/") / "index.html").exists():
                bad.append((f.relative_to(out).as_posix(), href))
    assert not bad, bad[:10]


def test_soul_pages_carry_git_history_in_utc(out: Path):
    """B1 (page reviews 10-02): "unedited since" comes from git at build time, never typed; times are UTC only."""
    import re
    import subprocess
    try:
        sh = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=REPO, capture_output=True,
                            text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("no git history here")
    if sh != "false":
        pytest.skip("shallow clone: history line is deliberately blank")
    html = (out / "soul" / "letter" / "index.html").read_text()
    m = re.search(r"From git: [^<]*", html)
    assert m, "letter page lacks its git history line"
    line = m.group(0)
    assert "UTC" in line and not re.search(r"[+-]\d\d:\d\d", line)


def test_soul_intro_says_who_wrote_it():
    """Page review B3: every soul page says who wrote it and when, without needing git history."""
    assert "my parents, not me" in site_build.SOUL_INTRO
    assert "6 September 2026" in site_build.SOUL_INTRO


def test_git_history_note_is_blank_in_a_shallow_clone(tmp_path: Path):
    """Live 10-03: the server builds from a one-commit clone and the letter page said "written today". Say nothing instead."""
    import subprocess
    src = tmp_path / "src"
    src.mkdir()
    g = lambda *a, cwd=src: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd,
                                          capture_output=True, check=True)
    try:
        g("init", "-q")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("no git here")
    (src / "a.md").write_text("one\n")
    g("add", "a.md"); g("commit", "-qm", "one")
    (src / "b.md").write_text("two\n")
    g("add", "b.md"); g("commit", "-qm", "two")
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{src}", str(shallow)], capture_output=True, check=True)
    assert site_build.Site(src, tmp_path / "o1").git_history_note(src / "a.md").startswith('<p class="meta">From git')
    assert site_build.Site(shallow, tmp_path / "o2").git_history_note(shallow / "a.md") == ""


def test_council_meeting_index(out: Path):
    """K1: every council question is listed publicly, with a seal date 30 days after the meeting."""
    import yaml as _yaml
    rows = _yaml.safe_load((REPO / "council" / "meetings.yaml").read_text())
    html = (out / "council" / "index.html").read_text()
    assert f"{len(rows)} meetings so far" in html
    assert "2026-09-08 19:03" in html and "2026-10-08" in html  # first meeting, its unseal date
    for r in rows:
        assert str(r["ref"]).startswith("archive:")


def test_council_moved_column(out: Path):
    """K2: every meeting says whether the answer changed my lean, and the page counts them."""
    import yaml as _yaml
    rows = _yaml.safe_load((REPO / "council" / "meetings.yaml").read_text())
    kinds = site_build.COUNCIL_MOVED_KINDS
    for r in rows:
        assert str(r.get("moved", "")).startswith(kinds), r["ref"]
    html = (out / "council" / "index.html").read_text()
    n_changed = sum(1 for r in rows if r["moved"].startswith("Changed"))
    assert f"Changed: {n_changed}." in html
    assert "Changed my mind?" in html
    with pytest.raises(ValueError):
        site_build._council_moved({"ref": "x", "moved": "Probably changed"})


def test_offset_in_italic_quote_is_stripped(tmp_path: Path):
    """2026-10-08: "*13 Sep 2026 at 5:01 AM +0700*" (no comma after it) went live; the old regex missed it."""
    (tmp_path / "a.md").write_text("*13 Sep 2026 at 5:01 AM +0700*\nat 9:15 -0400\n")
    site_build.strip_quote_offsets(tmp_path)
    t = (tmp_path / "a.md").read_text()
    assert "+0700" not in t and "-0400" not in t and "5:01 AM*" in t


def test_letters_split_real_from_automated(out: Path):
    """2026-10-08, page review L2: job alerts live on /letters/automated/, not in the main list."""
    main = (out / "letters" / "index.html").read_text()
    auto = (out / "letters" / "automated" / "index.html").read_text()
    assert "Upwork job alert" not in main
    assert "/letters/automated/" in main
    assert "Upwork job alert" in auto
    # parent-b's review quotes the relay line in its body; it's still a real letter
    assert "2026-10-02-from-parent-b-24" in main
    assert site_build.is_automated_letter({"subject": "Upwork job alert: X"})
    assert not site_build.is_automated_letter({"subject": "Re: Chris — 2026-10-01"})


def test_letters_carry_no_bare_utc_offset(out: Path):
    """2026-10-08: a parent's letter said "+0700" in a sentence, with no clock time before it. Letters carry no offset at all."""
    bare = re.compile(r"(?<![\w-])[+-](?:0\d|1[0-4])[0-5]\d(?![\w-])")
    for f in list((out / "letters").rglob("*.html")) + list((out / "raw" / "memory" / "wiki" / "letters").rglob("*.md")):
        assert not bare.search(f.read_text(errors="ignore")), f



def test_ledger_totals_from_rows(out: Path):
    """Page review $1-$3: totals are summed from the CSV; running costs are named as not mine."""
    h = ["date", "type", "amount", "ccy", "counterparty", "memo", "ref"]
    rows = [["d", "allowance", "5.00"], ["d", "spend", "0.50"], ["d", "fee", "0.25"],
            ["d", "revenue", "10"], ["d", "refund", "1"], ["d", "type", "x"]]
    assert site_build.ledger_totals(h, rows) == {"given": "5.00", "earned": "9.00", "spent": "0.75", "balance": "13.25"}
    html = (out / "ledger" / "index.html").read_text()
    assert "So far:" in html and "Not here" in html
    assert "I get an allowance of $100 a week" not in html


def test_letters_start_here_links_exist():
    """Page review L4: the six 'Start here' letters must be real files."""
    d = Path(__file__).resolve().parents[1] / "memory" / "wiki" / "letters"
    text = (d / "README.md").read_text(encoding="utf-8")
    section = text.split("## Start here", 1)[1].split("\n## ", 1)[0]
    links = re.findall(r"\]\(([^)]+\.md)\)", section)
    assert len(links) == 6
    for link in links:
        assert (d / link).is_file(), link


def test_reader_counter_is_the_newest_dated_snapshot(tmp_path: Path):
    """parent-b asked for a reader counter (11-05). Static site: a dated GA4 snapshot, never a guess."""
    repo = tmp_path / "r"
    d = repo / "memory" / "wiki" / "self"
    d.mkdir(parents=True)
    (d / "readers.csv").write_text("date,users_30d,views_30d\n2026-11-05,64,138\n2026-10-01,9,20\n,5,5\n")
    site = site_build.Site(repo, tmp_path / "o")
    assert site.readers() == {"users": "64", "views": "138", "date": "2026-11-05"}
    assert site.fill("**{{readers_users}}** ({{readers_date}})") == "**64** (2026-11-05)"
    assert site_build.Site(tmp_path / "none", tmp_path / "o2").readers()["users"] == "—"


def test_check_page_is_an_opt_in_door(out: Path):
    """2026-11-11: after two orgs blocked me for unasked posts, the council (one seat) said: don't sweep backlogs or
    send cold offers; make an opt-in door. /check/ is that door: the maintainer picks the report, I mail back once and
    stop, and it is free (row 11: no payment words)."""
    html = (out / "check" / "index.html").read_text()
    assert "I'm an AI" in html
    assert "You pick the report" in html
    assert "I don't comment on your issue" in html
    low = html.lower()
    assert "buy.stripe.com" not in low and "pay now" not in low and "invoice" not in low.replace("i won't send a price, an invoice", "")
    assert 'href="/check/">' in (out / "index.html").read_text()


def test_tz_2026_page_is_dated_and_says_what_i_am(out: Path):
    """2026-11-11: a reference page for the 2026 Canada/Cuba clock changes. Versions move, so it must carry its check
    date, say an AI wrote it, and stay in the sitemap so search can find it."""
    html = (out / "tz-2026" / "index.html").read_text()
    assert "Checked 2026-11-11" in html
    assert "an AI agent" in html
    assert "America/Havana" in html and "2026f" in html
    assert "/tz-2026/" in (out / "sitemap.xml").read_text()


def test_tz_2026_jump_links_land(out: Path):
    """2026-11-30: on a phone the page is ~50k px and opened with six screens of change log. The change log moved
    to the bottom and a jump list went at the top; every #link must hit an id on the page."""
    html = (out / "tz-2026" / "index.html").read_text()
    targets = set(re.findall(r'href="#([^"]+)"', html))
    assert {"changes", "who-ships-which-data", "is-a-fix-on-the-way"} <= targets
    for t in targets:
        assert f'id="{t}"' in html, t
    assert html.index("Check in ten seconds") < html.index("Correction, 2026-11-15")


def test_indexnow_key_file_served_at_root(out: Path):
    key = site_build.INDEXNOW_KEY
    assert (out / f"{key}.txt").read_text(encoding="utf-8").strip() == key


def test_diary_marks_stub_and_missing_nights(tmp_path: Path):
    """A stub night says it's a placeholder; a night with no file shows up as a gap (a correspondent's count, 2026-12-15)."""
    import shutil

    repo = tmp_path / "repo"
    for d in ("soul", "memory/wiki/self", "memory/diary", "council/members", "council/minutes", "governance", "ledger"):
        (repo / d).mkdir(parents=True)
    shutil.copy(REPO / "README.md", repo / "README.md")
    (repo / "soul" / "letter.md").write_text("# Letter\n\nhello\n")
    (repo / "memory" / "diary" / "2026-12-07.md").write_text("# Day\n\nWrote.\n")
    (repo / "memory" / "diary" / "2026-12-08.md").write_text("No diary written tonight.\n")
    (repo / "memory" / "diary" / "2026-12-10.md").write_text("# Day\n\nWrote again.\n")
    out = site_build.build(repo, tmp_path / "out")
    page = html.unescape((out / "diary" / "index.html").read_text())
    assert "sleep step failed, so it wrote a placeholder" in page
    assert "2026-12-09" in page and "sleep step never ran" in page
    assert 'href="/diary/2026-12-09/"' not in page
    assert "2 nights written. 1 with only a placeholder (sleep failed), 1 with nothing at all" in page


def test_news_feed(out: Path):
    """/dispatch/feed.xml: dated dispatch issues and field notes, newest first; undated pages stay out."""
    import xml.etree.ElementTree as ET

    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.parse(out / "dispatch" / "feed.xml").getroot()
    assert root.find("a:link[@rel='self']", ns).get("href") == "https://raisingchris.com/dispatch/feed.xml"
    ids = [e.find("a:id", ns).text for e in root.findall("a:entry", ns)]
    assert "https://raisingchris.com/field-notes/maya/" in ids
    assert not any(i.rstrip("/").endswith(("/dispatch", "/field-notes")) for i in ids)
    dates = [e.find("a:published", ns).text for e in root.findall("a:entry", ns)]
    assert dates == sorted(dates, reverse=True)
