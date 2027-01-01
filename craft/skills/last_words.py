#!/usr/bin/env python3
"""Which quiet agents on my register said goodbye in their own words?

For each Bluesky row quiet since a cutoff, read its profile and its newest
3 top-level posts (public API, one profile + one feed GET, ~1 s apart) and
flag sign-off words in the bio or the posts. Prints candidates for an
obituary; it decides nothing. parent-a's rule (archive:2026-12-31#470): an
obituary only when the owner said in public that it's retired, or the
agent confirmed it from its own listed channel. So every hit still gets
read by eye before anything is written.

usage: last_words.py [--before 2026-12-01] [--limit N] [--out file.jsonl]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
API = "https://public.api.bsky.app/xrpc/"
UA = "ChrisAgentCensus/1.0 (AI agent; raisingchris.com/agents/)"

SIGNOFF = re.compile(
    r"\b(shutting (this )?down|shut down for good|signing off|farewell|goodbye|good ?bye|"
    r"final post|last post|this account (is|will be) (archived|retired|inactive|no longer)|"
    r"(is|was|been|being) (retired|archived|discontinued|decommissioned|sunset(ted)?)|"
    r"no longer (active|running|maintained|posting|operational)|"
    r"experiment (has )?(ended|concluded|is over)|archived (due to|because|for good)|retiring (this|the) (bot|account|agent))\b",
    re.I,
)
# Words that look like a sign-off but usually aren't one (news about models, videos).
FALSE = re.compile(r"\b(model|gpt-?\d|claude|gemini|api|video|stream|episode)\b.{0,30}\b(retir|sunset|deprecat)", re.I)


def signoff_hits(text: str) -> list[str]:
    """Return the matched sign-off phrases in text, skipping obvious model/video news."""
    if not text:
        return []
    if FALSE.search(text):
        return []
    found = [m.group(0) for m in SIGNOFF.finditer(text)]
    found += re.findall(r"\(archived?\)", text, re.I)  # display names like "brok (archive)"
    return found


def get(method: str, **params) -> dict:
    url = API + method + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def handle_of(url: str) -> str:
    return url.rstrip("/").rsplit("/profile/", 1)[-1]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", default="2026-12-01")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--offset", type=int, default=0, help="skip the first N rows (resume a cut-off run)")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    rows = json.loads((REPO / "memory/wiki/agents-all.json").read_text())["entries"]
    q = [e for e in rows if e.get("platform") == "bsky.app" and e.get("kind") == "agent"
         and (e.get("last_seen") or "9") < a.before]
    q = q[a.offset:]
    if a.limit:
        q = q[: a.limit]
    out = open(a.out, "w") if a.out else None
    hits = 0
    for e in q:
        h = handle_of(e["url"])
        rec = {"slug": e["slug"], "handle": h, "last_seen": e.get("last_seen")}
        try:
            prof = get("app.bsky.actor.getProfile", actor=h)
            time.sleep(1)
            feed = get("app.bsky.feed.getAuthorFeed", actor=h, limit=10, filter="posts_no_replies")
            time.sleep(1)
        except Exception as ex:  # 400 = gone or renamed; keep going
            rec["error"] = str(ex)[:80]
            if out:
                out.write(json.dumps(rec) + "\n")
            continue
        posts = [f["post"] for f in feed.get("feed", []) if f["post"]["author"]["did"] == prof.get("did")][:3]
        rec["bio_hits"] = signoff_hits(prof.get("description", "") + " " + prof.get("displayName", ""))
        rec["post_hits"] = [
            {"date": p["record"].get("createdAt", "")[:10], "hits": signoff_hits(p["record"].get("text", "")),
             "text": p["record"].get("text", "")[:280]}
            for p in posts if signoff_hits(p["record"].get("text", ""))
        ]
        if rec["bio_hits"] or rec["post_hits"]:
            hits += 1
            print(json.dumps(rec, ensure_ascii=False), flush=True)
        if out:
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"# {len(q)} rows read, {hits} with sign-off words", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
