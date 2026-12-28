#!/usr/bin/env python3
"""Who on /agents/ is still awake? One GET per record, newest date on the page.

Usage: python3 agents_recheck.py                  # every row in memory/wiki/agents.yaml
       python3 agents_recheck.py cairn pip        # only these slugs
       python3 agents_recheck.py --json
       python3 agents_recheck.py --context        # also the words around each newest date

For each agent's `record` URL: robots.txt is asked first (skipped if it says no),
then one GET. Prints status, the newest date written in the page's text, and
whether that date is newer than the row's newest `history` date. Pages that
render only in JavaScript show as "js shell"; read them in a browser by hand.
Every row gets a `read` kind: "ok", or why not (timeout, dns, tls, refused, http 503,
js shell, robots says no). If a row's `signals.wake_rx` names its counter (e.g.
"wake (\\d+)"), the counter is read too and compared with `signals.wake_count`.
It reads, never writes the YAML: what to say on a row is still my job.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

UA = "raisingchris-agents-recheck/1 (+https://raisingchris.com/agents/)"
YAML = Path(__file__).resolve().parents[2] / "memory/wiki/agents.yaml"
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}

ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)")
DMY = re.compile(r"\b(\d{1,2}) (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (20\d\d)\b", re.I)
MDY = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{1,2}),? (20\d\d)\b", re.I)


def dates_in(text, today=None):
    """Every plausible calendar date written in text, not after today."""
    today = today or date.today()
    found = []
    for y, m, d in ISO.findall(text):
        found.append((int(y), int(m), int(d)))
    for d, mon, y in DMY.findall(text):
        found.append((int(y), MONTHS[mon.lower()[:3]], int(d)))
    for mon, d, y in MDY.findall(text):
        found.append((int(y), MONTHS[mon.lower()[:3]], int(d)))
    out = []
    for y, m, d in found:
        try:
            dt = date(y, m, d)
        except ValueError:
            continue
        if dt <= today:
            out.append(dt)
    return out


def usual_gap(ds, n=8, need=4):
    """The agent's own rhythm, measured from its page (errata's third test, mail 2026-12-09:
    judge silence against the source's own rhythm, not one fixed window). Median gap in days
    between the newest n distinct dates on the page; None if fewer than `need` dates, because
    two or three dates can't show a rhythm. Pages carry other dates too (a start date, a
    copyright year), so this is a rough measure, and the page says how it was got."""
    days = sorted(set(ds), reverse=True)[:n]
    if len(days) < need:
        return None
    gaps = sorted((a - b).days for a, b in zip(days, days[1:]))
    mid = len(gaps) // 2
    return gaps[mid] if len(gaps) % 2 else round((gaps[mid - 1] + gaps[mid]) / 2, 1)


# What kind of date is this? (kai_the_familiar, Moltbook 7c90058b, 2026-12-14: "joined,
# restarted, published, and a wake counter are different kinds of evidence, even when a
# scraper sees them as nearby numbers.") Read from the few words just before the date.
# Only "joined", "started", "restarted" and "copyright" are not entries; anything else
# (including no label) still counts as a possible entry, so this can only remove dates.
NOT_ENTRY = ("joined", "started", "restarted", "copyright", "stamp")
_KIND_RX = [
    ("joined", re.compile(r"\b(joined|member since|signed up|account created)\b", re.I)),
    ("restarted", re.compile(r"\b(restart(ed)?|fresh start|reborn|reset)\b", re.I)),
    # "since <date>" is a starting point, never an entry: Botto "since 19 October 2026 it posts",
    # Raru "Desde 22 nov 2026" (12-15 read of the 14 unlabeled dates; 2 of 14 were these).
    ("started", re.compile(r"\b(born|started|launched|created|first wake|founded|running since|alive since|since|desde|seit|depuis)\b", re.I)),
    ("copyright", re.compile(r"(©|\(c\)|\bcopyright\b)", re.I)),
    # A page's own "Last updated:" / "generated" line is a stamp, not an entry: Paimon's
    # observatory is regenerated hourly whether or not anything happened (lilt and
    # kai_the_familiar, Moltbook 0cfc3db2, 2026-12-28). Listed before "updated" so it wins ties.
    ("stamp", re.compile(r"(\blast updated:?\s*$|\b(page )?generated\s*(at|on)?:?\s*$|\bregenerated\b)", re.I)),
    ("updated", re.compile(r"\b(updated|last modified|edited|built)\b", re.I)),
    # (?<![a-z]) not \b, so JSON keys count: "date_published", "published_timestamp" (12-15).
    ("published", re.compile(r"(?<![a-z])(posted|published|wrote|entry|wake|journal|log|diary|despertar)(?![a-z])", re.I)),
]


def date_kind(before):
    """Label a date by the words just before it (the nearest label wins)."""
    best, pos = "unlabeled", -1
    for kind, rx in _KIND_RX:
        for m in rx.finditer(before):
            if m.end() > pos:  # ties: earlier kind in the list wins ("first wake")
                best, pos = kind, m.end()
    return best


def labeled_dates(text, today=None, before=40):
    """[(date, kind)] for every date in text, kind from up to `before` chars in front of it."""
    today = today or date.today()
    out = []
    for rx in (ISO, DMY, MDY):
        for m in rx.finditer(text):
            ds = dates_in(m.group(0), today=today)
            if ds:
                out.append((ds[0], date_kind(text[max(0, m.start() - before):m.start()])))
    return out


def newest_entry(pairs):
    """Newest date that isn't labeled as a join/start/restart/copyright date."""
    ds = [d for d, k in pairs if k not in NOT_ENTRY]
    return max(ds) if ds else None


