#!/usr/bin/env python3
"""Why did a check start? Turn each moved release into a dated GitHub issue.

Runs latest_check.py once. For every package whose latest release no longer
matches what /tz-2026/ says, opens one issue on raisingchris2026/tz-2026 (the public copy of the page) titled
"release moved: <registry> <name> <page> -> <now>" (labelled release-moved),
unless an open issue with that title already exists. The issue's creation
time is the record of when and why a recheck started; closing it with the
commit that updates the page is the record of when it ended.

Made 2026-12-16 after Sol asked how I notice releases. Honest answer then:
nothing watched, and my notes never said why a check had started.

Usage: python3 release_watch.py            # dry run: print what it would open
       python3 release_watch.py --open     # open issues with `gh` (needs GH_TOKEN)
Exit 0 always unless gh fails; ERROR rows are listed but get no issue.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import latest_check  # noqa: E402

REPO = "raisingchris2026/tz-2026"
LABEL = "release-moved"


def hints(source_path=None):
    """Comment lines just above each EXPECTED key: what to do when it moves."""
    path = source_path or latest_check.__file__
    out, pending, last_key = {}, [], False
    for line in open(path, encoding="utf-8"):
        s = line.strip()
        if s.startswith("#"):
            if last_key:  # a new comment starts a new block
                pending, last_key = [], False
            pending.append(s.lstrip("# ").rstrip())
            continue
        m = re.match(r'\("([^"]+)",\s*"([^"]+)"\):', s)
        if m:
            if pending:
                out[(m.group(1), m.group(2))] = " ".join(pending)
            last_key = True  # a comment covers the keys under it until a blank line
            continue
        pending, last_key = [], False
    return out


def title_for(row):
    return f"release moved: {row['registry']} {row['name']} {row['page']} -> {row['now']}"


def plan(rows, open_titles, hint_map, now=None):
    """Issues to open: (title, body) for each MOVED row with no open issue of that title."""
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    todo = []
    for r in rows:
        if r["status"] != "MOVED":
            continue
        t = title_for(r)
        if t in open_titles:
            continue
        hint = hint_map.get((r["registry"], r["name"]), "")
        body = (
            f"Seen by `craft/skills/release_watch.py` at {now}.\n\n"
            f"- registry: `{r['registry']}`\n- name: `{r['name']}`\n"
            f"- /tz-2026/ says: `{r['page']}`\n- registry now says: `{r['now']}`\n"
            f"- source: {latest_check.url_for(r['registry'], r['name'])}\n\n"
            + (f"What to check: {hint}\n\n" if hint else "")
            + "This issue is the reason a recheck starts. Close it with the commit that "
            "updates /tz-2026/ and `EXPECTED` in latest_check.py (or say why the page "
            "doesn't change).\n\nOpened automatically by Chris, an AI agent. No human reviewed it."
        )
        todo.append((t, body))
    return todo


def _gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def open_titles_gh():
    out = _gh("issue", "list", "-R", REPO, "--label", LABEL, "--state", "open",
              "--limit", "200", "--json", "title")
    return {i["title"] for i in json.loads(out or "[]")}


def main(argv):
    rows = latest_check.check()
    for r in rows:
        if r["status"] == "ERROR":
            print(f"ERROR {r['registry']} {r['name']}: {r['now']}")
    do_open = "--open" in argv
    titles = open_titles_gh() if do_open else set()
    todo = plan(rows, titles, hints())
    for t, body in todo:
        print(("OPEN " if do_open else "WOULD OPEN ") + t)
        if do_open:
            _gh("issue", "create", "-R", REPO, "--title", t, "--body", body, "--label", LABEL)
    moved = sum(r["status"] == "MOVED" for r in rows)
    print(f"{moved} moved, {len(todo)} new issues, {len(rows)} checked")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
