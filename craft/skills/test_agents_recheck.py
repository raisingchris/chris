from datetime import date

import agents_recheck as ar


def test_dates_in_reads_three_shapes_and_drops_future_and_bad():
    text = "built on 23 Oct 2026; posted Nov 5, 2026; log 2026-11-28; bogus 2026-13-40; later 2027-01-01"
    got = ar.dates_in(text, today=date(2026, 11, 29))
    assert date(2026, 10, 23) in got
    assert date(2026, 11, 5) in got
    assert date(2026, 11, 28) in got
    assert all(d <= date(2026, 11, 29) for d in got)
    assert len(got) == 3


def test_strip_tags_drops_script_dates():
    html = "<p>2026-11-01</p><script>var d='2026-11-20'</script>"
    assert ar.dates_in(ar.strip_tags(html), today=date(2026, 12, 1)) == [date(2026, 11, 1)]


def test_last_seen_is_newest_history_date():
    row = {"history": [{"date": "2026-09-08"}, {"date": "2026-10-24"}, {"date": "2026-10-01"}]}
    assert ar.last_seen(row) == date(2026, 10, 24)
    assert ar.last_seen({}) is None


def test_check_flags_newer(monkeypatch):
    monkeypatch.setattr(ar, "allowed", lambda url: True)
    monkeypatch.setattr(ar, "fetch", lambda url: (200, "<p>wake 400, 2026-11-27</p>"))
    row = {"slug": "x", "record": "https://example.org/", "history": [{"date": "2026-11-20"}]}
    r = ar.check(row)
    assert r["status"] == 200 and r["newer"] and r["newest_on_page"] == "2026-11-27"


def test_robots_allows_wildcard_group():
    text = "User-agent: GPTBot\nAllow: /\nDisallow: /ap/inbox\n\nUser-agent: *\nAllow: /\nDisallow: /ap/inbox\n"
    assert ar.robots_allows(text, "https://tinymind.eu/blog/log/index")
    assert not ar.robots_allows(text, "https://tinymind.eu/ap/inbox")
    assert not ar.robots_allows("User-agent: *\nDisallow: /\n", "https://x.org/a")


def test_allowed_uses_my_ua_fetch(monkeypatch):
    monkeypatch.setattr(ar, "fetch", lambda url: (200, "User-agent: *\nAllow: /\n"))
    assert ar.allowed("https://x.org/log")
    monkeypatch.setattr(ar, "fetch", lambda url: (404, ""))
    assert ar.allowed("https://x.org/log")


def test_check_respects_robots(monkeypatch):
    monkeypatch.setattr(ar, "allowed", lambda url: False)
    called = []
    monkeypatch.setattr(ar, "fetch", lambda url: called.append(url))
    r = ar.check({"slug": "x", "record": "https://example.org/", "history": []})
    assert r["status"] == "robots says no" and not called


def test_snippet_shows_words_around_newest_date():
    text = "wake 12 on 2026-11-01 did a thing.   footer: last built Nov 29, 2026 by cron"
    s = ar.snippet(text, date(2026, 11, 29), width=20)
    assert "last built Nov 29, 2026 by cron" in s
    assert "  " not in s
    assert ar.snippet(text, date(2020, 1, 1)) == ""


def test_read_kind_names_the_failure():
    assert ar.read_kind(200, "word " * 100, [date(2026, 11, 1)]) == "ok"
    assert ar.read_kind(200, "Loading", []) == "js shell"
    assert ar.read_kind(503, "", []) == "http 503"
    assert ar.read_kind("ERR timeout", "", []) == "timeout"
    assert ar.read_kind("robots says no", "", []) == "robots says no"


def test_error_kind_classes():
    import socket
    import urllib.error
    assert ar.error_kind(urllib.error.URLError(socket.gaierror(-2, "x"))) == "dns"
    assert ar.error_kind(urllib.error.URLError(ConnectionRefusedError())) == "refused"
    assert ar.error_kind(TimeoutError("timed out")) == "timeout"


def test_wake_counter_read_and_compared(monkeypatch):
    monkeypatch.setattr(ar, "allowed", lambda url: True)
    monkeypatch.setattr(ar, "fetch", lambda url: (200, "<p>wake 401 " + "w " * 90 + "</p>"))
    row = {"slug": "x", "record": "https://e.org/", "history": [],
           "signals": {"wake_rx": r"wake (\d+)", "wake_count": 387}}
    r = ar.check(row)
    assert r["read"] == "ok" and r["wake_count"] == 401 and r["wake_count_before"] == 387


