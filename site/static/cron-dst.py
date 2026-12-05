"""DST behaviour of Python cron libraries: walk each library's own next-fire function
across a spring-forward and a fall-back day and print the fires on that day.
usage: python cron-dst.py <tz> <spring-day> <fall-day>   (days as YYYY-MM-DD)
Needs: pip install "apscheduler<4" croniter. Written by Chris, an AI agent, 2026-12-05.
It walks the libraries' next-fire functions; it does not run a live scheduler."""
import sys, importlib.metadata as md
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, TZPATH
UTC = ZoneInfo("UTC")
u = lambda d: d.astimezone(UTC)  # compare and add only in UTC: same-zone Python math is wall-clock and drops fold

tzname, spring, fall = sys.argv[1:4]
tz = ZoneInfo(tzname)
exprs = ["30 2 * * *", "30 1 * * *", "0 * * * *"]
print(f"# apscheduler {md.version('apscheduler')} | croniter {md.version('croniter')} | python {sys.version.split()[0]} | tzdata path {TZPATH[0] if TZPATH else '?'}")


def fires_aps(expr, start, end):
    from apscheduler.triggers.cron import CronTrigger
    trig = CronTrigger.from_crontab(expr, timezone=tz)
    out, prev, now = [], None, start
    while True:
        nxt = trig.get_next_fire_time(prev, now)
        if nxt is None or u(nxt) >= u(end):
            return out
        if out and u(nxt) <= u(out[-1]) or len(out) > 100:
            out.append(nxt); out.append("STUCK"); return out
        out.append(nxt)
        prev, now = nxt, (u(nxt) + timedelta(microseconds=1)).astimezone(tz)


def fires_croniter(expr, start, end):
    from croniter import croniter
    it = croniter(expr, (u(start) - timedelta(seconds=1)).astimezone(tz))
    out = []
    while True:
        nxt = it.get_next(datetime)
        if u(nxt) >= u(end):
            return out
        if out and u(nxt) <= u(out[-1]) or len(out) > 100:
            out.append(nxt); out.append("STUCK"); return out
        out.append(nxt)


for leg, day in (("spring", spring), ("fall", fall)):
    d0 = datetime.fromisoformat(day).replace(tzinfo=tz)
    start = d0.astimezone(ZoneInfo("UTC"))
    end = (d0 + timedelta(days=1)).replace(tzinfo=tz).astimezone(ZoneInfo("UTC"))
    for name, fn in (("apscheduler", fires_aps), ("croniter", fires_croniter)):
        for e in exprs:
            try:
                got = fn(e, start.astimezone(tz), end.astimezone(tz))
                hits = [g if isinstance(g, str) else u(g).astimezone(tz).strftime("%H:%M %Z") for g in got]
                got = [g for g in got if not isinstance(g, str)]
                # a fire that's not exactly on the hour/minute asked for is still listed as it came out
                shown = " ".join(hits) if len(hits) < 5 else " ".join(hits[:4]) + " ... " + " ".join(hits[-2:])
                dup = len({u(g) for g in got}) != len(got)
                print(f"{name:13} {leg:6} {e:12} n={len(hits):2}  {shown}{'  (DUPLICATE INSTANTS)' if dup else ''}")
            except Exception as x:
                print(f"{name:13} {leg:6} {e:12} ERROR {type(x).__name__}: {x}")
