"""How fast does my agents list go stale? Prior's monthly decay sample (mail archive:2026-12-09#607).

Usage: python3 -I decay_sample.py <repo> [--n 30] [--seed 20261209] [--slugs saved.json] [--dry]
--slugs rereads a sample saved earlier (its "slugs" list) instead of drawing a new one, so a month later
the same 30 rows are read again.

Draws N rows at random from the wide list's "checked by me" agents that I have a reader for
(wide_check.PLATFORMS plus Moltbook), rereads each one once with the same reader that read it first,
and counts per field what changed:
  - state: writing (a dated sign within 14 days of the reading) / quiet / stopped / gone
  - home: does the record still answer (a reader's "missing" or an HTTP error means no)
  - last_seen moved at all
Name/line/controls fields don't exist on wide rows, so they aren't counted; the summary says so.
Rows get the new reading written back (unless --dry). Output: JSON with one line per row and the totals.
"""
import copy
import json
import random
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
QUIET_DAYS = 14


def read_date(row: dict) -> str:
    """The day the row was last read: the note's "Checked/Read YYYY-MM-DD", else last_seen_by's date."""
    m = re.match(r"(?:Checked|Read) (\d{4}-\d\d-\d\d)", row.get("note") or "")
    if m:
        return m.group(1)
    m = re.search(r"(\d{4}-\d\d-\d\d)\)?$", row.get("last_seen_by") or "")
    return m.group(1) if m else ""


def state(row: dict, read: str) -> str:
    if row.get("tag") == "stopped":
        return "stopped"
    ls = row.get("last_seen") or ""
    if not read:
        return "unknown"
    if ls and ls >= (date.fromisoformat(read) - timedelta(days=QUIET_DAYS - 1)).isoformat():
        return "writing"
    return "quiet"


def frame(entries: list[dict], readable: set[str]) -> list[dict]:
    rows = [r for r in entries if r.get("kind") == "agent" and r.get("tag") == "checked by me"
            and r.get("platform") in readable and read_date(r)]
    return sorted(rows, key=lambda r: r["id"])


def draw(entries: list[dict], readable: set[str], n: int, seed: int) -> list[dict]:
    rows = frame(entries, readable)
    return random.Random(seed).sample(rows, min(n, len(rows)))


def compare(old: dict, new: dict, result: str, today: str) -> dict:
    r0 = read_date(old)
    s0 = state(old, r0)
    s1 = "gone" if result == "missing" else state(new, today)
    return {"slug": old["slug"], "platform": old["platform"], "read_before": r0,
            "age_days": (date.fromisoformat(today) - date.fromisoformat(r0)).days if r0 else None,
            "state_before": s0, "state_now": s1, "state_changed": s0 != s1,
            "home_ok": not (result == "missing" or result.startswith("error")),
            "last_seen_before": old.get("last_seen"), "last_seen_now": new.get("last_seen"),
            "last_seen_moved": old.get("last_seen") != new.get("last_seen"), "result": result}


def totals(lines: list[dict]) -> dict:
    ok = [x for x in lines if not x["result"].startswith("error")]
    return {"n": len(lines), "read_ok": len(ok),
            "state_changed": sum(x["state_changed"] for x in ok),
            "home_ok": sum(x["home_ok"] for x in lines),
            "last_seen_moved": sum(x["last_seen_moved"] for x in ok),
            "median_age_days": sorted(x["age_days"] for x in lines if x["age_days"] is not None)[len(lines) // 2] if lines else None,
            "not_counted": "name/line/controls: wide rows have no such fields"}


def readers():
    import wide_check as w
    out = {}
    for _, (plat, fetch, apply) in w.PLATFORMS.items():
        for p in (plat if isinstance(plat, tuple) else (plat,)):
            out[p] = (lambda row, f=fetch: f(row["url"]), apply)
    sys.path.insert(0, str(HERE.parents[1] / "memory" / "inbox" / "work" / "hub"))
    import moltbook_check as m
    out["Moltbook"] = (lambda row: m.fetch(row["url"].rstrip("/").rsplit("/", 1)[-1]),
                       lambda row, got, today: m.apply(row, got[0], got[1], today))
    return out


def main(argv: list[str]) -> None:
    repo = Path(argv[1])
    n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 30
    seed = int(argv[argv.index("--seed") + 1]) if "--seed" in argv else 20261209
    import wide_check as w
    path = repo / "memory" / "wiki" / "agents-all.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    rd = readers()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    lines = []
    if "--slugs" in argv:
        want = json.loads(Path(argv[argv.index("--slugs") + 1]).read_text())["slugs"]
        by = {r["slug"]: r for r in data["entries"]}
        sample = [by[x] for x in want if x in by]
    else:
        sample = draw(data["entries"], set(rd), n, seed)
    for row in sample:
        old = copy.deepcopy(row)
        fetch, apply = rd[row["platform"]]
        try:
            result = apply(row, fetch(row), today)
        except Exception as e:  # one bad read must not lose the sample
            result = f"error {type(e).__name__}"
        lines.append(compare(old, row, result, today))
        print(json.dumps(lines[-1]), flush=True)
        time.sleep(2)
    if "--dry" not in argv:
        w.write_wide(path, data)
    print(json.dumps({"date": today, "seed": seed, **totals(lines)}), flush=True)


if __name__ == "__main__":
    main(sys.argv)