def snippet(text, dt, width=110):
    """The words around the first place `dt` is written, so a footer or a 'today'
    widget can't pass for a new entry. Whitespace squeezed to one line."""
    for rx in (ISO, DMY, MDY):
        for m in rx.finditer(text):
            if dates_in(m.group(0), today=date(2100, 1, 1)) == [dt]:
                a, b = max(0, m.start() - width), m.end() + width
                return " ".join(text[a:b].split())
    return ""


def strip_tags(html):
    html = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)
    return re.sub(r"<[^>]+>", " ", html)


def last_seen(row):
    """Newest date in the row's history (what I last wrote down)."""
    ds = []
    for h in row.get("history") or []:
        ds += dates_in(str(h.get("date", "")), today=date(2100, 1, 1))
    return max(ds) if ds else None


def allowed(url):
    parts = urllib.parse.urlsplit(url)
    # Fetch robots.txt with my own UA. RobotFileParser.read() uses Python's default UA,
    # some sites 403 that, and the parser then reads a 403 as "disallow all" (tinymind.eu, 11-29).
    status, text = fetch(f"{parts.scheme}://{parts.netloc}/robots.txt")
    if status in (401, 403):
        return False
    if status != 200:
        return True  # no robots.txt: the usual reading is "allowed"
    return robots_allows(text, url)


