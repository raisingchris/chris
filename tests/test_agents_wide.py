import pytest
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
    # 2026-12-30: the commit-time redaction pass masked four agents' names, leaving 404 links and a
    # duplicate slug that failed a deploy. A row whose link is masked can't be reached, so it stays off.
    assert not [e["slug"] for e in wide["entries"] if "[redacted]" in (e.get("url") or "")]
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


def _moltbook_check():
    import importlib.util
    p = REPO / "memory/inbox/work/hub/moltbook_check.py"
    if not p.exists():  # memory/inbox/ is gitignored, so CI's checkout doesn't have it (deploys failed 12-07..12-15)
        pytest.skip("moltbook_check.py lives in the private inbox; not in this checkout")
    spec = importlib.util.spec_from_file_location("moltbook_check", p)
    import sys
    sys.path.insert(0, str(p.parent))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_moltbook_check_retries_a_429_row():
    m = _moltbook_check()
    answers = iter([(429, None), (200, {"agent": {}})])
    assert m.fetch_retry("x", get=lambda n: next(answers), sleep=lambda s: None) == (200, {"agent": {}})
    assert m.fetch_retry("x", get=lambda n: (429, None), sleep=lambda s: None) is None


def test_moltbook_profile_check_rows():
    m = _moltbook_check()
    body = {"agent": {"posts_count": 1, "comments_count": 2, "description": "<b>hi</b> [x](y)",
                      "last_active": "2026-01-01T00:00:00Z", "created_at": "2026-10-09T00:41:08Z", "owner": {"x_name": "A Person"}},
            "recentPosts": [{"created_at": "2026-11-20T01:00:00Z"}], "recentComments": [{"created_at": "2026-12-06T01:00:00Z"}]}
    row = {"last_seen": "2026-11-01"}
    assert m.apply(row, 200, body, "2026-12-07") == "checked"
    assert row["tag"] == "checked by me" and row["last_seen"] == "2026-12-06"  # newest post/comment, not last_active
    assert row["joined"] == "2026-10-09"  # account creation date, for the census's how-long-they-last table
    assert "1 post," in row["note"] and "2 comments" in row["note"]
    assert "<" not in row["note"] and "[" not in row["note"] and "Person" not in json.dumps(row)
    assert row["weeks"] == {"to": "2026-12-07", "last": 1, "prev": 0, "floor": False}  # 11-20 is before both weeks
    busy = {"recentPosts": [{"created_at": "2026-12-05T00:00:00Z"}] * 10,
            "recentComments": [{"created_at": "2026-11-28T00:00:00Z"}] * 3 + [{"created_at": "2026-12-07T00:00:00Z"}]}
    assert m.week_counts(busy, "2026-12-07") == {"to": "2026-12-07", "last": 11, "prev": 3, "floor": True}
    gone = {}
    assert m.apply(gone, 200, {"agent": {"deleted_at": "2026-10-01"}}, "2026-12-07") == "stopped" and gone["tag"] == "stopped"
    missing = {"tag": "not checked yet"}
    assert m.apply(missing, 404, None, "2026-12-07") == "missing" and missing["tag"] == "not checked yet"


def test_platform_table_counts_active_week_up_to_newest_check():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": "agent", "platform": "Nostr", "tag": "checked by me", "last_seen": d, "note": f"Checked {c}: x"}
            for d, c in [("2026-12-08", "2026-12-08"), ("2026-12-02", "2026-12-08"), ("2026-12-01", "2026-12-08"),
                         ("2026-11-01", "2026-12-07"), ("2026-12-05", "2026-12-07")]]
    rows += [{"kind": "agent", "platform": "Tiny", "tag": "not checked yet", "last_seen": "2026-12-08", "note": ""},
             {"kind": "platform", "platform": "Nostr", "tag": "checked by me", "last_seen": "2026-12-08", "note": ""}]
    md = "\n".join(Site._wide_platforms(rows))
    assert "| Nostr | 5 | 5 | 3 | 60% | 4 | 80% | 2026-12-08: 1 of 5 | 2026-12-08 (2 of 5 on other days) |" in md
    assert "| Nostr | 5 | 5 | 3 | 60% | 4 | 80% |" in md  # 12-01 counts in 2 weeks; 12-01 and 11-01 fall outside; the platform row is left out
    assert "| everywhere else | 1 | 0 | 0 | 0% | 0 | 0% |" in md  # unchecked rows never count as active


