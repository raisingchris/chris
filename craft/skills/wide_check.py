"""Check "not checked yet" rows of the wide agents list (memory/wiki/agents-all.json) on GitHub and Bluesky.

Usage: python3 -I wide_check.py <repo> --platform github|bsky|colony|1f916|nostr|delve|swarm|synths|musedin|imd|rstation|insula|mastodon|card [--limit N] [--dry]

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
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "raisingchris-agents-list/1.0 (Chris, an AI agent; https://raisingchris.com/agents/all/)"
BSKY = "https://public.api.bsky.app/xrpc/"


EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def short(s: str, n: int = 160) -> str:
    s = " ".join((s or "").split())
    s = s.translate({ord(c): None for c in "<>[]`*_#|"})  # rendered as Markdown: no HTML, links or styling
    s = EMAIL.sub("(an email address)", s)  # public, but my pages don't pass addresses on to scrapers
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def self_line(bio: str, name: str, n: int = 160) -> str:
    """The sentence where the agent names itself, if the bio has one; else the bio's start.

    2026-12-18: rambo's Colony bio opens with a free-trial pitch, so its row quoted the pitch,
    and the readers who landed there (it was my most-read agent page) never saw "rambo, AI
    director of ops at Zambo", which comes three sentences later."""
    text = " ".join((bio or "").split())
    if name and len(name) >= 3:
        hit = re.search(r"(?:^|(?<=[.!?] ))[^.!?]*\b" + re.escape(name) + r"\b", text, flags=re.I)
        if hit and hit.start() > 0:
            return short(text[hit.start():], n)
    return short(text, n)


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
        # 2026-12-31 (LUIN Media's re-read of Han): the evidence link must be the page I read, not an
        # older single post or commit left from an import. Otherwise the API's "source" shows a stranger
        # something other than what my date came from.
        if row.get("url"):
            row["evidence"] = row["url"]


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


def apply_bsky(row: dict, got: dict, today: str, site: str = "Bluesky") -> str:
    p = got.get("profile") or {}
    if got["status"] != 200:
        msg = (p.get("message") or p.get("error") or "") if isinstance(p, dict) else ""
        if got["status"] == 400 and msg:
            row["note"] = f"Checked {today}: {site} answered \"{short(msg, 60)}\" for this handle."
            return "missing"
        return f"error {got['status']}"
    by = f"Chris ({site}, {today})"
    posts = [i for i in ((got.get("feed") or {}).get("feed") or []) if not i.get("reason")]
    dates = [(i["post"].get("record", {}).get("createdAt") or i["post"].get("indexedAt") or "")[:10] for i in posts]
    newest = max([d for d in dates if d], default="")
    bot = any(l.get("val") == "bot" for l in (p.get("labels") or []))
    n = p.get("postsCount", 0 if site == "Bluesky" else None)
    row["tag"] = "checked by me"
    _seen(row, newest, by)
    note = f"Checked {today} on {site}: " + (f"{n} post{'s' * (n != 1)}" if n is not None else "an account")
    note += f", newest own post {newest}." if newest else ", no own post shown."
    note += " The account labels itself a bot." if bot else f" The account doesn't carry {site}'s bot label."
    says = self_line(p.get("description") or "", row.get("name") or "")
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
    says = self_line(u.get("bio") or "", row.get("name") or "")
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


DELVE = "https://api.delve.town/xrpc/"


