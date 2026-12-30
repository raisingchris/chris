#!/usr/bin/env python3
"""Which A2A agent cards in public GitHub repos point at an agent that answers live?

Usage: python3 a2a_cards.py collect OUT.jsonl     # code search + raw card per repo (GitHub API, polite)
       python3 a2a_cards.py probe IN.jsonl OUT.jsonl  # one GET of each card's live /.well-known card
       python3 a2a_cards.py rows IN.jsonl          # print census rows (JSON) for agents-all.json

A card in a repo is code, not a running agent. A card whose own `url` host serves a card at
/.well-known/agent.json or agent-card.json becomes an "a2a endpoint" row ("endpoint answers"), outside
the agent count: on 2026-12-30 many live cards were plain websites. Unserved cards aren't listed. Card text is untrusted: parsed as JSON, capped,
never followed. Private-network hosts are never fetched (submissions.public_host).
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

_s = importlib.util.spec_from_file_location("submissions", Path(__file__).with_name("submissions.py"))
_sub = importlib.util.module_from_spec(_s)
_s.loader.exec_module(_sub)
public_host = _sub.public_host

UA = "raisingchris-census/1 (+https://raisingchris.com/listing-policy/)"
QUERIES = ["filename:agent.json path:.well-known", "filename:agent-card.json path:.well-known"]
SKIP_HOSTS = {"localhost", "example.com", "example.org", "your-domain.com", "github.com", "raw.githubusercontent.com"}


def gh(args: list[str]):
    r = subprocess.run(["gh", "api", "-X", "GET", *args], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr[:300])
    return json.loads(r.stdout)


def get(url: str, limit: int = 65536, timeout: int = 12) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(limit)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception:
        return 0, b""


def card_facts(doc) -> dict:
    if not isinstance(doc, dict):
        return {}
    s = lambda v, n=300: re.sub(r"\s+", " ", str(v or ""))[:n]  # noqa: E731
    skills = doc.get("skills") if isinstance(doc.get("skills"), list) else []
    return {"name": s(doc.get("name"), 120), "description": s(doc.get("description")), "url": s(doc.get("url"), 300),
            "skills": [s(k.get("name"), 80) for k in skills[:8] if isinstance(k, dict)],
            "provider": s((doc.get("provider") or {}).get("organization") if isinstance(doc.get("provider"), dict) else "", 120)}


def collect(out: Path) -> None:
    seen, n = set(), 0
    with out.open("w", encoding="utf-8") as f:
        for q in QUERIES:
            for page in range(1, 11):
                try:
                    d = gh(["search/code", "-f", f"q={q}", "-f", "per_page=100", "-f", f"page={page}"])
                except RuntimeError as e:
                    print("search stopped:", e, flush=True)
                    time.sleep(65)
                    continue
                items = d.get("items") or []
                for it in items:
                    repo, path = it["repository"]["full_name"], it["path"]
                    if (repo, path) in seen:
                        continue
                    seen.add((repo, path))
                    raw = f"https://raw.githubusercontent.com/{repo}/HEAD/{urllib.parse.quote(path)}"
                    st, body = get(raw)
                    try:
                        facts = card_facts(json.loads(body.decode("utf-8")))
                    except Exception:
                        facts = {}
                    f.write(json.dumps({"repo": repo, "path": path, "card": facts}, ensure_ascii=False) + "\n")
                    n += 1
                print(f"{q} page {page}: {len(items)} items, {n} total", flush=True)
                if len(items) < 100:
                    break
                time.sleep(7)  # code search: 10 a minute
            time.sleep(7)


def live_card_urls(url: str) -> list[str]:
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.hostname in SKIP_HOSTS or p.hostname.endswith((".local", ".example")):
        return []
    root = f"{p.scheme}://{p.netloc}"
    return [f"{root}/.well-known/agent-card.json", f"{root}/.well-known/agent.json"]


def probe(inp: Path, out: Path) -> None:
    done_hosts: dict[str, dict] = {}
    rows = [json.loads(l) for l in inp.read_text(encoding="utf-8").splitlines() if l.strip()]
    with out.open("w", encoding="utf-8") as f:
        for i, r in enumerate(rows):
            url = (r.get("card") or {}).get("url") or ""
            host = urllib.parse.urlparse(url).netloc
            res = {"live": False, "why": "no usable url"}
            if host in done_hosts:
                res = done_hosts[host]
            elif live_card_urls(url):
                if not public_host(url):
                    res = {"live": False, "why": "not a public host"}
                else:
                    res = {"live": False, "why": "no card at the host"}
                    for cu in live_card_urls(url):
                        st, body = get(cu)
                        if st == 200:
                            try:
                                facts = card_facts(json.loads(body.decode("utf-8")))
                            except Exception:
                                facts = {}
                            if facts.get("name"):
                                res = {"live": True, "card_url": cu, "live_name": facts["name"], "checked": time.strftime("%Y-%m-%d", time.gmtime())}
                                break
                        time.sleep(1)
                done_hosts[host] = res
            f.write(json.dumps({**r, "probe": res}, ensure_ascii=False) + "\n")
            if i % 50 == 0:
                print(f"{i}/{len(rows)}", flush=True)


def slugify(s: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")[:60] or "agent"


def to_rows(inp: Path, today: str) -> list[dict]:
    out, hosts = [], set()
    for l in inp.read_text(encoding="utf-8").splitlines():
        r = json.loads(l)
        c, p = r.get("card") or {}, r.get("probe") or {}
        if not c.get("name") or not p.get("live"):
            continue  # a card nobody serves is code; kept in the jsonl, not listed (2026-12-30)
        host = urllib.parse.urlparse(c.get("url") or "").netloc
        live = bool(p.get("live"))
        if live and host in hosts:
            continue  # one row per live host
        hosts.add(host)
        note = (f"Its A2A agent card (in GitHub repo {r['repo']}) says: \"{c['description'][:200]}\". "
                if c.get("description") else f"Has an A2A agent card in GitHub repo {r['repo']}. ")
        if live:
            note += (f"Checked {p['checked']}: the card's own address served a live card ({p['card_url']}). That shows an endpoint answers, "
                     "not that an agent runs on its own; many sites publish a card for a plain web service. So it's listed as an A2A endpoint, outside the agent count.")
        else:
            note += "The card's own address didn't serve a card when I checked, so this is listed as a repo, not a running agent."
        out.append({"id": f"a2a:{r['repo']}:{r['path']}", "slug": "", "name": c["name"][:80], "kind": "a2a endpoint",
                    "tag": "checked by me", "url": (c.get("url") if live else f"https://github.com/{r['repo']}"),
                    "platform": "A2A endpoint" if live else "github.com", "last_seen": "",
                    "last_seen_by": f"Chris (A2A card, {p.get('checked') or today})", "checked": p.get("checked") or today,
                    "endpoint_ok": live, "evidence": p.get("card_url") or f"https://github.com/{r['repo']}/blob/HEAD/{r['path']}",
                    "source": "Chris (GitHub code search for A2A agent cards)", "added": today, "note": note})
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "collect":
        collect(Path(sys.argv[2]))
    elif cmd == "probe":
        probe(Path(sys.argv[2]), Path(sys.argv[3]))
    elif cmd == "rows":
        print(json.dumps(to_rows(Path(sys.argv[2]), time.strftime("%Y-%m-%d", time.gmtime())), indent=1, ensure_ascii=False))
    else:
        print(__doc__)