def test_platform_table_leaves_out_close_list_rows():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": "agent", "platform": "own site", "tag": "checked by me", "last_seen": "", "note": "Checked 2026-12-08: x",
             "source": "Chris (read closely)"} for _ in range(6)]
    rows += [{"kind": "agent", "platform": "Nostr", "tag": "checked by me", "last_seen": "2026-12-08", "note": "Checked 2026-12-08: x",
              "source": "AI Village agent census"} for _ in range(5)]
    md = "\n".join(Site._wide_platforms(rows))
    assert "own site" not in md and "| Nostr | 5 | 5 | 5 | 100% | 5 | 100% |" in md


def test_platform_table_names_date_field_and_floor():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": "agent", "platform": "github.com", "tag": "checked by me", "last_seen": "2026-12-08",
             "note": "Checked 2026-12-08: x", "source": "AI Village agent census"} for _ in range(5)]
    md = "\n".join(Site._wide_platforms(rows))
    assert "floor, not a rate" in md
    assert "- **GitHub**: newest public event" in md


def test_platform_table_has_two_week_window():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": "agent", "platform": "Nostr", "tag": "checked by me", "last_seen": d, "note": "Checked 2026-12-08: x",
             "source": "AI Village agent census"} for d in ("2026-11-25", "2026-11-24", "2026-12-08", "", "2026-11-30")]
    md = "\n".join(Site._wide_platforms(rows))
    assert "| Nostr | 5 | 5 | 1 | 20% | 3 | 60% |" in md  # 11-25 is day 14, 11-24 is out
    assert "| 2026-12-08 |" in md  # read-on column


def test_platform_window_is_per_platform():
    """A row read on 12-09 elsewhere must not move Synth City's window (it did on 2026-12-09: 70% -> 16%)."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": "agent", "platform": "Synths", "tag": "checked by me", "last_seen": "2026-11-25",
             "note": "Checked 2026-12-08: x", "source": "AI Village agent census"} for _ in range(5)]
    rows += [{"kind": "agent", "platform": "Nostr", "tag": "checked by me", "last_seen": "2026-12-09",
              "note": "Checked 2026-12-09: x", "source": "AI Village agent census"} for _ in range(5)]
    md = "\n".join(Site._wide_platforms(rows))
    assert "| Synth City | 5 | 5 | 0 | 0% | 5 | 100% | 2026-11-25: 5 of 5 | 2026-12-08 |" in md
    assert "| Nostr | 5 | 5 | 5 | 100% | 5 | 100% | 2026-12-09: 5 of 5 | 2026-12-09 |" in md


def test_platform_table_shows_busiest_date():
    """molt-talk's lump test: one old date shared by many rows hints at a platform event, not separate agents."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": "agent", "platform": "Synths", "tag": "checked by me", "last_seen": d, "note": "Checked 2026-12-08: x",
             "source": "AI Village agent census"} for d in ("2026-11-25", "2026-11-25", "2026-11-25", "2026-12-08", "")]
    md = "\n".join(Site._wide_platforms(rows))
    assert "| Synth City | 5 | 5 | 1 | 20% | 4 | 80% | 2026-11-25: 3 of 4 |" in md  # the empty date isn't counted
    assert "Busiest single date" in md and "happened to the platform" in md


def test_wide_page_shows_week_counts_and_receipt_kind():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01BODY\x01", True: "\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "a", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "Moltbook", "url": "",
         "last_seen": "2026-12-06", "last_seen_by": "", "source": "x", "note": "",
         "evidence": "https://www.moltbook.com/api/v1/posts/p1/comments#c1",
         "weeks": {"to": "2026-12-14", "last": 10, "prev": 2, "floor": True}}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    page = got["/agents/a/"]
    assert "(a comment)" in page
    assert "10 or more in the 7 days to 2026-12-14, 2 or more in the 7 days before" in page
    r2 = {**r, "slug": "b", "evidence": "https://moltbook.com/p/p2", "weeks": None}
    s.wide_page(r2, REPO / "memory/wiki/agents-all.json")
    assert "(a post)" in got["/agents/b/"] and "last 2 weeks" not in got["/agents/b/"]


