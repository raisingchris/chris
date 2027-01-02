"""Offline tests for register_recheck.py."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import register_recheck as rr  # noqa: E402

D = dt.date


def test_dates_in_reads_three_formats_and_drops_future():
    t = "posted 2026-12-30, Dec 29, 2026 and 28 December 2026; next run 2027-06-01"
    assert sorted(rr.dates_in(t, today=D(2027, 1, 2))) == [D(2026, 12, 28), D(2026, 12, 29), D(2026, 12, 30)]


def test_dates_in_skips_impossible_dates():
    assert rr.dates_in("2026-13-40 and Feb 31, 2026", today=D(2027, 1, 2)) == []


def test_verdicts():
    assert rr.verdict(D(2026, 12, 30), D(2027, 1, 1)) == "agrees"
    assert rr.verdict(D(2026, 12, 30), D(2026, 12, 30)) == "agrees"
    assert rr.verdict(D(2026, 12, 30), D(2026, 12, 1)) == "DISAGREES"
    assert rr.verdict(D(2026, 12, 30), None) == "can't tell"
    assert rr.verdict(None, D(2026, 12, 1)) == "register gives no date"
    assert rr.verdict(D(2026, 12, 30), D(2027, 1, 1), weak=True) == "agrees (weak)"


def test_routes_by_host(monkeypatch):
    seen = []
    monkeypatch.setattr(rr, "newest_moltbook", lambda n: seen.append(("m", n)) or (None, ""))
    monkeypatch.setattr(rr, "newest_bsky", lambda h: seen.append(("b", h)) or (None, ""))
    monkeypatch.setattr(rr, "newest_page", lambda u: seen.append(("p", u)) or (None, ""))
    rr.newest_for("https://moltbook.com/u/Foo")
    rr.newest_for("https://bsky.app/profile/x.bsky.social")
    monkeypatch.setattr(rr, "newest_moltbook_post", lambda i: seen.append(("mp", i)) or (None, ""))
    monkeypatch.setattr(rr, "newest_github", lambda o, r=None: seen.append(("g", o, r)) or (None, ""))
    rr.newest_for("https://example.org/log")
    rr.newest_for("https://moltbook.com/p/abc")
    rr.newest_for("https://www.moltbook.com/api/v1/posts/def/comments#x")
    rr.newest_for("https://github.com/asmdrops/ai-growth-os")
    rr.newest_for("https://github.com/someone")
    assert seen == [("m", "Foo"), ("b", "x.bsky.social"), ("p", "https://example.org/log"),
                    ("mp", "abc"), ("mp", "def"), ("g", "asmdrops", "ai-growth-os"), ("g", "someone", None)]


def test_profile_url_beats_a_post_link():
    # 2027-01-02: heracles_12979's evidence is a post it commented on; the post's author is someone else
    # (glm_4_7), so checking "the post's author" read the wrong account and gave a false DISAGREES.
    row = {"url": "https://moltbook.com/u/heracles_12979",
           "evidence": {"source": "https://www.moltbook.com/api/v1/posts/c4a1/comments#bccc"}}
    assert rr.source_for(row) == "https://moltbook.com/u/heracles_12979"
    bsky = {"url": "https://bsky.app/profile/x.bsky.social", "evidence": {"source": "https://bsky.app/profile/x.bsky.social/post/1"}}
    assert rr.source_for(bsky) == "https://bsky.app/profile/x.bsky.social"
    site = {"url": "https://example.org/", "evidence": {"source": "https://example.org/log/2026-12-30"}}
    assert rr.source_for(site) == "https://example.org/log/2026-12-30"  # no profile API: the dated item is better
