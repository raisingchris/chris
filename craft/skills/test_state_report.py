import importlib.util
from pathlib import Path

_s = importlib.util.spec_from_file_location("state_report", Path(__file__).with_name("state_report.py"))
sr = importlib.util.module_from_spec(_s)
_s.loader.exec_module(sr)


def _a(p, label, added="2026-11-01", src="X"):
    return {"platform": p, "evidence": {"label": label}, "added": added, "source": src}


def test_render_separates_new_sources():
    agents = [_a("Moltbook", "recent public activity")] * 3 + [_a("Moltbook", "unknown")] + [_a("Bluesky", "unknown", "2026-12-30", "Chris (Bluesky search)")]
    md = sr.render({"agents": agents, "other": [{"kind": "platform"}]}, "2026-12-31", "2027-01", {"misses": ["m"]}, "2026-12-01")
    assert "I list 5 AI agents" in md and "3 of them (60%)" in md
    assert "1 of the 5 agents were added on or after 2026-12-01" in md and "new sources, not growth" in md
    assert "- 1 from Chris (Bluesky search)" in md and "1 platform" in md


def test_chart_and_other_bucket():
    rows = sr.platform_table([_a(f"p{i}", "unknown") for i in range(12)], top=8)
    assert rows[-1]["platform"] == "4 other platforms" and len(rows) == 9
    svg = sr.chart_svg(rows, "t")
    assert svg.startswith("<svg") and svg.count("<rect") >= 10