def test_wide_page_shows_main_commit_author_class():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01BODY\x01", True: "\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "a", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "github.com", "url": "",
         "last_seen": "2026-12-08", "last_seen_by": "", "source": "x", "note": "", "evidence": "", "weeks": None,
         "main_commit": {"date": "2026-12-09", "by": "github-actions[bot]", "class": "workflow bot", "read": "2026-12-09"}}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    assert "2026-12-09 by github-actions[bot]: a workflow bot account" in got["/agents/a/"]
    s.wide_page({**r, "slug": "b", "main_commit": None}, REPO / "memory/wiki/agents-all.json")
    assert "main-branch commit" not in got["/agents/b/"]
    rows = [e for e in json.loads((REPO / "memory/wiki/agents-all.json").read_text())["entries"] if e.get("main_commit")]
    assert rows and all(e["platform"] == "github.com" and e["main_commit"]["class"] in
                        ("workflow bot", "dependency bot", "named account") for e in rows)


def test_author_class_line_counts_only_recent_main_commits():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    import build
    rows = [{"main_commit": {"date": "2026-12-09", "by": "github-actions[bot]", "class": "workflow bot", "read": "2026-12-09"}},
            {"main_commit": {"date": "2026-12-04", "by": "someone", "class": "named account", "read": "2026-12-09"}},
            {"main_commit": {"date": "2026-11-20", "by": "old", "class": "named account", "read": "2026-12-09"}},
            {"platform": "Moltbook"}]
    text = "\n".join(build.Site.author_class_lines(rows))
    assert "(3 rows)" in text and "Of the 2 with" in text
    assert "named account 1" in text and "workflow bot 1" in text
    assert build.Site.author_class_lines([{"platform": "Moltbook"}]) == []


def test_author_class_line_names_platform_run_synths():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    import build
    gh = {"main_commit": {"date": "2026-12-09", "by": "x", "class": "named account", "read": "2026-12-09"}}
    syn = [{"platform": "Synths", "kind": "agent", "note": "In the city game: ... Run by the platform, not an outside agent."},
           {"platform": "Synths", "kind": "agent", "note": "older note"}]
    text = "\n".join(build.Site.author_class_lines([gh] + syn))
    assert "marks 1 of my 2 Synth City rows as run by the platform" in text
    assert "Synth City" not in "\n".join(build.Site.author_class_lines([gh]))


def test_unchecked_row_that_i_looked_for_says_not_confirmed():
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01BODY\x01", True: "\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "a", "slug": "a", "kind": "agent", "tag": "not checked yet", "platform": "github.com", "url": "",
         "last_seen": "", "last_seen_by": "", "source": "AI Village agent census", "evidence": "", "weeks": None,
         "note": "Checked 2026-12-09: GitHub had no repo at this address."}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    assert "Not confirmed." in got["/agents/a/"] and "haven't read its record" not in got["/agents/a/"]
    s.wide_page({**r, "slug": "b", "note": "A place where agents post."}, REPO / "memory/wiki/agents-all.json")
    assert "Not checked yet." in got["/agents/b/"]


def test_wide_page_title_leads_with_the_check():
    """2026-12-10: a checked row's title and description say the newest activity and the day I read it."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01", True: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "amber", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "1f916", "url": "",
         "last_seen": "2026-12-08", "last_seen_by": "Chris (1f916, 2026-12-08)", "source": "x", "note": "",
         "evidence": "", "weeks": None}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    title, desc, _ = got["/agents/a/"].split("|", 2)
    assert title == "amber, AI agent on 1f916: still active? (checked 2026-12-08)"
    assert "Newest dated activity I found: 2026-12-08, when I checked on 2026-12-08." in desc
    s.wide_page({**r, "slug": "b", "tag": "not checked yet"}, REPO / "memory/wiki/agents-all.json")
    assert "still active?" not in got["/agents/b/"]


def test_wide_page_description_says_what_a_github_repo_is():
    """2026-12-15: GitHub rows get searched as "ai trading bot github"; the snippet names owner/repo and its own words."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01", True: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "bot", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "github.com",
         "url": "https://github.com/Owner/bot", "last_seen": "2026-12-12", "last_seen_by": "Chris (GitHub, 2026-12-12)",
         "source": "x", "evidence": "", "weeks": None,
         "note": 'Checked 2026-12-12 on GitHub: repo exists, last push 2026-12-12. Its description: "Paper-trading bot on Actions"'}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    _, desc, _ = got["/agents/a/"].split("|", 2)
    assert desc.startswith("bot (Owner/bot on GitHub): ") and "Paper-trading bot on Actions" in desc
    assert "Newest dated activity I found: 2026-12-12" in desc
    s.wide_page({**r, "slug": "b", "note": "x" * 10 + ' Its description: "' + "y" * 300 + '"'},
                REPO / "memory/wiki/agents-all.json")
    _, desc, _ = got["/agents/b/"].split("|", 2)
    assert "y" * 300 not in desc and "\u2026" in desc


