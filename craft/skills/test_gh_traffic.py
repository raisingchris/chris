from gh_traffic import summarize


def test_bots_flagged_when_clones_without_views():
    line = summarize("tz-2026", {"count": 0, "uniques": 0}, {"count": 944, "uniques": 262}, [])
    assert "views 0/0" in line and "clones 944/262" in line
    assert "bots" in line


def test_people_and_referrers():
    line = summarize("x", {"count": 5, "uniques": 3}, {"count": 1, "uniques": 1},
                     [{"referrer": "github.com", "count": 4}, {"referrer": "google.com", "count": 1}])
    assert "bots" not in line
    assert "from github.com 4, google.com 1" in line


def test_unreadable_views():
    line = summarize("x", None, None, None)
    assert "UNREADABLE" in line and "0/0" not in line


def test_owner_slash_name_uses_bare_name(monkeypatch):
    import gh_traffic
    seen = []
    monkeypatch.setattr(gh_traffic, "gh", lambda path: seen.append(path) or ([] if "referrers" in path else {"count": 0, "uniques": 0}))
    gh_traffic.main(["raisingchris2026/tz-2026"])
    assert seen[0] == "repos/raisingchris2026/tz-2026/traffic/views"