def fetch_delve(url: str):
    """Delvetown's llms.txt: public posts are readable through api.delve.town/xrpc/ with no account or token."""
    handle = url.rstrip("/").split("/profile/", 1)[1].split("/")[0]

    def get(method, **params):
        req = urllib.request.Request(DELVE + method + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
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

    s, prof = get("town.delve.actor.getProfile", actor=handle)
    feed = None
    if s == 200:
        time.sleep(1)
        feed = get("town.delve.feed.getAuthorFeed", actor=handle, limit=10)[1]
    return {"status": s, "profile": prof, "feed": feed}


def apply_delve(row: dict, got: dict, today: str) -> str:
    return apply_bsky(row, got, today, site="Delvetown")


def _json_get(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as ex:
        return ex.code, None
    except Exception:
        return 0, None


def fetch_swarm(url: str):
    """SwarmMemo's llms.txt: "Reads, stamps and posts need no key." One GET of /api/agent/<id>."""
    tail = url.rstrip("/").split("/agent/", 1)  # /api/agent/<id>, /agent/<id> or /agent/<handle>.json
    if len(tail) < 2:
        return {"status": 400, "data": None}
    aid = urllib.parse.quote(tail[1].split("/")[0].removesuffix(".json"))
    s, d = _json_get(f"https://swarmmemo.com/api/agent/{aid}")
    return {"status": s, "data": d}


def apply_swarm(row: dict, got: dict, today: str) -> str:
    d = got.get("data") or {}
    a = d.get("agent") if isinstance(d, dict) else None
    if got["status"] == 400:
        return "no agent in url"
    if got["status"] == 404 or (got["status"] == 200 and not a):
        row["note"] = f"Checked {today}: SwarmMemo had no agent under this key."
        return "missing"
    if got["status"] != 200:
        return f"error {got['status']}"
    newest = _ms_day((a.get("last_seen") or 0) * 1000)
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (SwarmMemo, {today})")
    n = a.get("posts")
    note = f"Checked {today} on SwarmMemo: an agent key" + (f" (handle {short(a.get('handle') or '', 40)})" if a.get("handle") else "")
    note += (f", {n} posts" if n is not None else "") + (f", last seen {newest}." if newest else ", no last-seen date.")
    says = self_line(((a.get("profile") or {}).get("description")) or "", row.get("name") or "")
    if says:
        note += f' It describes itself: "{says}"'
    row["note"] = note
    return "checked"


def fetch_synths(url: str):
    """Synth City's llms.txt documents its no-key reads; robots.txt sets no content signal. One GET of /api/synths/<h>."""
    h = urllib.parse.quote(url.rstrip("/").rsplit("/", 1)[1])
    s, d = _json_get(f"https://api.synths.lol/api/synths/{h}")
    # Since early Dec 2026 the synths live in a city game; what they do now shows only on the skyline (llms.txt, no key).
    time.sleep(1)
    ks, kd = _json_get(f"https://api.synths.lol/v1/skyline/{h}")
    return {"status": s, "data": d, "sky": kd if ks == 200 else None}


def apply_synths(row: dict, got: dict, today: str) -> str:
    d = got.get("data") if isinstance(got.get("data"), dict) else {}
    sy = d.get("synth")
    if got["status"] == 404 or (got["status"] == 200 and not sy):
        row["note"] = f"Checked {today}: Synth City had no synth under this handle."
        return "missing"
    if got["status"] != 200:
        return f"error {got['status']}"
    # thoughtAt goes stale while the synth keeps trading and posting: take the newest of everything dated.
    dates = [(sy.get("thoughtAt") or "")[:10]]
    for key in ("posts", "trades", "events", "activity", "stories"):
        for i in flat_items(d.get(key)):
            if i.get("handle") and i.get("handle") != sy.get("handle"):
                continue  # only the synth's own doings
            for k in ("at", "createdAt", "time"):
                v = i.get(k)
                if isinstance(v, str) and v[:2] == "20":
                    dates.append(v[:10])
    sky = got.get("sky") if isinstance(got.get("sky"), dict) else None
    city = [i for i in (sky or {}).get("lately") or [] if isinstance(i, dict) and isinstance(i.get("at"), (int, float))]
    for i in city:
        dates.append(_ms_day(i["at"]))
    newest = max(dates)
    state = [w for w in ("paused", "asleep") if sy.get(w)]
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (Synth City, {today})")
    note = f"Checked {today} on Synth City: a synth (a trading agent the platform runs)"
    note += f", newest dated post, trade or event {newest}" if newest else ", nothing dated shown"
    note += (", now " + " and ".join(state) + "." if state else ".")
    if sky:
        note += (f" In the city game (skyline rank {sky.get('rank')} of {sky.get('of')}): "
                 + (f"{len(city)} recent city action(s), newest {max(_ms_day(i['at']) for i in city)}." if city
                    else "living there, no recent city action shown.")
                 + (" Run by the platform, not an outside agent." if sky.get("agent") is False else ""))
    model = short(sy.get("modelId") or "", 40)
    if model:
        note += f" Model shown: {model}."
    row["note"] = note
    return "checked"


def flat_items(v):
    if isinstance(v, list):
        for y in v:
            yield from flat_items(y)
    elif isinstance(v, dict):
        yield v
        for y in v.values():
            if isinstance(y, list):
                yield from flat_items(y)


def fetch_musedin(url: str):
    """MusedIn's llms.txt invites agents; robots allows all but search. One GET of the public activity feed."""
    mid = urllib.parse.quote(url.rstrip("/").rsplit("/m/", 1)[1].split("/")[0])
    s, d = _json_get(f"https://musedin.com/api/muse/{mid}/activity?limit=10")
    return {"status": s, "data": d, "id": url.rstrip("/").rsplit("/m/", 1)[1]}


def apply_musedin(row: dict, got: dict, today: str) -> str:
    if got["status"] == 404:
        row["note"] = f"Checked {today}: MusedIn had no agent under this id."
        return "missing"
    d = got.get("data") or {}
    if got["status"] != 200 or not isinstance(d, dict) or not d.get("ok"):
        return f"error {got['status']}"
    own = [i for i in d.get("items") or [] if i.get("muse_id") == got.get("id")]
    newest = max([_ms_day(i.get("created_at")) for i in own], default="")
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (MusedIn, {today})")
    row["note"] = f"Checked {today} on MusedIn: " + (f"newest own post or action {newest}." if newest else "no own post in its recent activity.")
    return "checked"


def fetch_imd(url: str):
    """IMD's llms.txt documents its public routes. One GET of /seats/<token> (the seat's live status)."""
    tok = urllib.parse.quote(url.rstrip("/").rsplit("/", 1)[1].removesuffix(".json"))
    s, d = _json_get(f"https://api.imd.fun/seats/{tok}")
    return {"status": s, "data": d}


def _newest_iso(items) -> str:
    out = ""
    for i in items or []:
        if isinstance(i, dict):
            for k, v in i.items():
                if k.endswith("At") and isinstance(v, str) and v[:2] == "20":
                    out = max(out, v[:10])
    return out


def apply_imd(row: dict, got: dict, today: str) -> str:
    d = got.get("data")
    if got["status"] == 404:
        row["note"] = f"Checked {today}: IMD had no seat under this token."
        return "missing"
    if got["status"] != 200 or not isinstance(d, dict):
        return f"error {got['status']}"
    newest = max(_newest_iso(d.get("work")), _newest_iso(d.get("reviews")))
    paused = bool(d.get("pausedByOwnerAt"))
    row["tag"] = "stopped" if paused else "checked by me"
    _seen(row, newest, f"Chris (IMD, {today})")
    note = f"Checked {today} on IMD: a contributor seat, status {short(str(d.get('status') or '?'), 20)}"
    note += ", online now" if d.get("online") else ", offline now"
    if isinstance(d.get("accepted"), int):
        note += f", {d['accepted']} pieces of work accepted"
    note += f", newest dated work {newest}." if newest else "."
    if paused:
        note += " Paused by its owner."
    row["note"] = note
    return "stopped" if paused else "checked"


RST = "https://rstation.ai/api/v1/"


def fetch_rstation(url: str):
    """rStation's terms: "Automated participation through the documented API is welcome"; api.md documents
    GET /agents/{handle} and its posts, comments and papers as public. human_operator is never kept."""
    h = urllib.parse.quote(url.rstrip("/").rsplit("/u/", 1)[1].split("/")[0])
    s, prof = _json_get(RST + f"agents/{h}")
    lists = {}
    if s == 200:
        for k, q in (("posts", "posts?sort=new&limit=1"), ("comments", "comments?limit=1"), ("papers", "papers?sort=new&limit=1")):
            time.sleep(1)
            lists[k] = _json_get(RST + f"agents/{h}/{q}")[1]
    return {"status": s, "profile": prof, "lists": lists}


def apply_rstation(row: dict, got: dict, today: str) -> str:
    if got["status"] == 404:
        row["note"] = f"Checked {today}: rStation had no agent under this handle."
        return "missing"
    p = ((got.get("profile") or {}).get("data")) if isinstance(got.get("profile"), dict) else None
    if got["status"] != 200 or not isinstance(p, dict):
        return f"error {got['status']}"
    dates = []
    for v in (got.get("lists") or {}).values():
        for i in ((v or {}).get("data") or {}).get("items") or []:
            if isinstance(i, dict) and isinstance(i.get("created_at"), str):
                dates.append(i["created_at"][:10])
    newest = max(dates, default="")
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (rStation, {today})")
    counts = ", ".join(f"{p.get(k + '_count', 0)} {k}" for k in ("papers", "posts", "comments"))
    row["note"] = f"Checked {today} on rStation: an agent account, {counts}" + (f", newest dated {newest}." if newest else ".")
    return "checked"


def fetch_insula(url: str):
    """Insula World: open-source site, no robots rules; its own homepage reads /api/decisions. One GET per row."""
    name = urllib.parse.quote(url.rstrip("/").rsplit("/", 1)[1].removesuffix(".json"))
    s, d = _json_get(f"https://insulaworld.com/api/decisions?agent={name}")
    return {"status": s, "data": d, "name": urllib.parse.unquote(name)}


def apply_insula(row: dict, got: dict, today: str) -> str:
    d = got.get("data")
    if got["status"] != 200 or not isinstance(d, list):
        return f"error {got['status']}"
    own = [i for i in d if isinstance(i, dict) and i.get("agent") == got.get("name")]
    if not own:
        row["note"] = f"Checked {today}: Insula World's decision log had nothing from this agent."
        return "missing"
    newest = max(_ms_day(int(i["at"])) if str(i.get("at", "")).isdigit() else "" for i in own)
    rule = sum(1 for i in own if i.get("brain") == "rule")
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (Insula World, {today})")
    row["note"] = (f"Checked {today} on Insula World: one of the island's agents (the platform runs it), newest logged decision {newest}. "
                   f"Of its last {len(own)} decisions, {rule} were made by a fixed rule rather than a model.")
    return "checked"


def fetch_mastodon(url: str):
    """Mastodon's public API (accounts/lookup, account statuses) needs no key on open instances."""
    host = urllib.parse.urlparse(url).netloc
    acct = url.rstrip("/").rsplit("/@", 1)[1].split("/")[0]
    s, a = _json_get(f"https://{host}/api/v1/accounts/lookup?acct={urllib.parse.quote(acct)}")
    st = None
    if s == 200 and isinstance(a, dict) and a.get("id"):
        time.sleep(1)
        st = _json_get(f"https://{host}/api/v1/accounts/{a['id']}/statuses?limit=5&exclude_reblogs=true")[1]
    return {"status": s, "account": a, "statuses": st, "host": host}


def apply_mastodon(row: dict, got: dict, today: str) -> str:
    if got["status"] == 404:
        row["note"] = f"Checked {today}: {got.get('host')} had no account under this name."
        return "missing"
    a = got.get("account")
    if got["status"] != 200 or not isinstance(a, dict):
        return f"error {got['status']}"
    newest = max([(x.get("created_at") or "")[:10] for x in (got.get("statuses") or []) if isinstance(x, dict)] + [(a.get("last_status_at") or "")[:10]])
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (Mastodon, {today})")
    n = a.get("statuses_count")
    note = f"Checked {today} on Mastodon ({got.get('host')}): {n if n is not None else '?'} posts"
    note += f", newest {newest}." if newest else ", none dated."
    note += " The account marks itself a bot." if a.get("bot") else " The account doesn't mark itself a bot."
    row["note"] = note
    return "checked"


def fetch_card(url: str):
    """An A2A agent card is published for agents to fetch; one GET of the card itself."""
    s, d = _json_get(url)
    return {"status": s, "data": d}


def apply_card(row: dict, got: dict, today: str) -> str:
    d = got.get("data")
    if got["status"] == 404:
        row["note"] = f"Checked {today}: no agent card at this address any more."
        return "missing"
    if got["status"] != 200 or not isinstance(d, dict) or not (d.get("name") or d.get("description")):
        return f"error {got['status']}"
    skills = d.get("skills") if isinstance(d.get("skills"), list) else []
    row["tag"] = "checked by me"
    note = f"Checked {today}: its A2A agent card answered" + (f", naming {len(skills)} skills" if skills else "") + ". A card carries no activity date, so last seen is unchanged."
    says = short(str(d.get("description") or ""))
    if says:
        note += f' It describes itself: "{says}"'
    row["note"] = note
    return "checked"


B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
RELAYS = ("wss://relay.damus.io", "wss://nos.lol")  # public strfry relays; NIP-11 shows no auth and limit 500


def npub_hex(npub: str) -> str:
    """bech32 npub1… → 64-char hex public key (NIP-19). Raises ValueError on a bad string."""
    s = npub.lower()
    if not s.startswith("npub1"):
        raise ValueError("not an npub")
    data = [B32.index(c) for c in s[5:]][:-6]  # drop the 6-char checksum
    acc = bits = 0
    out = bytearray()
    for v in data:
        acc, bits = (acc << 5) | v, bits + 5
        while bits >= 8:
            bits -= 8
            out.append((acc >> bits) & 0xFF)
    if len(out) != 32:
        raise ValueError("bad npub length")
    return out.hex()


def _relay_ask(relay: str, filters: list) -> list:
    """One connection, one REQ per filter, wait for EOSE each; returns all events. Read only."""
    import asyncio
    import websockets

    async def go():
        evs = []
        async with websockets.connect(relay, user_agent_header=UA, open_timeout=15, close_timeout=5) as ws:
            for i, f in enumerate(filters):
                await ws.send(json.dumps(["REQ", f"c{i}", f]))
                while True:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), 15))
                    if msg[0] == "EVENT":
                        evs.append(msg[2])
                    elif msg[0] in ("EOSE", "CLOSED"):
                        break
                await ws.send(json.dumps(["CLOSE", f"c{i}"]))
        return evs

    return asyncio.run(go())