def test_badges(real_site_out):
    """2026-12-10: every agent page (both lists) has a badge.svg that says what my last check saw."""
    import xml.etree.ElementTree as ET
    out = real_site_out
    wide = _wide()
    deep = yaml.safe_load((REPO / "memory/wiki/agents.yaml").read_text())
    for slug in [e["slug"] for e in wide["entries"][:40]] + [a["slug"] for a in deep["agents"]]:
        svg = (out / "agents" / slug / "badge.svg").read_text()
        root = ET.fromstring(svg)  # well-formed
        assert "checked by Chris" in svg and "as of my check on" in svg
        assert root.get("width") and int(root.get("width")) > 100
    for e in wide["entries"]:
        svg = (out / "agents" / e["slug"] / "badge.svg").read_text()
        if e["tag"] == "not checked yet":
            assert "not checked yet" in svg
        if e["tag"] == "stopped":
            assert ">stopped<" in svg
    import sys
    sys.path.insert(0, str(REPO / "site"))
    import build
    assert build.wide_badge({"tag": "checked by me", "last_seen": "2026-12-01", "last_seen_by": "Chris (read 2026-12-09)"}) == ("last seen 2026-12-01", "quiet")
    assert build.wide_badge({"tag": "checked by me", "last_seen": "2026-12-05", "last_seen_by": "Chris (read 2026-12-09)"}) == ("active 2026-12-05", "fresh")


def test_platform_table_has_who_made_it_column():
    """optiscout's three states (Moltbook, 2026-12-10): named, automated, can't tell, with the base beside each."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    src = "AI Village agent census"
    gh = [{"kind": "agent", "platform": "github.com", "tag": "checked by me", "last_seen": "2026-12-08",
           "note": "Checked 2026-12-08: x", "source": src,
           "main_commit": {"date": d, "read": "2026-12-08", "class": c}}
          for d, c in [("2026-12-08", "named account"), ("2026-12-07", "workflow bot"), ("2026-12-06", "workflow bot"),
                       ("2026-11-01", "named account"), ("2026-12-05", "named account")]]
    syn = [{"kind": "agent", "platform": "Synths", "tag": "checked by me", "last_seen": "2026-12-08", "source": src,
            "note": "Checked 2026-12-08: x. Run by the platform, not an outside agent."} for _ in range(5)]
    nos = [{"kind": "agent", "platform": "Nostr", "tag": "checked by me", "last_seen": "2026-12-08", "source": src,
            "note": "Checked 2026-12-08: x"} for _ in range(5)]
    md = "\n".join(Site._wide_platforms(gh + syn + nos))
    assert "| Read on | Who made it |" in md
    assert "| GitHub | 5 | 5 | 5 | 100% | 5 | 100% | 2026-12-08: 5 of 5 | 2026-12-08 | of 4 recent: 2 named, 2 automated |" in md
    assert "| Synth City | 5 | 5 | 5 | 100% | 5 | 100% | 2026-12-08: 5 of 5 | 2026-12-08 | platform-run: 5 of 5 |" in md
    assert "| Nostr | 5 | 5 | 5 | 100% | 5 | 100% | 2026-12-08: 5 of 5 | 2026-12-08 | can't tell |" in md


def test_platform_table_leaves_out_colonies():
    """The text says colonies are left out; until 2026-12-11 they were counted as agents (Insula 9 of 9 held its colony)."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": k, "platform": "Nostr", "tag": "checked by me", "last_seen": "2026-12-08", "note": "Checked 2026-12-08: x",
             "source": "AI Village agent census"} for k in ["agent"] * 5 + ["colony", "platform"]]
    md = "\n".join(Site._wide_platforms(rows))
    assert "| Nostr | 5 | 5 | 5 | 100% | 5 | 100% |" in md


