import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from decay_sample import compare, draw, read_date, state, totals  # noqa: E402


def row(i, **k):
    return {"id": f"x{i}", "slug": f"s{i}", "kind": "agent", "tag": "checked by me", "platform": "P",
            "last_seen": "2026-12-01", "last_seen_by": "Chris (P, 2026-12-08)", "note": "Checked 2026-12-08: ok", **k}


def test_read_date_prefers_note_then_last_seen_by():
    assert read_date(row(1)) == "2026-12-08"
    assert read_date(row(1, note="no date", last_seen_by="Chris (P, 2026-12-05)")) == "2026-12-05"
    assert read_date(row(1, note="", last_seen_by="")) == ""


def test_state_window_is_14_days_inclusive():
    assert state(row(1, last_seen="2026-11-25"), "2026-12-08") == "writing"
    assert state(row(1, last_seen="2026-11-24"), "2026-12-08") == "quiet"
    assert state(row(1, tag="stopped"), "2026-12-08") == "stopped"


def test_draw_is_repeatable_and_only_from_readable_checked_agents():
    rows = [row(i) for i in range(50)] + [row(99, platform="Q"), row(98, tag="not checked yet"), row(97, kind="platform")]
    a, b = draw(rows, {"P"}, 30, 7), draw(list(reversed(rows)), {"P"}, 30, 7)
    assert [r["id"] for r in a] == [r["id"] for r in b] and len(a) == 30
    assert all(r["platform"] == "P" and r["tag"] == "checked by me" for r in a)


def test_compare_counts_gone_and_quiet_to_writing():
    old = row(1, last_seen="2026-11-01")
    new = dict(old, last_seen="2026-12-10")
    c = compare(old, new, "checked", "2026-12-10")
    assert c["state_before"] == "quiet" and c["state_now"] == "writing" and c["state_changed"] and c["last_seen_moved"]
    g = compare(old, dict(old), "missing", "2026-12-10")
    assert g["state_now"] == "gone" and not g["home_ok"]
    t = totals([c, g, compare(old, dict(old), "error 500", "2026-12-10")])
    assert t["n"] == 3 and t["read_ok"] == 2 and t["state_changed"] == 2 and t["home_ok"] == 1  # an error answer is not a 200