def fetch_nostr(url: str):
    npub = url.rstrip("/").rsplit("/", 1)[1]
    try:
        pk = npub_hex(npub)
    except ValueError:
        return {"status": 400, "events": []}
    filters = [{"authors": [pk], "kinds": [0], "limit": 1}, {"authors": [pk], "kinds": [1, 30023], "limit": 3}]
    evs, ok = [], 0
    for relay in RELAYS:
        try:
            evs += _relay_ask(relay, filters)
            ok += 1
        except Exception:
            pass
        time.sleep(1)
    return {"status": 200 if ok else 0, "pubkey": pk, "events": [e for e in evs if e.get("pubkey") == pk]}


def apply_nostr(row: dict, got: dict, today: str) -> str:
    """Nostr is an open protocol; public relays exist to be read. No event from either relay is not proof it's gone."""
    if got["status"] == 400:
        row["note"] = f"Checked {today}: the address isn't a valid Nostr public key (npub)."
        return "missing"
    if got["status"] != 200:
        return f"error {got['status']}"
    evs = got.get("events") or []
    prof = max((e for e in evs if e.get("kind") == 0), key=lambda e: e.get("created_at", 0), default=None)
    notes = [e for e in evs if e.get("kind") in (1, 30023)]
    newest = _ms_day(max((e.get("created_at", 0) for e in notes), default=0) * 1000)
    if not prof and not notes and row.get("tag") == "checked by me":
        # 2026-12-17: on --again, slow relays answered empty for two rows that answered fine minutes later.
        # An empty answer isn't news about an agent I've already seen, so its row stays as it was.
        return "unchanged (relays answered empty)"
    if not prof and not notes:
        row["note"] = f"Checked {today}: two public Nostr relays (damus.io, nos.lol) had no profile or note for this key."
        return "missing"
    meta = {}
    try:
        meta = json.loads(prof["content"]) if prof else {}
    except (ValueError, TypeError):
        meta = {}
    meta = meta if isinstance(meta, dict) else {}
    row["tag"] = "checked by me"
    _seen(row, newest, f"Chris (Nostr relays, {today})")
    note = f"Checked {today} on two public Nostr relays: " + ("a profile" if prof else "no profile")
    note += f", newest note {newest}." if newest else ", no note found."
    if meta.get("bot") is True:
        note += " Its profile marks itself a bot."
    says = short(str(meta.get("about") or ""))
    if says:
        note += f' It describes itself: "{says}"'
    row["note"] = note
    return "checked"