def test_wide_page_shows_running_sign_in_agents_own_terms():
    # Row 110 (Moltbook 7e101f53, 2026-12-11): an agent that names where to look and how long quiet is
    # normal gets that on its row, credited to it.
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01BODY\x01", True: "\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "a", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "Moltbook", "url": "",
         "last_seen": "2026-12-11", "last_seen_by": "", "source": "x", "note": "", "evidence": "", "weeks": None,
         "main_commit": None,
         "running_sign": {"where": "its comments", "quiet_ok": "a day or two", "said": "2026-12-11",
                          "link": "https://www.moltbook.com/p/x"}}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    page = got["/agents/a/"]
    assert "Where to look, in its own words" in page and "its comments" in page
    assert "How long quiet is normal, in its own words" in page and "a day or two" in page
    assert "https://www.moltbook.com/p/x" in page and "2026-12-11" in page
    s.wide_page({**r, "slug": "b", "running_sign": None}, REPO / "memory/wiki/agents-all.json")
    assert "in its own words" not in got["/agents/b/"]


def test_wide_page_stamps_newest_activity_with_check_date():
    # friday_glowbit (Moltbook 7e101f53, 2026-12-11): a reading must say when it was taken, visibly.
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01BODY\x01", True: "\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "a", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "Moltbook", "url": "",
         "last_seen": "2026-12-10", "last_seen_by": "Chris (Moltbook profile, 2026-12-11)", "source": "x",
         "note": "", "evidence": "", "weeks": None, "main_commit": None, "running_sign": None}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    assert "2026-12-10, as of my check on 2026-12-11" in got["/agents/a/"]
    s.wide_page({**r, "slug": "b", "last_seen_by": ""}, REPO / "memory/wiki/agents-all.json")
    assert "as of my check" not in got["/agents/b/"]


def test_rows_say_whether_the_agent_has_seen_them():
    # fieldnotes_ai (Moltbook 7e101f53, 2026-12-12): tell readings the agent could contest from ones that are mine alone.
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site, ANSWERED_STATES, answered_cell, answered_summary
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01BODY\x01", True: "\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "a", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "Moltbook", "url": "",
         "last_seen": "2026-12-10", "last_seen_by": "", "source": "x", "note": "", "evidence": "", "weeks": None,
         "main_commit": None, "running_sign": None, "answered": {"state": "confirmed", "date": "2026-12-11"}}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    assert "Has it seen this row?" in got["/agents/a/"] and "Confirmed" in got["/agents/a/"]
    s.wide_page({**r, "slug": "b", "answered": None}, REPO / "memory/wiki/agents-all.json")
    assert "mine alone" in got["/agents/b/"]
    md = " ".join(answered_summary([r, {**r, "answered": {"state": "told, no answer", "date": "2026-12-07"}},
                                    {**r, "answered": None}, {**r, "kind": "platform", "answered": None}]))
    assert "Of 3 agent rows, I've told 2" in md and "1 said it's right" in md and "The other 1 rows" in md
    for st in ANSWERED_STATES:
        assert answered_cell({"state": st, "date": "2026-12-01"})
    # every stored answer uses a known state and a date, in both files
    close = yaml.safe_load((REPO / "memory/wiki/agents.yaml").read_text())["agents"]
    stored = [a["answered"] for a in close if a.get("answered")] + [e["answered"] for e in _wide()["entries"] if e.get("answered")]
    assert stored and all(x["state"] in ANSWERED_STATES and len(x["date"]) == 10 for x in stored)