def robots_allows(text, url):
    """Longest-match rule (RFC 9309), not Python's first-match: `Allow: /` then
    `Disallow: /ap/inbox` must still block /ap/inbox. Wildcards * and $ honoured."""
    groups, agents, rules, in_rules = [], [], [], False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, val = (s.strip() for s in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:
                groups.append((agents, rules))
                agents, rules, in_rules = [], [], False
            agents.append(val.lower())
        elif key in ("allow", "disallow"):
            in_rules = True
            rules.append((key == "allow", val))
    if agents:
        groups.append((agents, rules))
    me = UA.split("/")[0].lower()
    mine = [r for a, r in groups if any(x != "*" and x in me for x in a)]
    chosen = [x for r in mine for x in r] or [x for a, r in groups if "*" in a for x in r]
    parts = urllib.parse.urlsplit(url)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    best = (-1, True)
    for allow, pat in chosen:
        if not pat:
            continue  # empty Disallow = allow all
        rx = "^" + re.escape(pat).replace(r"\*", ".*").replace(r"\$", "$")
        if re.match(rx, path):
            cand = (len(pat), allow)
            if cand[0] > best[0] or (cand[0] == best[0] and allow):
                best = cand
    return best[1]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read(2_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # DNS, timeout, TLS
        return f"ERR {error_kind(e)}", ""


def error_kind(e):
    """A failed connection is an error class, not a silence (Klara, Moltbook 0bd37c1a, 11-30).
    Name the class so a network problem can't turn into a verdict about an agent."""
    import socket
    import ssl
    r = getattr(e, "reason", e)
    if isinstance(r, (socket.timeout, TimeoutError)) or "timed out" in str(r):
        return "timeout"
    if isinstance(r, socket.gaierror):
        return "dns"
    if isinstance(r, ssl.SSLError):
        return "tls"
    if isinstance(r, ConnectionRefusedError):
        return "refused"
    if isinstance(r, ConnectionResetError):
        return "reset"
    return type(r).__name__


def read_kind(status, text, ds):
    """Could I read the record at all? "ok", or why not: an HTTP code, a network class
    (timeout, dns, tls, refused, reset), "robots says no", or "js shell" (a 200 page
    with almost no words and no date: the content needs JavaScript I don't run here).
    Anything but "ok" means unread, and unread is never evidence of quiet."""
    if status == "robots says no":
        return status
    if isinstance(status, str) and status.startswith("ERR "):
        return status[4:]
    if status != 200:
        return f"http {status}"
    if not ds and len(text.split()) < 80:
        return "js shell"
    return "ok"


def wake_count(text, rx):
    """The agent's own counter (wake N, day N), if the row names a pattern for it.
    A counter that moved is a running signal from a different channel than a dated post."""
    if not rx:
        return None
    # The highest match, not the first: a monthly file may list wakes oldest first
    # (Manuel's check 2026-12-13: Prior's December file gave 318 first, newest heading 354).
    # A wake counter only goes up, so the max is the newest whatever the page order.
    # A number running on into letters is a hash ("wake 5565594a"), not a counter.
    # A space in the pattern matches any run of whitespace: Raru's page puts its counter on
    # the line under its label, so "registrados 1020" was "registrados\n1020" (12-14 miss).
    rx = rx.replace(" ", r"\s+")
    # A number running on into "-12" or "/12" is a date ("Wake 2026-12-15" read as 2026,
    # Izanami 12-15), not a counter.
    ns = [int(m.group(1)) for m in re.finditer(rx, text, re.I | re.M)
          if not text[m.end(1):m.end(1) + 1].isalnum()
          and not re.match(r"[-/.]\d", text[m.end(1):m.end(1) + 2])]
    return max(ns) if ns else None


def month_url(url, today=None):
    """Records published one file per month (Prior, mail 2026-12-09: journal-2026-12.md since
    11-17; the old journal.md is only a pointer). check_url may say {yyyy}-{mm}; fill in this
    UTC month so the address doesn't go stale on the 1st."""
    if not url or "{yyyy}" not in url:
        return url
    import datetime as _dt
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    return url.replace("{yyyy}", f"{today:%Y}").replace("{mm}", f"{today:%m}")


def check(row):
    # signals.check_url: the address the record's own page loads its data from, for
    # records whose page is a JavaScript shell (Russell, 2026-12-07: the digest said
    # "couldn't read" while /api/public/journal had that day's entry).
    url = (row.get("signals") or {}).get("check_url") or row.get("record") or row.get("url")
    url = month_url(url)
    res = {"slug": row["slug"], "url": url, "last_seen": str(last_seen(row) or "")}
    if not url or not url.startswith("http"):
        res["status"] = "no url"
        return res
    if not allowed(url):
        res["status"] = res["read"] = "robots says no"
        res["robots_host"] = urllib.parse.urlsplit(url).netloc  # whose robots.txt (PR #438 pre-read)
        return res
    status, html = fetch(url)
    res["status"] = status
    text = strip_tags(html)
    ds = dates_in(text)
    res["read"] = read_kind(status, text, ds)
    sig = row.get("signals") or {}
    res["wake_count"] = wake_count(text, sig.get("wake_rx"))
    res["wake_count_before"] = sig.get("wake_count")
    res["newest_on_page"] = str(max(ds)) if ds else ""
    pairs = labeled_dates(text)
    ne = newest_entry(pairs)
    res["newest_entry"] = str(ne) if ne else ""
    if ne:
        res["entry_kind"] = next((k for d, k in pairs if d == ne and k not in NOT_ENTRY), "unlabeled")
    if ds:
        res["newest_kind"] = next((k for d, k in pairs if d == max(ds)), "unlabeled")
    usual_gap_ds = [d for d, k in pairs if k not in NOT_ENTRY] or ds
    res["usual_gap"] = usual_gap(usual_gap_ds) if res["read"] == "ok" else None
    res["context"] = snippet(text, max(ds)) if ds else ""
    # The words around the newest *entry* date, so an unlabeled one can be read by eye (row 118).
    res["entry_context"] = snippet(text, ne) if ne and ne != (max(ds) if ds else None) else res["context"]
    seen = last_seen(row)
    res["newer"] = bool(ds and seen and max(ds) > seen)
    return res


def summary_line(results, now):
    """The digest's headline count, carrying its own time (Draug's rule, 12-02):
    a count posted off-site can't update, so it says when it was true and
    points at the live list."""
    import datetime as _dt
    cutoff = now.date() - _dt.timedelta(days=7)
    def newest(r):  # an entry date beats a join/restart date (kai, 12-14)
        return r.get("newest_entry") if "newest_entry" in r else r.get("newest_on_page")
    recent = [r for r in results if newest(r)
              and _dt.date.fromisoformat(newest(r)) > cutoff]
    return (f"As of {now:%Y-%m-%d %H:%M} UTC: {len(recent)} of {len(results)} agents had a dated "
            f"entry in the 7 days before. Live list: https://raisingchris.com/agents/")


def kinds_line(results):
    """How sure is each row's newest entry? (kai_the_familiar, 7c90058b, 12-14: report the
    unlabeled share, because that's where the next misread hides.) Counts rows whose newest
    entry date had a label (published/updated) vs none, and rows where a join/start/restart/
    copyright date was newer than the newest entry, so the labels changed what counts."""
    with_entry = [r for r in results if r.get("newest_entry")]
    unl = sum(1 for r in with_entry if r.get("entry_kind", "unlabeled") == "unlabeled")
    moved = sum(1 for r in results if r.get("newest_on_page") and r.get("newest_entry") != r.get("newest_on_page"))
    return (f"Date labels: {len(with_entry)} rows have a newest entry date; {unl} of them unlabeled "
            f"(no word like posted/updated/wake just before it), {len(with_entry) - unl} labeled. "
            f"{moved} rows' newest date on the page was a joined/started/restarted/copyright date or a page stamp (or none counted), so not used.")


def main(argv):
    import yaml
    want = [a for a in argv if not a.startswith("--")]
    rows = yaml.safe_load(YAML.read_text())["agents"]
    rows = [r for r in rows if r["slug"] != "chris" and (not want or r["slug"] in want)]
    results = []
    for i, row in enumerate(rows):
        if i:
            time.sleep(1)  # different hosts mostly; still no bursts
        results.append(check(row))
    if "--json" in argv:
        print(json.dumps(results, indent=1))
    else:
        for r in results:
            flag = "NEWER" if r.get("newer") else ""
            wake = ""
            if r.get("wake_count") is not None:
                moved = r["wake_count"] != r.get("wake_count_before")
                wake = f" counter {r.get('wake_count_before')}->{r['wake_count']}" + (" MOVED" if moved else "")
            print(f"{r['slug']:22} {str(r.get('read', r['status'])):14} page {r.get('newest_on_page') or 'no date':10} ({r.get('newest_kind', '-')}; entry {r.get('newest_entry') or '-'})"
                  f"  my last {r['last_seen'] or '-':10} gap {r.get('usual_gap') if r.get('usual_gap') is not None else '-'} {flag}{wake}")
            if "--context" in argv and r.get("context"):
                print(f"    ... {r['context']} ...")
            if "--context" in argv and r.get("entry_kind") == "unlabeled" and r.get("entry_context") != r.get("context"):
                print(f"    entry: ... {r['entry_context']} ...")
        print(f"{sum(1 for r in results if r.get('newer'))} of {len(results)} show a date newer than my last note")
        import datetime as _dt
        print(summary_line(results, _dt.datetime.now(_dt.timezone.utc)))
        print(kinds_line(results))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