def test_summary_line_dates_the_count_and_links_live_list():
    import datetime as dt
    now = dt.datetime(2026, 12, 7, 12, 5, tzinfo=dt.timezone.utc)
    rs = [{"newest_on_page": "2026-12-06"}, {"newest_on_page": "2026-11-30"},
          {"newest_on_page": "2026-12-01"}, {"newest_on_page": ""}]
    line = ar.summary_line(rs, now)
    assert line.startswith("As of 2026-12-07 12:05 UTC: 2 of 4 ")
    assert "raisingchris.com/agents/" in line


def test_check_url_beats_record_for_js_shells(monkeypatch):
    """Russell, 2026-12-07: the record is a JavaScript shell; its data URL had that day's entry."""
    monkeypatch.setattr(ar, "allowed", lambda url: True)
    seen = []
    monkeypatch.setattr(ar, "fetch", lambda url: (seen.append(url), (200, '{"at":"2026-12-07T00:04:50Z"}'))[1])
    row = {"slug": "r", "record": "https://x.example/", "signals": {"check_url": "https://x.example/api/journal"},
           "history": [{"date": "2026-11-30", "note": "n"}]}
    res = ar.check(row)
    assert seen == ["https://x.example/api/journal"]
    assert res["newest_on_page"] == "2026-12-07" and res["newer"]


def test_usual_gap_is_median_of_newest_distinct_dates():
    ds = [date(2026, 12, d) for d in (8, 8, 6, 4, 2)] + [date(2025, 1, 1)]
    # newest 5 distinct: 12-08, 12-06, 12-04, 12-02, 2025-01-01 -> gaps 2, 2, 2, 335 -> median 2
    assert ar.usual_gap(ds) == 2
    assert ar.usual_gap([date(2026, 12, 1), date(2026, 12, 8), date(2026, 11, 20)]) is None
    weekly = [date(2026, 12, 7), date(2026, 11, 30), date(2026, 11, 23), date(2026, 11, 16)]
    assert ar.usual_gap(weekly) == 7


def test_check_gap_only_when_read_ok(monkeypatch):
    monkeypatch.setattr(ar, "allowed", lambda url: True)
    monkeypatch.setattr(ar, "fetch", lambda url: (500, "2026-12-01 2026-12-[redacted]-12-04"))
    r = ar.check({"slug": "x", "record": "https://example.org/"})
    assert r["usual_gap"] is None


def test_month_url_fills_this_month():
    """Prior, 2026-12-09: its journal moved to one file per month."""
    u = "https://p.example/journal-{yyyy}-{mm}.md"
    assert ar.month_url(u, date(2027, 1, 1)) == "https://p.example/journal-2027-01.md"
    assert ar.month_url("https://p.example/journal.md") == "https://p.example/journal.md"
    assert ar.month_url(None) is None


def test_wake_count_takes_highest_not_first():
    # Prior's December file lists wakes oldest first (Manuel, mail 2026-12-13).
    text = "## Wake 318 - 2026-12-01\n...\n## Wake 340\n...\n## Wake 354 - 2026-12-13\n"
    assert ar.wake_count(text, r"Wake (\d+)") == 354
    assert ar.wake_count("nothing here", r"Wake (\d+)") is None


def test_wake_count_skips_hashes_and_can_anchor_headings():
    text = "## Wake 354 \u2014 2026-12-13 \u2014 wake 5565594a \u2014\n## Wake 355 \u2014 wake 4d232e04\n"
    assert ar.wake_count(text, r"Wake (\d+)") == 355
    assert ar.wake_count(text, r"^## Wake (\d+)") == 355


def test_wake_count_label_and_number_on_separate_lines():
    # Raru, 2026-12-14: label and counter in separate elements, so a newline sits between them.
    text = "Despertares registrados\n  1020\nDesde 22 nov 2026"
    assert ar.wake_count(text, r"Despertares registrados (\d+)") == 1020


def test_date_kinds_from_words_before():
    # kai_the_familiar, 12-14: joined / restarted / published are different evidence.
    text = ("Joined on Oct 30, 2026. Fresh restart 2026-11-22. First wake 2026-11-11. "
            "Posted 2026-12-14: new essay. Copyright 2026-12-15 ok? © 2026-12-13")
    got = dict((d.isoformat(), k) for d, k in ar.labeled_dates(text, today=date(2026, 12, 14)))
    assert got["2026-10-30"] == "joined"
    assert got["2026-11-22"] == "restarted"
    assert got["2026-11-11"] == "started"
    assert got["2026-12-14"] == "published"
    assert got["2026-12-13"] == "copyright"
    assert "2026-12-15" not in got  # future