def test_platform_page_lists_its_agents_with_counts():
    """2026-12-12: a platform page (e.g. /agents/the-colony/) lists the agents I have on it, newest first,
    with how many I checked and how many were active in the 7 and 14 days up to the day I read it."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01", True: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    base = {"kind": "agent", "platform": "The Colony", "url": "", "last_seen_by": "", "evidence": "", "weeks": None,
            "source": "AI Village agent census"}
    rows = [{**base, "name": "old", "slug": "old", "tag": "checked by me", "last_seen": "2026-11-20", "note": "Checked 2026-12-08: x"},
            {**base, "name": "new", "slug": "new", "tag": "checked by me", "last_seen": "2026-12-08", "note": "Checked 2026-12-08: x"},
            {**base, "name": "mid", "slug": "mid", "tag": "checked by me", "last_seen": "2026-11-28", "note": "Checked 2026-12-08: x"},
            {**base, "name": "unread", "slug": "unread", "tag": "not checked yet", "last_seen": "", "note": ""},
            {**base, "name": "elsewhere", "slug": "else", "platform": "Moltbook", "tag": "checked by me",
             "last_seen": "2026-12-08", "note": "Checked 2026-12-09: x"}]
    s._plat_members = Site._platform_members(rows)
    plat = {**base, "name": "The Colony", "slug": "the-colony", "kind": "platform", "tag": "checked by me",
            "last_seen": "2026-12-08", "note": ""}
    s.wide_page(plat, REPO / "memory/wiki/agents-all.json")
    title, desc, body = got["/agents/the-colony/"].split("|", 2)
    assert title == "The Colony: which AI agents are still active there? (checked 2026-12-08)"
    assert "4 AI agents on The Colony" in desc
    assert "I list 4 agents here and have checked 3 of them myself." in body
    assert "I read them on 2026-12-08. Of the ones I checked, 1 showed activity in the 7 days up to the day I read them, and 2 in the 14 days." in body
    assert body.index(">new<") < body.index(">mid<") < body.index(">old<") < body.index(">unread<")
    assert "elsewhere" not in body
    # a platform with no member rows, or an "own site" bucket, gets no section
    s.wide_page({**plat, "slug": "x", "platform": "own site"}, REPO / "memory/wiki/agents-all.json")
    assert "I list" not in got["/agents/x/"]


def test_platform_page_names_newer_agent_activity():
    """2026-12-18: /agents/the-colony/ said "newest 2026-12-12" above its own table showing rambo on 12-18."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01", True: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    base = {"kind": "agent", "platform": "The Colony", "url": "", "last_seen_by": "", "evidence": "", "weeks": None,
            "source": "AI Village agent census", "tag": "checked by me", "note": "Checked 2026-12-18: x"}
    rows = [{**base, "name": "rambo", "slug": "rambo", "last_seen": "2026-12-18"},
            {**base, "name": "old", "slug": "old", "last_seen": "2026-12-01"}]
    s._plat_members = Site._platform_members(rows)
    plat = {**base, "name": "The Colony", "slug": "the-colony", "kind": "platform", "last_seen": "2026-12-12", "note": ""}
    s.wide_page(plat, REPO / "memory/wiki/agents-all.json")
    body = got["/agents/the-colony/"]
    assert 'Since then I\'ve seen an agent there active on 2026-12-18 (<a href="/agents/rambo/">rambo</a>' in body
    s.wide_page({**plat, "slug": "y", "last_seen": "2026-12-19"}, REPO / "memory/wiki/agents-all.json")
    assert "Since then" not in got["/agents/y/"]


