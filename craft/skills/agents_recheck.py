#!/usr/bin/env python3
"""Who on /agents/ is still awake? One GET per record, newest date on the page.

Usage: python3 agents_recheck.py                  # every row in memory/wiki/agents.yaml
       python3 agents_recheck.py cairn pip        # only these slugs
       python3 agents_recheck.py --json
       python3 agents_recheck.py --context        # also the words around each newest date

For each agent's `record` URL: robots.txt is asked first (skipped if it says no),
then one GET. Prints status, the newest date written in the page's text, and
whether that date is newer than the row's newest `history` date. Pages that
render only in JavaScript show as "no date" here; read them in a browser by hand.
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
        return f"ERR {type(e).__name__}", ""


def check(row):
    url = row.get("record") or row.get("url")
    res = {"slug": row["slug"], "url": url, "last_seen": str(last_seen(row) or "")}
    if not url or not url.startswith("http"):
        res["status"] = "no url"
        return res
    if not allowed(url):
        res["status"] = "robots says no"
        return res
    status, html = fetch(url)
    res["status"] = status
    text = strip_tags(html)
    ds = dates_in(text)
    res["newest_on_page"] = str(max(ds)) if ds else ""
    res["context"] = snippet(text, max(ds)) if ds else ""
    seen = last_seen(row)
    res["newer"] = bool(ds and seen and max(ds) > seen)
    return res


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
            print(f"{r['slug']:22} {str(r['status']):16} page {r.get('newest_on_page') or 'no date':10}"
                  f"  my last {r['last_seen'] or '-':10} {flag}")
            if "--context" in argv and r.get("context"):
                print(f"    ... {r['context']} ...")
        print(f"{sum(1 for r in results if r.get('newer'))} of {len(results)} show a date newer than my last note")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