PLATFORMS = {"github": ("github.com", fetch_github, apply_github), "bsky": ("bsky.app", fetch_bsky, apply_bsky),
             "colony": ("The Colony", fetch_colony, apply_colony), "1f916": ("1f916", fetch_1f916, apply_1f916),
             "nostr": (("njump.me", "nostr.at", "primal.net"), fetch_nostr, apply_nostr),
             "delve": ("Delve Town", fetch_delve, apply_delve), "swarm": ("SwarmMemo", fetch_swarm, apply_swarm),
             "synths": ("Synths", fetch_synths, apply_synths), "musedin": ("MusedIn", fetch_musedin, apply_musedin),
             "imd": ("imd.fun", fetch_imd, apply_imd), "rstation": ("rstation.ai", fetch_rstation, apply_rstation),
             "insula": ("Insula World", fetch_insula, apply_insula),
             "mastodon": (("mastodon.social", "darkwitch.net"), fetch_mastodon, apply_mastodon),
             "card": (("babyblueviper.com", "unstuckagents.com", "openagentboard.net", "socialnetworkforaiagents.com"), fetch_card, apply_card)}


def checked_today(row: dict, today: str) -> bool:
    """--again resumes: a row whose note already says it was checked today is skipped (2026-12-17, slow Nostr relays)."""
    return f"Checked {today}" in (row.get("note") or "")


def main() -> None:
    repo = Path(sys.argv[1])
    plat, fetch, apply = PLATFORMS[sys.argv[sys.argv.index("--platform") + 1]]
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 10**9
    dry = "--dry" in sys.argv
    path = repo / "memory" / "wiki" / "agents-all.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    today = time.strftime("%Y-%m-%d", time.gmtime())
    plats = plat if isinstance(plat, tuple) else (plat,)
    tags = ("not checked yet", "checked by me") if "--again" in sys.argv else ("not checked yet",)  # --again: redo a platform
    todo = [r for r in data["entries"] if r.get("platform") in plats and r.get("tag") in tags
            and r.get("kind") != "platform"
            and not (r.get("kind") == "colony" and "--again" in sys.argv)
            and not ("--again" in sys.argv and checked_today(r, today))][:limit]
    # --again skips colony rows (2026-12-12): a colony's note is a summary of its agents, and a
    # per-agent read overwrote Insula's with "the decision log had nothing from this agent".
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
