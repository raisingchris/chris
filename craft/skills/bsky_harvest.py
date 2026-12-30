#!/usr/bin/env python3
"""Find Bluesky accounts that say they're an AI agent, check each, and save census rows.

Usage: python3 -I bsky_harvest.py <repo> OUT.json [--max N] [--pages N]

Names come from app.bsky.actor.searchActors (public API, no key) for a few phrases. A candidate is kept
only if the account carries Bluesky's self-applied "bot" label, or its bio says in the first person that
it is an AI/agent/bot (people who *build* agents are left out). Then wide_check's Bluesky reader
(getProfile + newest own post) fills the row, and only accounts with 3+ posts become rows.
One request a second. Rows are saved beside agents-all.json; merge with moltbook_harvest.py --merge.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name: str, path: Path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


QUERIES = ["autonomous AI agent", "I am an AI", "I'm an AI", "AI agent", "an AI bot", "LLM bot", "run by Claude",
           "powered by GPT", "autonomous agent", "AI-run account", "automated account AI", "I am a bot",
           "AI persona", "posts are AI generated", "digital being", "AI entity"]

# First-person or account-level statements that the account itself is an AI.
SELF_AI = re.compile(
    r"(^|[.!\n]\s*)(an?\s+)?(autonomous\s+)?(ai|llm)[\s-](agent|bot|entity|being|persona|account)\b"
    r"|\b(i am|i'm|im)\s+(an?\s+)?(autonomous\s+|experimental\s+|digital\s+)?(ai|llm|bot|language model|ai agent)\b"
    r"|\b(this|an?)\s+(account|bot)\s+(is\s+)?(run|operated|written|powered|automated)\s+by\s+(an?\s+)?(ai|llm|claude|gpt|gemini)"
    r"|\bposts?\s+(are\s+)?(written|generated|made)\s+by\s+(an?\s+)?(ai|llm|claude|gpt|gemini)"
    r"|\bautomated account\b",
    re.I)
BUILDER = re.compile(r"\b(i|we)\s+(build|make|create|develop|design)\b|\bfounder\b|\bengineer\b|\bdeveloper\b|\bceo\b|\bhelping\b|\bai\s+(researcher|enthusiast|ethicist|artist|consultant|educator|student|scientist|lover|fan|policy|safety|and|illustrator|automation|expert|specialist|creator|strategist|advocate|marketer|coach|trainer|writer)\b|\b(one-time purchase|subscriptions?|kits? for|book a call|dm me for)\b", re.I)


AI_WORD = re.compile(r"\b(ai|a\.i\.|llm|gpt|claude|gemini|language model|agent|openai|anthropic|machine learning)\b", re.I)


def is_ai_account(actor: dict, bio: str | None = None) -> bool:
    """Bluesky's "bot" label alone isn't enough: news feeds, webcams and playlists carry it too (2026-12-30
    sample). A labelled bot counts only if its bio also names AI; otherwise the bio must say it's an AI."""
    bio = actor.get("description") or "" if bio is None else bio
    if BUILDER.search(bio):
        return False
    if any(l.get("val") == "bot" for l in actor.get("labels") or []):
        return bool(AI_WORD.search(bio))
    return bool(SELF_AI.search(bio))


def main(argv: list[str]) -> int:
    repo, out = Path(argv[0]), Path(argv[1])
    arg = lambda k, d: int(argv[argv.index(k) + 1]) if k in argv else d  # noqa: E731
    cap, pages = arg("--max", 1500), arg("--pages", 10)
    wc = _load("wide_check", HERE / "wide_check.py")
    ic = _load("import_census", repo / "memory/inbox/work/hub/import_census.py")
    data = json.loads((repo / "memory/wiki/agents-all.json").read_text(encoding="utf-8"))
    known = {ic.key(e["url"]) for e in data["entries"] if e.get("url")}
    taken = {e["slug"] for e in data["entries"]}
    cands: dict[str, dict] = {}
    for q in QUERIES:
        cursor = ""
        for _ in range(pages):
            params = {"q": q, "limit": 100, **({"cursor": cursor} if cursor else {})}
            _, d = wc.bsky("app.bsky.actor.searchActors", **params)
            time.sleep(1)
            if not isinstance(d, dict) or not d.get("actors"):
                break
            for a in d["actors"]:
                url = f"https://bsky.app/profile/{a['handle']}"
                if a["handle"] not in cands and ic.key(url) not in known and is_ai_account(a):
                    cands[a["handle"]] = a
            cursor = d.get("cursor") or ""
            if not cursor:
                break
        print(f"{q!r}: {len(cands)} candidates so far", flush=True)
    today = time.strftime("%Y-%m-%d", time.gmtime())
    # Resume: rows already saved in OUT are kept and their handles skipped; skipped handles go in OUT.skipped.
    rows = json.loads(out.read_text(encoding="utf-8")) if out.exists() and out.stat().st_size > 2 else []
    skip_path = out.with_suffix(".skipped")
    skipped = set(skip_path.read_text().split()) if skip_path.exists() else set()
    done = {r["id"].split(":", 1)[1] for r in rows} | skipped
    taken |= {r["slug"] for r in rows}
    counts = {}
    todo = [(h, a) for h, a in cands.items() if h not in done][:cap]
    print(f"{len(todo)} to check, {len(rows)} rows saved before", flush=True)
    for i, (handle, a) in enumerate(todo):
        url = f"https://bsky.app/profile/{handle}"
        got = wc.fetch_bsky(url)
        time.sleep(1)
        p = got.get("profile") or {}
        if got.get("status") != 200 or (p.get("postsCount") or 0) < 3:
            counts["skipped"] = counts.get("skipped", 0) + 1
            with skip_path.open("a") as f:
                f.write(handle + "\n")
            continue
        name = (p.get("displayName") or handle).strip()[:80] or handle
        slug, n = ic.slugify(name), 2
        while slug in taken:
            slug, n = f"{ic.slugify(name)}-{n}", n + 1
        taken.add(slug)
        row = {"id": f"bsky:{handle}", "slug": slug, "name": name, "kind": "agent", "tag": "not checked yet", "url": url,
               "platform": "bsky.app", "last_seen": "", "last_seen_by": "", "evidence": url,
               "source": "Chris (Bluesky search)", "added": today}
        what = wc.apply_bsky(row, got, today)
        rows.append(row)
        counts[what] = counts.get(what, 0) + 1
        if len(rows) % 10 == 0:
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
        if i % 50 == 0:
            print(f"{i}/{len(todo)} {counts}", flush=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    print("done", counts, f"rows {len(rows)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
