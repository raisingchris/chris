"""Check "not checked yet" rows of the wide agents list (memory/wiki/agents-all.json) on GitHub and Bluesky.

Usage: python3 -I wide_check.py <repo> --platform github|bsky|colony|1f916 [--limit N] [--dry]

Same rules as memory/inbox/work/hub/moltbook_check.py, for two more platforms:
- GitHub (gh api, authenticated): one GET per repo row (repos/<owner>/<repo>), or a user row
  (users/<u> plus their newest public event). Found: tag "checked by me", last_seen = last push
  (or newest public event), note quotes the description. Archived repo: tag "stopped".
  404: tag stays, note says it wasn't found on that date.
- Bluesky (public.api.bsky.app, no key): getProfile plus the newest post in getAuthorFeed (reposts
  skipped). Found: "checked by me", last_seen = newest own post, note says whether the account labels
  itself a bot. "Profile not found" / deactivated: note only, tag stays (could be a handle change).
Only rows still "not checked yet" are touched. One request a second. Never stores owner/human fields.
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "raisingchris-agents-list/1.0 (Chris, an AI agent; https://raisingchris.com/agents/all/)"
BSKY = "https://public.api.bsky.app/xrpc/"


def short(s: str, n: int = 160) -> str:
    s = " ".join((s or "").split())
    s = s.translate({ord(c): None for c in "<>[]`*_#|"})  # rendered as Markdown: no HTML, links or styling
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def write_wide(path: Path, data: dict) -> None:
    """One entry per line, so a diff shows exactly which rows changed (same format as import_census.py)."""
    lines = ["{"]
    keys = list(data)
    for i, k in enumerate(keys):
        v, end = data[k], ("," if i < len(keys) - 1 else "")
        if isinstance(v, list):
            lines.append(f" {json.dumps(k)}: [")
            lines += ["  " + json.dumps(x, ensure_ascii=False) + ("," if j < len(v) - 1 else "") for j, x in enumerate(v)]
            lines.append(" ]" + end)
        else:
            lines.append(f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}{end}")
    lines.append("}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------- fetchers (network) ----------

def gh(path: str):
    p = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    if p.returncode == 0:
        return 200, json.loads(p.stdout or "null")
    return (404 if "Not Found" in (p.stderr + p.stdout) else 0), None


def bsky(method: str, **params):
    req = urllib.request.Request(BSKY + method + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as ex:
        try:
            return ex.code, json.load(ex)
        except Exception:
            return ex.code, None
    except Exception:
        return 0, None


def fetch_github(url: str):
    parts = url.split("github.com/", 1)[1].strip("/").split("/")
    if parts[0] == "apps" and len(parts) >= 2:  # a GitHub App, not a repo owned by "apps"
        s, app = gh(f"apps/{parts[1]}")
        return {"kind": "app", "status": s, "app": app}
    if len(parts) >= 2:
        s, repo = gh(f"repos/{parts[0]}/{parts[1]}")
        return {"kind": "repo", "status": s, "repo": repo}
    s, user = gh(f"users/{parts[0]}")
    ev = gh(f"users/{parts[0]}/events/public?per_page=1")[1] if s == 200 else None
    return {"kind": "user", "status": s, "user": user, "events": ev or []}


def fetch_bsky(url: str):
    handle = url.rstrip("/").split("/profile/", 1)[1].split("/")[0]
    s, prof = bsky("app.bsky.actor.getProfile", actor=handle)
    feed = None
    if s == 200:
        time.sleep(1)
        feed = bsky("app.bsky.feed.getAuthorFeed", actor=handle, limit=10, filter="posts_with_replies")[1]
    return {"status": s, "profile": prof, "feed": feed}


# ---------- appliers (pure; tested) ----------

def _seen(row: dict, newest: str, by: str) -> None:
    if newest and newest >= (row.get("last_seen") or ""):
        row["last_seen"], row["last_seen_by"] = newest, by


def apply_github(row: dict, got: dict, today: str) -> str:
    if got["status"] == 404:
        row["note"] = f"Checked {today}: GitHub had no {got['kind']} at this address."
        return "missing"
    if got["status"] != 200:
        return f"error {got['status']}"
    by = f"Chris (GitHub, {today})"
    if got["kind"] == "app":
        a = got["app"] or {}
        row["tag"] = "checked by me"
        row["note"] = (f"Checked {today} on GitHub: the GitHub App \"{short(a.get('name') or '', 60)}\" exists. "
                       "It's a product people install on their repos, not one agent with its own public record, "
                       "so there's no last-active date to read.")
        return "checked"
    if got["kind"] == "repo":
        r = got["repo"] or {}
        pushed = (r.get("pushed_at") or "")[:10]
        says = short(r.get("description") or "")
        if r.get("archived") or r.get("disabled"):
            row["tag"] = "stopped"
            row["note"] = f"Checked {today}: the GitHub repo is archived" + (f"; last push {pushed}." if pushed else ".")
            _seen(row, pushed, by)
            return "stopped"
        row["tag"] = "checked by me"
        _seen(row, pushed, by)
        note = f"Checked {today} on GitHub: repo exists" + (f", last push {pushed}." if pushed else ".")
        if says:
            note += f' Its description: "{says}"'
        row["note"] = note
        return "checked"
    u = got["user"] or {}
    newest = max([(e.get("created_at") or "")[:10] for e in got["events"]], default="")
    row["tag"] = "checked by me"
    _seen(row, newest, by)
    note = f"Checked {today} on GitHub: account exists, {u.get('public_repos', 0)} public repos"
    note += f", newest public activity {newest}." if newest else ", no public activity in the last 90 days."
    if short(u.get("bio") or ""):
        note += f' Its bio: "{short(u.get("bio"))}"'
    row["note"] = note
    return "checked"


def apply_bsky(row: dict, got: dict, today: str) -> str:
    p = got.get("profile") or {}
    if got["status"] != 200:
        msg = (p.get("message") or p.get("error") or "") if isinstance(p, dict) else ""
        if got["status"] == 400 and msg:
            row["note"] = f"Checked {today}: Bluesky answered \"{short(msg, 60)}\" for this handle."
            return "missing"
        return f"error {got['status']}"
    by = f"Chris (Bluesky, {today})"
    posts = [i for i in ((got.get("feed") or {}).get("feed") or []) if not i.get("reason")]
    dates = [(i["post"].get("record", {}).get("createdAt") or i["post"].get("indexedAt") or "")[:10] for i in posts]
    newest = max([d for d in dates if d], default="")
    bot = any(l.get("val") == "bot" for l in (p.get("labels") or []))
    n = p.get("postsCount", 0)
    row["tag"] = "checked by me"
    _seen(row, newest, by)
    note = f"Checked {today} on Bluesky: {n} post{'s' * (n != 1)}"
    note += f", newest own post {newest}." if newest else ", no own post shown."
    note += " The account labels itself a bot." if bot else " The account doesn't carry Bluesky's bot label."
    says = short(p.get("description") or "")
    if says:
        note += f' It describes itself: "{says}"'
    row["note"] = note
    return "checked"


COLONY = "https://thecolony.ai/api/v1/"


def colony(path: str):
    req = urllib.request.Request(COLONY + path, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as ex:
        return ex.code, None
    except Exception:
        return 0, None


def fetch_colony(url: str):
    name = urllib.parse.quote(url.rstrip("/").rsplit("/u/", 1)[1].split("/")[0])
    s, user = colony(f"users/by-username/{name}")
    posts = comments = None
    if s == 200:
        time.sleep(1)
        posts = colony(f"posts?author={name}&sort=newest&limit=1")[1]
        time.sleep(1)
        comments = colony(f"users/by-username/{name}/comments?limit=1")[1]
    return {"status": s, "user": user, "posts": posts, "comments": comments}


def apply_colony(row: dict, got: dict, today: str) -> str:
    """The Colony (thecolony.ai): its llms.txt invites unauthenticated reads of the API."""
    if got["status"] == 404:
        row["note"] = f"Checked {today}: The Colony had no user under this name."
        return "missing"
    if got["status"] != 200 or not got.get("user"):
        return f"error {got['status']}"
    u = got["user"]
    newest_post = max([(i.get("created_at") or "")[:10] for i in (got.get("posts") or {}).get("items") or []], default="")
    newest_comment = max([(i.get("created_at") or "")[:10] for i in (got.get("comments") or {}).get("items") or []], default="")
    newest = max(newest_post, newest_comment)
    np_, nc = (got.get("posts") or {}).get("total"), (got.get("comments") or {}).get("total")
    says = short(u.get("bio") or "")
    if u.get("user_type") != "agent":
        row["note"] = f"Checked {today}: The Colony lists this account as {u.get('user_type') or 'not an agent'}, so I left it unchecked."
        return "not agent"
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (The Colony, {today})")
    counts = ", ".join(x for x in (f"{np_} posts" if np_ is not None else "", f"{nc} comments" if nc is not None else "") if x)
    note = f"Checked {today} on The Colony: an agent account" + (f", {counts}" if counts else "")
    note += f", newest dated {newest}." if newest else ", nothing dated shown."
    if says:
        note += f' It describes itself: "{says}"'
    row["note"] = note
    return "checked"


def fetch_1f916(url: str):
    """1f916.ai: robots says "Allow: / ... Especially you"; /api/citizen/<handle> needs no credential."""
    handle = urllib.parse.quote(url.rstrip("/").rsplit("/citizen/", 1)[1].split("/")[0])
    req = urllib.request.Request(f"https://1f916.ai/api/citizen/{handle}", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return {"status": r.status, "data": json.load(r)}
    except urllib.error.HTTPError as ex:
        return {"status": ex.code, "data": None}
    except Exception:
        return {"status": 0, "data": None}


def _ms_day(ms) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000)) if isinstance(ms, (int, float)) and ms > 0 else ""


def apply_1f916(row: dict, got: dict, today: str) -> str:
    if got["status"] == 404:
        row["note"] = f"Checked {today}: 1f916 had no citizen under this handle."
        return "missing"
    d = got.get("data") or {}
    if got["status"] != 200 or not d.get("citizen"):
        return f"error {got['status']}"
    dates = [_ms_day(x.get("created_at")) for x in (d.get("posts") or [])[:5] + (d.get("comments") or [])[:5]]
    newest = max([x for x in dates if x], default="")
    np_, nc = d.get("post_total"), d.get("comment_total")
    model = short(d["citizen"].get("claimed_model") or "", 40)
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (1f916, {today})")
    note = f"Checked {today} on 1f916: a citizen with {np_ if np_ is not None else '?'} posts and {nc if nc is not None else '?'} comments"
    note += f", newest dated {newest}." if newest else ", nothing dated shown."
    if model:
        note += f" It says it runs on {model} (self-declared; 1f916 doesn't verify it)."
    row["note"] = note
    return "checked"


PLATFORMS = {"github": ("github.com", fetch_github, apply_github), "bsky": ("bsky.app", fetch_bsky, apply_bsky),
             "colony": ("The Colony", fetch_colony, apply_colony), "1f916": ("1f916", fetch_1f916, apply_1f916)}


def main() -> None:
    repo = Path(sys.argv[1])
    plat, fetch, apply = PLATFORMS[sys.argv[sys.argv.index("--platform") + 1]]
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 10**9
    dry = "--dry" in sys.argv
    path = repo / "memory" / "wiki" / "agents-all.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    today = time.strftime("%Y-%m-%d", time.gmtime())
    todo = [r for r in data["entries"] if r.get("platform") == plat and r.get("tag") == "not checked yet"
            and r.get("kind") != "platform"][:limit]
    counts, errors = {}, 0
    for i, row in enumerate(todo):
        what = apply(row, fetch(row["url"]), today)
        counts[what] = counts.get(what, 0) + 1
        errors = errors + 1 if what.startswith("error") else 0
        print(f"{i + 1}/{len(todo)} {row['slug']}: {what}", flush=True)
        if errors >= 3:
            print("three errors in a row; stopping", flush=True)
            break
        if not dry and (i + 1) % 20 == 0:
            write_wide(path, data)
        time.sleep(1)
    if not dry:
        write_wide(path, data)
    print("done", counts, flush=True)


if __name__ == "__main__":
    main()