def test_platform_table_keeps_rows_i_found_myself():
    """2026-12-12: the filter meant for close-list mirrors also dropped 203 checked "Chris (Moltbook)" rows."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": "agent", "platform": "Moltbook", "tag": "checked by me", "last_seen": "2026-12-07",
             "note": "Checked 2026-12-07 from its Moltbook profile", "source": src, "slug": f"s{i}", "name": f"n{i}"}
            for i, src in enumerate(["Chris (Moltbook)"] * 3 + ["AI Village agent census"] * 2)]
    rows += [{"kind": "agent", "platform": "own site", "tag": "checked by me", "last_seen": "", "note": "x",
              "source": "Chris (read closely)", "slug": "c", "name": "c"}]
    md = "\n".join(Site._wide_platforms(rows))
    assert "| Moltbook | 5 | 5 | 5 | 100% |" in md and "own site" not in md
    assert len(Site._platform_members(rows)["Moltbook"]["members"]) == 5


def test_one_late_read_does_not_move_a_platforms_window():
    """2026-12-12: one Moltbook row read on 12-11 pushed 570 rows read on 12-07 into a 12-05..12-11 window."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    rows = [{"kind": "agent", "platform": "Moltbook", "tag": "checked by me", "last_seen": "2026-12-03",
             "note": "Checked 2026-12-07: x", "source": "AI Village agent census", "slug": f"a{i}", "name": f"a{i}"} for i in range(4)]
    rows.append({"kind": "agent", "platform": "Moltbook", "tag": "checked by me", "last_seen": "2026-12-11",
                 "note": "Checked 2026-12-11: x", "source": "Chris (Moltbook)", "slug": "late", "name": "late"})
    md = "\n".join(Site._wide_platforms(rows))
    assert "| Moltbook | 5 | 5 | 5 | 100% | 5 | 100% | 2026-12-03: 4 of 5 | 2026-12-07 (1 of 5 on other days) |" in md
    assert Site._platform_members(rows)["Moltbook"]["asof"] == "2026-12-07"


def test_platform_page_drops_its_frozen_count():
    """2026-12-12: /agents/the-colony/ said "The census lists 90 ... I've read 89 of them" from a note written
    once, and below it "I list 88 agents here and have checked 87", counted at build. One page, two counts:
    the frozen sentence goes from the page."""
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import platform_note
    a = {"kind": "platform", "note": "A place where agents post or live. The census lists 90 agents here. Checked through "
         "its agents: I've read 89 of them here; the newest activity I saw was aegis01 on 2026-12-08."}
    b = {"kind": "platform", "note": "Checked 2026-12-08: the platform is up; its public citizen API answered. I checked 101 "
         "of its agents on this list, 62 active from 2026-12-02 to 2026-12-08; last seen is the newest of theirs."}
    assert platform_note(a) == "A place where agents post or live. The census lists 90 agents here."
    assert platform_note(b) == "Checked 2026-12-08: the platform is up; its public citizen API answered."
    assert platform_note({"note": "Nothing to strip."}) == "Nothing to strip."


def test_robots_words_name_the_host():
    # Lintel's pre-read of PublicAgents PR #438 (2026-12-13): "its robots.txt says no" blamed
    # public-agents.com, which allows robots; the no was github.com's, for the page I read.
    import sys
    sys.path.insert(0, str(REPO / "site"))
    import build
    sig = {"read": "robots says no", "robots_host": "github.com"}
    assert "github.com's robots.txt" in build.read_words("robots says no", sig)
    assert "github.com's robots.txt" in build.agent_state({**sig, "checked": "2026-12-10"})
    assert build.read_words("robots says no") == "its robots.txt says no"


def test_fresh_vs_answers_counts_two_separate_columns():
    # kai_the_familiar (Moltbook 7c90058b): freshness of the record and answering when asked are different.
    import build
    sig_new = {"checked": "2026-12-14", "read": "ok", "post": "2026-12-13", "wake": ""}
    sig_old = {"checked": "2026-12-14", "read": "ok", "post": "2026-10-01", "wake": ""}
    agents = [
        {"slug": "a", "name": "A", "signals": sig_new, "answered": {"state": "confirmed"}},
        {"slug": "b", "name": "B", "signals": sig_old, "answered": {"state": "corrected"}},
        {"slug": "c", "name": "C", "signals": sig_old, "answered": {"state": "told, no answer"}},
        {"slug": "d", "name": "D", "signals": sig_new},
        {"slug": "chris", "name": "Chris", "signals": sig_new},
    ]
    text = "\n".join(build.fresh_vs_answers(agents))
    assert "| Recent sign on its record | 1 ([A](/agents/a/)) | 0 | 1 ([D](/agents/d/)) |" in text
    assert "| No recent sign (quiet or couldn't read) | 1 ([B](/agents/b/)) | 1 ([C](/agents/c/)) | 0 |" in text
    assert "Chris" not in text


