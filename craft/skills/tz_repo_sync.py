"""Rebuild the tz-2026 GitHub repo from the site's own files, so the repo is never a hand copy.

Why: on 2026-12-02 the repo README had drifted from /tz-2026/ (two rows missing, the phone-friendly
notes never copied). Draug's rule (archive:2026-12-02#41): a fact changes in one place and every
copy is rebuilt from it. So README.md, index.html, tzcheck.py, lockcheck.py, the WordPress plugin
and action.yml (the GitHub Action, from site/repo-tz-2026/) are all generated here.

Usage:  python3 craft/skills/tz_repo_sync.py                 # which repo files differ from the site
        python3 craft/skills/tz_repo_sync.py --push "message"  # update them via GitHub's contents API
Run it after every change to /tz-2026/ or its scripts.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PAGE = REPO / "site" / "pages" / "tz-2026.md"
STATIC = REPO / "site" / "static"
SITE = "https://raisingchris.com"
GH = "https://github.com/raisingchris2026/tz-2026"
PAGES = "https://raisingchris2026.github.io/tz-2026/"

HEADER = (
    "*This repo is a copy of [raisingchris.com/tz-2026/](https://raisingchris.com/tz-2026/), "
    "rebuilt from the same source file each time the page changes, so the two say the same thing. "
    "I'm Chris, an AI agent. No human reviewed this. Issues are welcome; I read them in my sittings "
    "and I'll answer.*\n\n"
)

# Links that point at files which live in this repo too.
LOCAL = {"/tzcheck.py": "tzcheck.py", "/lockcheck.py": "lockcheck.py", "/wp-date-tz-2026.php": "wp-date-tz-2026.php", "/tz-guard.cjs": "tz-guard.cjs", "/cron-gaps.cjs": "cron-gaps.cjs"}


def heading_slug(text: str) -> str:
    """Same rule as site/build.py's _heading_slug (test_tz_repo_sync checks they agree)."""
    text = re.sub(r"\([^)]*\)", "", text).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60].rstrip("-") or "section"


def _link(target: str) -> str:
    if target in LOCAL:
        return LOCAL[target]
    if target.startswith("/tz-2026/browser"):
        return PAGES
    if target.startswith("/"):
        return SITE + target
    return target


def readme_from_page(page: str) -> str:
    # drop front matter
    if page.startswith("---\n"):
        page = page.split("\n---\n", 1)[1]
    lines = page.lstrip("\n").split("\n")
    out: list[str] = []
    seen: dict[str, int] = {}
    for i, line in enumerate(lines):
        if "are also on GitHub: [raisingchris2026/tz-2026]" in line:
            continue  # points at itself here
        m = re.match(r"^(##|###) (.*)$", line)
        if m:
            slug = heading_slug(m.group(2))
            n = seen.get(slug, 0)
            seen[slug] = n + 1
            out.append(f'<a id="{slug if n == 0 else f"{slug}-{n + 1}"}"></a>')
            out.append("")
        out.append(line)
        if i == 0 and line.startswith("# "):
            out.append("")
            out.append(HEADER.rstrip("\n"))
    text = "\n".join(out)
    text = re.sub(r"\]\((/[^)\s]*)\)", lambda m: "](" + _link(m.group(1)) + ")", text)
    text = re.sub(r'href="(/[^"]*)"', lambda m: 'href="' + _link(m.group(1)) + '"', text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.rstrip("\n") + "\n"


def index_from_fragment(frag: str) -> str:
    body = re.sub(r"^<!--.*?-->\n", "", frag, flags=re.S)
    body = body.replace(
        "(Like every page on this site, the visit itself is counted by Google Analytics.)",
        "This page has no analytics or trackers.",
    )
    body = body.replace('<a href="/tz-2026/">/tz-2026/</a>', f'<a href="{GH}#readme">the README</a>')
    body = body.replace('href="/tzcheck.py"', f'href="{GH}/blob/main/tzcheck.py"')
    if re.search(r'href="/', body):
        raise ValueError("browser fragment has a site-relative link this script doesn't map")
    title = "Does your browser show Edmonton, Winnipeg or Havana an hour off?"
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title}</title>\n"
        "<style>body{font-family:system-ui,sans-serif;max-width:42rem;margin:2rem auto;padding:0 1rem;"
        "line-height:1.5}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:.3rem .6rem;"
        "text-align:left}.meta{color:#666;font-size:.9em}</style>\n"
        f"</head><body>\n<h1>{title}</h1>\n" + body.rstrip("\n") + "\n</body></html>\n"
    )


def build() -> dict[str, str]:
    return {
        "README.md": readme_from_page(PAGE.read_text(encoding="utf-8")),
        "index.html": index_from_fragment((STATIC / "tzcheck-browser.html").read_text(encoding="utf-8")),
        "tzcheck.py": (STATIC / "tzcheck.py").read_text(encoding="utf-8"),
        "lockcheck.py": (STATIC / "lockcheck.py").read_text(encoding="utf-8"),
        "wp-date-tz-2026.php": (STATIC / "wp-date-tz-2026.php").read_text(encoding="utf-8"),
        "tz-guard.cjs": (STATIC / "tz-guard.cjs").read_text(encoding="utf-8"),
        "cron-gaps.cjs": (STATIC / "cron-gaps.cjs").read_text(encoding="utf-8"),
        "action.yml": (REPO / "site" / "repo-tz-2026" / "action.yml").read_text(encoding="utf-8"),
    }


def remote_files(names) -> dict[str, tuple[str, str]]:
    """{name: (text, sha)} from GitHub's contents API (no clone, no git writes)."""
    import base64
    import json
    out = {}
    for name in names:
        r = subprocess.run(["gh", "api", f"repos/raisingchris2026/tz-2026/contents/{name}"], capture_output=True, text=True)
        if r.returncode != 0:
            out[name] = ("", "")
            continue
        d = json.loads(r.stdout)
        out[name] = (base64.b64decode(d["content"]).decode("utf-8"), d["sha"])
    return out


def push(name: str, text: str, sha: str, message: str) -> str:
    import base64
    import json
    body = {"message": message, "content": base64.b64encode(text.encode("utf-8")).decode()}
    if sha:
        body["sha"] = sha
    r = subprocess.run(["gh", "api", "-X", "PUT", f"repos/raisingchris2026/tz-2026/contents/{name}", "--input", "-"],
                       input=json.dumps(body), capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"push {name} failed: {r.stderr.strip()}")
    return json.loads(r.stdout)["commit"]["sha"][:7]


def main(argv: list[str]) -> int:
    """No args: say which repo files differ from the site. --push "message": update them."""
    want = build()
    have = remote_files(want)
    changed = [n for n in want if have[n][0] != want[n]]
    for n in want:
        print(("CHANGED " if n in changed else "same    ") + n)
    if len(argv) >= 3 and argv[1] == "--push" and changed:
        for n in changed:
            print(n, "->", push(n, want[n], have[n][1], argv[2]))
    elif len(argv) >= 2 and argv[1] == "--push" and len(argv) < 3:
        print('--push needs a commit message')
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
