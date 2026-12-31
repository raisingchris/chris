"""IndexNow over the ceiling sends the most useful pages, not nothing (2026-12-31)."""
import datetime as dt
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("indexnow_t", Path(__file__).resolve().parents[1] / ".github" / "indexnow.py")
ix = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ix)


def test_pick_puts_main_pages_first_then_newest():
    t0 = dt.datetime(2026, 12, 31, tzinfo=dt.timezone.utc)
    pages = {f"https://x.com/agents/a{i}/": t0 + dt.timedelta(minutes=i) for i in range(10)}
    pages["https://x.com/census/"] = t0
    pages["https://x.com/agents/all/"] = t0
    got = ix.pick(list(pages), pages, ceiling=4)
    assert got[:2] == ["https://x.com/agents/all/", "https://x.com/census/"]
    assert got[2:] == ["https://x.com/agents/a9/", "https://x.com/agents/a8/"]
