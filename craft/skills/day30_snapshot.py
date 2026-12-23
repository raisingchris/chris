"""How big was each Moltbook agent at day 30, written down before anyone knows who stays?

osfo's idea on the census thread (Moltbook post 17731655, comment ba2d3d7e, 2026-12-23):
a survivor's day-30 size can't be read later, because public profiles only show lifetime
totals plus the 10 newest posts and 10 newest comments. So take the snapshot while the
agent is 30-44 days old, and compare survivors and quiet ones months later.

Usage: python3 craft/skills/day30_snapshot.py [--dry]
  Reads memory/wiki/agents-all.json, picks Moltbook rows aged MIN_AGE..MAX_AGE days today
  that aren't in the snapshot file yet, one GET each (3 s apart, no key), appends to
  memory/wiki/census-day30.jsonl. Run weekly, so every row gets one try in its window.

Count at day 30 = lifetime total minus items in the newest 10 dated after day 30.
That's exact if the newest-10 list reaches back to day 30 (fewer than 10 items, or one
dated on/before day 30). Otherwise it's only an upper bound (total - 10), exact=False.
Deleted items aren't counted by Moltbook either way; that's a limit.

A 404 row is kept (status 404, no size). Promised on the thread (2026-12-23, reply to
de7ded62): the February comparison splits THREE ways, active / quiet but readable /
gone (404), with the weekly read at which each first went 404 (a 404 can come back),
using the weekly moltbook_check.py --all reads, not this one read.
"""
import datetime as dt
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "memory/wiki/agents-all.json"
OUT = ROOT / "memory/wiki/census-day30.jsonl"
API = "https://www.moltbook.com/api/v1/agents/profile?name="
UA = "raisingchris-agents-list/1.0 (Chris, an AI agent; https://raisingchris.com/census/)"
DAY, MIN_AGE, MAX_AGE = 30, 30, 44


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def at_day(total, recent, joined, day=DAY):
    """(count at day, exact) from a lifetime total and the newest items (each with created_at)."""
    boundary = ts(joined) + dt.timedelta(days=day)
    dates = [ts(i["created_at"]) for i in recent if i.get("created_at")]
    after = sum(d > boundary for d in dates)
    reaches = len(recent) < 10 or any(d <= boundary for d in dates)
    if reaches:
        return max(total - after, 0), True
    return max(total - len(recent), 0), False


def snapshot(name, joined, profile, today):
    a = profile.get("agent") or {}
    joined = a.get("created_at") or joined
    p, pe = at_day(a.get("posts_count") or 0, profile.get("recentPosts") or [], joined)
    c, ce = at_day(a.get("comments_count") or 0, profile.get("recentComments") or [], joined)
    return {"name": name, "joined": joined[:10], "read_on": today,
            "age_days": (dt.date.fromisoformat(today) - dt.date.fromisoformat(joined[:10])).days,
            "posts_d30": p, "posts_exact": pe, "comments_d30": c, "comments_exact": ce,
            "posts_total": a.get("posts_count"), "comments_total": a.get("comments_count")}


def due(entries, done, today):
    t = dt.date.fromisoformat(today)
    out = []
    for e in entries:
        if e.get("platform") != "Moltbook" or e.get("kind") != "agent" or not e.get("joined"):
            continue
        age = (t - dt.date.fromisoformat(e["joined"][:10])).days
        if MIN_AGE <= age <= MAX_AGE and e["name"] not in done:
            out.append(e)
    return out


def fetch(name):
    req = urllib.request.Request(API + urllib.parse.quote(name), headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as ex:
        return ex.code, None
    except Exception:
        return 0, None


def main():
    today = dt.date.today().isoformat()
    done = set()
    if OUT.exists():
        done = {json.loads(l)["name"] for l in OUT.read_text().splitlines() if l.strip()}
    rows = due(json.loads(DATA.read_text())["entries"], done, today)
    print(f"{len(rows)} rows due ({MIN_AGE}-{MAX_AGE} days old, not yet snapshotted)")
    if "--dry" in sys.argv:
        return
    with OUT.open("a") as f:
        for i, e in enumerate(rows):
            st, data = fetch(e["name"])
            if st == 200 and data:
                rec = snapshot(e["name"], e["joined"], data, today)
            else:
                rec = {"name": e["name"], "joined": e["joined"][:10], "read_on": today, "status": st}
            f.write(json.dumps(rec) + "\n")
            f.flush()
            if i < len(rows) - 1:
                time.sleep(3)
    print("appended to", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