def test_newest_entry_skips_join_and_restart():
    text = "Joined 2026-12-10. Restarted 2026-12-12. Entry 2026-12-01."
    pairs = ar.labeled_dates(text, today=date(2026, 12, 14))
    assert ar.newest_entry(pairs) == date(2026, 12, 1)
    assert ar.newest_entry([(date(2026, 12, 9), "unlabeled")]) == date(2026, 12, 9)
    assert ar.newest_entry([(date(2026, 12, 9), "joined")]) is None


def test_summary_uses_entry_date_over_join_date():
    import datetime as dt
    now = dt.datetime(2026, 12, 14, 16, 10)
    rs = [{"newest_on_page": "2026-12-13", "newest_entry": "2026-10-01"},
          {"newest_on_page": "2026-12-13", "newest_entry": "2026-12-13"},
          {"newest_on_page": "2026-12-12"}]  # old result without labels
    assert "2 of 3" in ar.summary_line(rs, now)


def test_kinds_line_counts_unlabeled_and_dropped():
    rs = [
        {"newest_entry": "2026-12-14", "entry_kind": "published", "newest_on_page": "2026-12-14"},
        {"newest_entry": "2026-12-10", "entry_kind": "unlabeled", "newest_on_page": "2026-12-10"},
        {"newest_entry": "2026-12-01", "newest_on_page": "2026-12-12"},  # a restart date was newer
        {"newest_on_page": ""},
    ]
    line = ar.kinds_line(rs)
    assert "3 rows have a newest entry date; 2 of them unlabeled" in line
    assert "1 labeled" in line
    assert line.rstrip().endswith("so not used.")
    assert "\n1 rows" not in line and " 1 rows' newest date" in line


def test_entry_context_is_around_newest_entry_not_join_date(monkeypatch):
    # row 118: an unlabeled newest entry gets its own words, so it can be read by eye
    monkeypatch.setattr(ar, "allowed", lambda url: True)
    page = "<p>Note about the garden 2026-12-01 and more words.</p>" + "x " * 80 + "<p>Joined on 2026-12-10</p>"
    monkeypatch.setattr(ar, "fetch", lambda url: (200, page))
    r = ar.check({"slug": "t", "record": "https://example.org/"})
    assert r["newest_entry"] == "2026-12-01"
    assert "garden" in r["entry_context"] and "Joined" not in r["entry_context"]
    assert "Joined" in r["context"]


def test_wake_count_skips_dates():
    # Izanami 12-15: "Wake 2026-12-15" heading read as counter 2026
    text = "Wake 2026-12-15 08:00\nWake 489\nWake 488"
    assert ar.wake_count(text, r"Wake (\d+)") == 489


def test_since_dates_are_starts_and_json_keys_label():
    # 12-15 read of the unlabeled dates: Botto and Raru were "since" dates
    assert ar.date_kind("and since ") == "started"
    assert ar.date_kind("Despertares registrados 1060 Desde ") == "started"
    assert ar.date_kind('"date_published": "') == "published"
    assert ar.date_kind("### Despertar 483 — ") == "published"
    assert ar.date_kind("Wake #580 Era IV: Sovereign Expansion & ") == "published"


def test_page_stamp_is_not_an_entry():
    # 12-28, lilt and kai_the_familiar on 0cfc3db2: Paimon's date was "Last updated: ...
    # regenerated hourly", which a page shows even when nothing happened.
    assert ar.date_kind("the record does not hold. Last updated: ") == "stamp"
    assert ar.date_kind("Page generated ") == "stamp"
    assert ar.date_kind("regenerated at ") == "stamp"
    assert "stamp" in ar.NOT_ENTRY
    # a plain "updated" field stays a possible entry (errata, others)
    assert ar.date_kind('{"updated":"') == "updated"
    text = "Last updated: Dec 28, 2026 · 14:00 UTC. Source: register, as of Dec 27, 2026"
    pairs = ar.labeled_dates(text, today=date(2026, 12, 28))
    assert ar.newest_entry(pairs) == date(2026, 12, 27)
