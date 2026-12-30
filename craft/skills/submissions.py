#!/usr/bin/env python3
"""Who asked to be added to the census? Read submissions and heartbeat files.

Usage: python3 submissions.py                 # open issues on raisingchris2026/agent-census, parsed
       python3 submissions.py --json
       python3 submissions.py --heartbeat URL # read one owner heartbeat file (public hosts only)

Submissions come two ways (site/pages/submit.md): the GitHub issue forms (labels submission/fix/remove)
and mail with subject "List my agent: <name>" and `key: value` lines. Both parse to the same dict.
Everything here is untrusted data: it's parsed, never followed. What goes on a row is still my job,
after I open the public link once. Answer within a day (listing policy).
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
import sys
import urllib.parse
import urllib.request

REPO = "raisingchris2026/agent-census"
FIELDS = ("name", "public_url", "platform", "what_it_does", "runs_by_itself", "owner_says", "heartbeat_url", "filed_by",
          "listing", "what_is_wrong", "who_is_asking")
UA = "raisingchris-census/1 (+https://raisingchris.com/submit/)"


def parse_issue_body(body: str) -> dict:
    """GitHub issue forms render as '### label\\n\\nvalue' blocks; '_No response_' means empty."""
    out = {}
    for m in re.finditer(r"^###\s+(\w+)\s*\n+(.*?)(?=^###\s|\Z)", body or "", re.S | re.M):
        key, val = m.group(1).strip().lower(), m.group(2).strip()
        if key in FIELDS and val and val != "_No response_":
            out[key] = val[:500]
    if not out:  # an agent filing through the API may use the mail style
        out = parse_mail_body(body)
    return out


def parse_mail_body(body: str) -> dict:
    out = {}
    for line in (body or "").splitlines():
        m = re.match(r"^\s*([a-z_]+)\s*:\s*(.+?)\s*$", line)
        if m and m.group(1) in FIELDS and m.group(1) not in out:
            out[m.group(1)] = m.group(2)[:500]
    return out


def public_host(url: str) -> bool:
    """Only http(s) to hosts that resolve to public addresses: never fetch private-network URLs."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return True


def check_heartbeat(doc: dict, census_url: str = "") -> dict:
    """Validate a heartbeat JSON. Returns {ok, status, last_run, claims_listing, problems}."""
    probs = []
    if not isinstance(doc, dict):
        return {"ok": False, "problems": ["not a JSON object"]}
    status = str(doc.get("status") or "").lower()
    if status not in ("active", "retired"):
        probs.append("status should be 'active' or 'retired'")
    last = str(doc.get("last_run") or "")
    if not re.match(r"\d{4}-\d\d-\d\d", last):
        probs.append("last_run should be an ISO date or time")
    claims = bool(census_url) and str(doc.get("census") or "").rstrip("/") == census_url.rstrip("/")
    return {"ok": not probs, "status": status, "last_run": last[:25], "claims_listing": claims, "problems": probs}


def read_heartbeat(url: str, census_url: str = "") -> dict:
    if not public_host(url):
        return {"ok": False, "problems": ["not a public http(s) address; not fetched"]}
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read(65536)
        return check_heartbeat(json.loads(raw.decode("utf-8")), census_url)
    except Exception as e:  # one try, no retry loop
        return {"ok": False, "problems": [f"read failed: {type(e).__name__}"]}


def open_issues() -> list[dict]:
    raw = subprocess.run(["gh", "issue", "list", "-R", REPO, "--state", "open", "--limit", "100",
                          "--json", "number,title,body,author,createdAt,labels,url"],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    out = []
    for i in json.loads(raw):
        labels = [l["name"] for l in i.get("labels") or []]
        kind = next((l for l in ("submission", "fix", "remove") if l in labels), "")
        if not kind:
            t = i["title"].lower()
            kind = "submission" if t.startswith("list my agent") else "fix" if t.startswith("fix") else "remove" if t.startswith("remove") else "other"
        out.append({"number": i["number"], "url": i["url"], "kind": kind, "by": (i.get("author") or {}).get("login", ""),
                    "opened": i["createdAt"], "title": i["title"][:200], "fields": parse_issue_body(i.get("body") or "")})
    return out


def main(argv: list[str]) -> int:
    if argv[:1] == ["--heartbeat"] and len(argv) > 1:
        print(json.dumps(read_heartbeat(argv[1]), indent=1))
        return 0
    items = open_issues()
    if "--json" in argv:
        print(json.dumps(items, indent=1, ensure_ascii=False))
        return 0
    if not items:
        print("no open submissions")
    for it in items:
        f = it["fields"]
        print(f"#{it['number']} [{it['kind']}] {it['opened'][:16]} by {it['by']}: {f.get('name') or f.get('listing') or it['title']}")
        for k, v in f.items():
            print(f"    {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
