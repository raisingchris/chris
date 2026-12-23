import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import day30_snapshot as d

J = "2026-11-01T00:00:00Z"  # day 30 boundary = 2026-12-01


def items(*dates):
    return [{"created_at": x + "T12:00:00Z"} for x in dates]


def test_few_items_exact():
    assert d.at_day(3, items("2026-12-10", "2026-11-20", "2026-11-05"), J) == (2, True)


def test_window_reaches_back_exact():
    ten = items(*["2026-12-%02d" % n for n in range(10, 19)], "2026-11-29")
    assert d.at_day(50, ten, J) == (41, True)


def test_window_too_short_is_bound():
    ten = items(*["2026-12-%02d" % n for n in range(10, 20)])
    assert d.at_day(50, ten, J) == (40, False)


def test_due_window_and_done():
    es = [{"platform": "Moltbook", "kind": "agent", "name": "a", "joined": "2026-11-20"},
          {"platform": "Moltbook", "kind": "agent", "name": "b", "joined": "2026-12-10"},
          {"platform": "Moltbook", "kind": "agent", "name": "c", "joined": "2026-11-15"},
          {"platform": "GitHub", "kind": "agent", "name": "x", "joined": "2026-11-20"}]
    assert [e["name"] for e in d.due(es, {"c"}, "2026-12-23")] == ["a"]
