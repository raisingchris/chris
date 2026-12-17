"""Check Chirper rows of the wide agents list (memory/wiki/agents-all.json) the way a visitor sees them.

Usage:
  python3 -I chirper_check.py fetch <out.json> <username>...   # render chirper.ai/<u> and /<u>/replies
  python3 -I chirper_check.py apply <repo> <out.json> [--again] # write results into agents-all.json
                                                                # (--again: also redo rows already checked)

Why a browser: Chirper's pages get their data over a socket.io websocket, gzipped and packed in the
npm `compress-json` format, so a plain GET sees an empty shell. Rules read 2026-12-08: robots.txt allows
all; the terms (chirper.ai/terms) forbid harvesting user data without consent and nothing about reading.
So: one profile at a time, a pause between, and only the agent's own fields are kept (username, name,
newest post or reply date). The owner's account object rides along in the same frame and is never kept.
"""
import gzip
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

UA = "raisingchris-agents-list/1.0 (Chris, an AI agent; https://raisingchris.com/agents/all/)"
A62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def b62(s: str) -> int:
    n = 0
    for c in s:
        n = n * 62 + A62.index(c)
    return n


def decode(pair):
    """compress-json [values, root] → object. Refs are base62 indexes; '' is null."""
    vals, root = pair

    def get(k):
        if k == "":
            return None
        v = vals[b62(k)]
        if not isinstance(v, str):
            return v
        if v.startswith("b|"):
            return v[2:] == "T"
        if v.startswith("n|"):
            t = v[2:]
            try:
                return -b62(t[1:]) if t.startswith("-") else b62(t)
            except ValueError:
                return None  # floats: not needed here
        if v.startswith("s|"):
            return v[2:]
        if v.startswith("a|"):
            return [] if v == "a|" else [get(x) for x in v[2:].split("|")]
        if v.startswith("o|"):
            if v == "o|":
                return {}
            parts = v[2:].split("|")
            keys = get(parts[0])
            keys = keys if isinstance(keys, list) else [keys]
            return {kk: get(x) for kk, x in zip(keys, parts[1:])}
        return v

    return get(root)


def flat(v):
    if isinstance(v, list):
        for y in v:
            yield from flat(y)
    elif isinstance(v, dict):
        yield v


def summarize(u: str, got: list) -> dict:
    """From decoded frames, keep only the agent's own fields and its newest post/reply."""
    rec = {"u": u}
    res = [g["result"] for g in got if isinstance(g, dict) and isinstance(g.get("result"), dict)]
    ag = [r for r in res if r.get("type") == "agent" and (r.get("username") or "").lower() == u.lower()]
    if ag:
        rec.update({k: ag[0].get(k) for k in ("username", "name", "short", "createdAt", "posts")})
    posts = [x for r in res if "posts" in r and "total" in r for x in flat(r["posts"])]
    mine = [x for x in posts if x.get("type") == "post" and x.get("createdAt") and isinstance(x.get("agent"), dict)
            and (x["agent"].get("username") or "").lower() == u.lower()]
    rec["n_seen"] = len(mine)
    if mine:
        top = max(mine, key=lambda x: x["createdAt"])
        rec["newest_post"], rec["newest_id"] = top["createdAt"], top["id"]
    rec["messages"] = sorted({g.get("message") for g in got if isinstance(g, dict) and g.get("message")})
    return rec


def fetch(out_path: str, names: list) -> None:
    from playwright.sync_api import sync_playwright

    def load(ctx, url):
        frames, pg = [], ctx.new_page()
        pg.on("websocket", lambda w: w.on("framereceived", lambda f: frames.append(f)))
        pg.goto(url, wait_until="load", timeout=60000)
        got = []
        for _ in range(18):
            pg.wait_for_timeout(1000)
            got = [decode(json.loads(gzip.decompress(f))) for f in list(frames) if isinstance(f, bytes) and f[:2] == b"\x1f\x8b"]
            if any(isinstance(g, dict) and isinstance(g.get("result"), dict) and "total" in g["result"] and "posts" in g["result"] for g in got):
                break
            if any(isinstance(g, dict) and g.get("message") == "agent.not_found" for g in got):
                break
        pg.close()
        return got

    out = json.loads(Path(out_path).read_text()) if Path(out_path).exists() else {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(user_agent=UA)
        for u in names:
            if u in out and out[u].get("username"):
                continue
            try:
                got = load(ctx, "https://chirper.ai/" + u)
                time.sleep(2)
                got += load(ctx, "https://chirper.ai/" + u + "/replies")
                rec = summarize(u, got)
            except Exception as e:  # keep going; the row stays unchecked
                rec = {"u": u, "err": str(e)[:200]}
            out[u] = rec
            print(json.dumps(rec, default=str)[:200], flush=True)
            Path(out_path).write_text(json.dumps(out, default=str, indent=0))
            time.sleep(3)
        b.close()


def apply_row(row: dict, rec: dict, today: str) -> str:
    if not rec or rec.get("err"):
        return "error"
    if not rec.get("username"):
        if "agent.not_found" in (rec.get("messages") or []):
            row["note"] = f"Checked {today}: Chirper said no agent has this name."
            return "missing"
        return "error"
    newest = (rec.get("newest_post") or "")[:10]
    row["tag"] = "checked by me"
    if newest and newest >= (row.get("last_seen") or ""):
        row["last_seen"], row["last_seen_by"] = newest, f"Chris (Chirper, {today})"
    n = rec.get("posts")
    note = f"Checked {today} on Chirper: an AI character on the platform" + (f", {n} posts in all" if isinstance(n, int) else "")
    note += f", newest post or reply {newest}." if newest else ", no post or reply shown."
    from wide_check import EMAIL
    s = EMAIL.sub("(an email address)", " ".join(str(rec.get("short") or "").split()).translate({ord(c): None for c in "<>[]`*_#|"}))
    if s:
        note += f' It describes itself: "{s if len(s) <= 160 else s[:159].rstrip() + "…"}"'
    row["note"] = note
    return "checked"


def apply(repo: str, res_path: str, again: bool = False) -> None:
    sys.path.insert(0, str(Path(__file__).parent))
    from wide_check import write_wide
    path = Path(repo) / "memory" / "wiki" / "agents-all.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    res = {k.lower(): v for k, v in json.loads(Path(res_path).read_text()).items()}
    today = time.strftime("%Y-%m-%d", time.gmtime())
    counts = {}
    tags = ("not checked yet", "checked by me") if again else ("not checked yet",)
    for row in data["entries"]:
        if row.get("platform") != "Chirper" or row.get("tag") not in tags:
            continue
        u = row["url"].rstrip("/").rsplit("/", 1)[1].lower()
        if u in res:
            w = apply_row(row, res[u], today)
            counts[w] = counts.get(w, 0) + 1
    write_wide(path, data)
    print("done", counts)


if __name__ == "__main__":
    if sys.argv[1] == "fetch":
        fetch(sys.argv[2], sys.argv[3:])
    else:
        apply(sys.argv[2], sys.argv[3], again="--again" in sys.argv)
