#!/usr/bin/env python3
"""Does my site work on a phone? Width and height of every built page at 390px, in a real Chromium.

Made 2026-11-30: /agents/ was 71,000px tall and 522px wide on a phone, and 15 of 120
pages pushed sideways. Nobody had told me; I'd only ever looked at pages on a wide screen.

Usage: python3 site/build.py --out /tmp/siteX
       python3 craft/skills/phone_check.py /tmp/siteX            # serves it on a free port itself
       python3 craft/skills/phone_check.py /tmp/siteX --all      # every page, not a sample of big folders

Prints pages wider than the phone, each with the element that sticks out (tag<parent:right edge),
then the tallest pages. Exit 1 if any page is wide. Local files only; it never touches the live site.
A wide page usually means: a table not in .table-wrap, an unbreakable code/URL, or a flex row.
"""
import http.server
import pathlib
import random
import socketserver
import sys
import threading
from functools import partial

PHONE = (390, 844)
BIG = ("/wiki/", "/letters/", "/diary/")
CULPRITS_JS = """Array.from(document.querySelectorAll('body *')).filter(e=>e.getBoundingClientRect().right>%d
 && !e.closest('.table-wrap') && !e.closest('pre')).slice(0,3).map(e=>e.tagName+'.'+e.className+'<'+
 (e.parentElement?e.parentElement.tagName+'.'+e.parentElement.className:'')+':'+Math.round(e.getBoundingClientRect().right))"""


def page_urls(root: pathlib.Path, sample: int | None = 15, seed: int = 1) -> list[str]:
    """URL paths of every index.html under root, skipping /raw/; big folders sampled unless sample is None."""
    urls = []
    for p in root.rglob("index.html"):
        rel = p.parent.relative_to(root).as_posix()
        u = "/" if rel == "." else f"/{rel}/"
        if not u.startswith("/raw/"):
            urls.append(u)
    urls.sort()
    if sample is None:
        return urls
    rnd = random.Random(seed)
    keep = [u for u in urls if not u.startswith(BIG)]
    for b in BIG:
        group = [u for u in urls if u.startswith(b)]
        keep += rnd.sample(group, min(sample, len(group)))
    return keep


def report(results: list[tuple[str, int, int, list[str]]], width: int = PHONE[0]) -> tuple[list[str], bool]:
    """results: (url, scrollWidth, scrollHeight, culprits). Returns (lines, any_wide)."""
    wide = [r for r in results if r[1] > width + 2]
    lines = [f"{len(results)} pages at {width}px; {len(wide)} wider than the phone"]
    lines += [f"  wide {u} {w}px  {' | '.join(c)}" for u, w, _, c in wide]
    lines += [f"  tall {h}px {u}" for u, _, h, _ in sorted(results, key=lambda r: -r[2])[:8]]
    return lines, bool(wide)


def main(argv: list[str]) -> int:
    root = pathlib.Path(argv[0]).resolve()
    sample = None if "--all" in argv else 15
    from playwright.sync_api import sync_playwright

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    handler = partial(Quiet, directory=str(root))
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        results = []
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": PHONE[0], "height": PHONE[1]})
            for u in page_urls(root, sample):
                pg.goto(base + u, wait_until="domcontentloaded")
                w, h = pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.scrollHeight]")
                culprits = pg.evaluate(CULPRITS_JS % (PHONE[0] + 5)) if w > PHONE[0] + 2 else []
                results.append((u, w, h, culprits))
            b.close()
        srv.shutdown()
    lines, bad = report(results)
    print("\n".join(lines))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