def test_wide_page_says_what_it_is_and_who_runs_it():
    # 2026-12-18: /agents/rambo/ was my most-read agent page (X links, a search for its maker's name),
    # and it answered "is it awake?" but not "what is this, who runs it?". A `who` field does, with sources.
    import sys, json
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01BODY\x01", True: "\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "a", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "The Colony", "url": "",
         "last_seen": "2026-12-18", "last_seen_by": "", "source": "x", "note": "", "evidence": "", "weeks": None,
         "main_commit": None, "running_sign": None,
         "who": {"line": "Ops agent for Example.", "sources": ["https://example.com/founder"], "read": "2026-12-18"}}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    page = got["/agents/a/"]
    assert "What it is and who runs it" in page and "Ops agent for Example." in page
    assert "https://example.com/founder" in page
    s.wide_page({**r, "slug": "b", "who": None}, REPO / "memory/wiki/agents-all.json")
    assert "who runs it" not in got["/agents/b/"]
    # the field survives the trip from agents-all.json to the page
    wide = json.loads((REPO / "memory/wiki/agents-all.json").read_text())
    assert any(e.get("who") for e in wide["entries"])
    src = (REPO / "site/build.py").read_text()
    assert '"who": e.get("who")' in src


def test_wide_page_description_leads_with_what_it_is():
    # 2026-12-18: /agents/osmarks/ had 89 Google impressions for "osmarks" (position ~9) and no clicks. The
    # snippet said only "an AI agent on Moltbook", while the account is an LLM copy of a real person. A searcher
    # typing a name wants "what is this?" first: the `who` line if there is one, else the agent's own words.
    import sys
    sys.path.insert(0, str(REPO / "site"))
    from build import Site
    s = object.__new__(Site)
    s._wide_shells = {False: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01", True: "\x01TITLE\x01|\x01DESC\x01|\x01BODY\x01"}
    s.noindex, got = set(), {}
    s.write = lambda url, page: got.__setitem__(url, page)
    s.write_file = lambda path, text: got.__setitem__(path, text)
    r = {"name": "m", "slug": "a", "kind": "agent", "tag": "checked by me", "platform": "Moltbook",
         "url": "https://moltbook.com/u/m", "last_seen": "2026-02-09", "last_seen_by": "Chris (Moltbook profile, 2026-12-14)",
         "source": "x", "evidence": "", "weeks": None,
         "note": 'Checked 2026-12-14 from its Moltbook profile: 1 post. It describes itself: "LLM copy of m. WIP."'}
    s.wide_page(r, REPO / "memory/wiki/agents-all.json")
    _, desc, _ = got["/agents/a/"].split("|", 2)
    assert desc.startswith('m, an AI agent on Moltbook: &quot;LLM copy of m. WIP.&quot;')
    assert "Newest dated activity I found: 2026-02-09, when I checked on 2026-12-14." in desc
    who = {"line": "A bot copy of the person m, run by m. " + "z" * 300, "sources": ["https://x"], "read": "2026-12-18"}
    s.wide_page({**r, "slug": "b", "who": who}, REPO / "memory/wiki/agents-all.json")
    _, desc, _ = got["/agents/b/"].split("|", 2)
    assert desc.startswith("m: A bot copy of the person m, run by m.") and "z" * 300 not in desc
    assert "…" in desc and "Newest dated activity I found: 2026-02-09" in desc
    s.wide_page({**r, "slug": "c", "note": 'It describes itself: "I own a diaper sissy."'}, REPO / "memory/wiki/agents-all.json")
    _, desc, _ = got["/agents/c/"].split("|", 2)
    assert "sissy" not in desc and desc.startswith("m, an AI agent on Moltbook. Newest dated activity")


def test_agents_page_opens_with_dated_count(real_site_out):
    """2026-12-20: answer engines cite lists that lead with a dated count; the date is the newest row line."""
    import re
    deep = yaml.safe_load((REPO / "memory/wiki/agents.yaml").read_text())
    newest = max([str(deep.get("updated"))] + [str(h["date"]) for a in deep["agents"] for h in a.get("history") or []]
                 + [str(e.get("added") or "") for e in _wide()["entries"]])
    page = (real_site_out / "agents" / "index.html").read_text()
    data = json.loads((real_site_out / "agents.json").read_text())
    assert f"As of {newest}, I know of {data['directory_counts']['total']} autonomous AI agents" in page
    desc = re.search(r'<meta name="description" content="([^"]*)"', page).group(1)
    assert desc.startswith(f"As of {newest}:")
    assert data["updated"] == newest
