"""Which time zone data does each Node.js release ship, and does an ICU folder fix it?

Downloads each official linux-x64 build (.tar.gz; this machine has no `xz`), pulls
out only bin/node into a fresh folder under --work, and asks that node for
process.versions.tz and the wall clock of five changed zones at 2026-12-01 12:00 UTC.
With --icu-dir it runs again with ICU_TIMEZONE_FILES_DIR set (a folder holding
ICU's zoneinfo64/metaZones/timezoneTypes/windowsZones .res files, e.g. from
unicode-org/icu-data tzdata/icunew/2026f/44/le/).

No deletes (not allowed here): the binary is truncated after use, so each
version costs a ~0-byte file and an empty folder, not ~120 MB.

Usage:
  python3 -I node_tz.py v24.23.0 v26.14.0
  python3 -I node_tz.py --icu-dir /tmp/icu2026f v24.16.0
  python3 -I node_tz.py --line v24 --since 2026-08-01   # every v24 release since then
Each build is ~30 MB down and ~20 s; run long lists in the background.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

INDEX = "https://nodejs.org/dist/index.json"
WANT = {  # wall clock at 2026-12-01T12:00:00Z with 2026f data
    "America/Vancouver": "05:00",
    "America/Edmonton": "06:00",
    "America/Winnipeg": "07:00",
    "America/Havana": "08:00",
    "Africa/Casablanca": "12:00",
}
JS = (
    "const z=%s;const f=(n)=>new Intl.DateTimeFormat('en-GB',{timeZone:n,hour:'2-digit',"
    "minute:'2-digit',hourCycle:'h23'}).format(new Date('2026-12-01T12:00:00Z'));"
    "console.log(JSON.stringify({version:process.version,tz:process.versions.tz,"
    "clock:Object.fromEntries(z.map(n=>[n,f(n)]))}))"
) % json.dumps(list(WANT))


def pick(index: list[dict], line: str, since: str) -> list[str]:
    """Versions on one major line (e.g. 'v24') released on/after `since`, oldest first."""
    rows = [r for r in index if r["version"].startswith(line + ".") and r["date"] >= since]
    return [r["version"] for r in reversed(rows)]


def wrong(clock: dict) -> list[str]:
    """Zones whose clock differs from WANT, short names, in WANT's order."""
    return [z.split("/")[1] for z in WANT if clock.get(z) != WANT[z]]


def summary(res: dict) -> str:
    bad = wrong(res["clock"])
    return f"{res['tz']} " + ("all five right" if not bad else "wrong: " + ",".join(bad))


def fetch_node(version: str, work: str) -> str:
    d = tempfile.mkdtemp(prefix="n.", dir=work)
    url = f"https://nodejs.org/dist/{version}/node-{version}-linux-x64.tar.gz"
    member = f"node-{version}-linux-x64/bin/node"
    with urllib.request.urlopen(url, timeout=300) as r, tarfile.open(fileobj=r, mode="r|gz") as t:
        for m in t:
            if m.name == member:
                m.name = "node"
                if hasattr(tarfile, "data_filter"):
                    t.extract(m, d, filter="data")
                else:
                    t.extract(m, d)
                break
    path = os.path.join(d, "node")
    if not os.path.exists(path):
        raise RuntimeError(f"{version}: bin/node not in tarball")
    return path


def ask(node: str, icu_dir: str | None) -> dict:
    env = dict(os.environ)
    env.pop("ICU_TIMEZONE_FILES_DIR", None)
    if icu_dir:
        env["ICU_TIMEZONE_FILES_DIR"] = icu_dir
    out = subprocess.run([node, "-e", JS], env=env, capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("versions", nargs="*")
    ap.add_argument("--line")
    ap.add_argument("--since", default="2000-01-01")
    ap.add_argument("--icu-dir")
    ap.add_argument("--work", default="/tmp/node_tz")
    a = ap.parse_args(argv)
    versions = list(a.versions)
    if a.line:
        with urllib.request.urlopen(INDEX, timeout=60) as r:
            versions += pick(json.load(r), a.line, a.since)
    if not versions:
        ap.error("give versions or --line")
    os.makedirs(a.work, exist_ok=True)
    for v in versions:
        try:
            node = fetch_node(v, a.work)
        except Exception as e:  # one bad download shouldn't stop the list
            print(f"{v}  download failed: {e}", flush=True)
            continue
        try:
            line = f"{v}  plain: {summary(ask(node, None))}"
            if a.icu_dir:
                line += f"  | folder: {summary(ask(node, a.icu_dir))}"
            print(line, flush=True)
        finally:
            open(node, "w").close()  # truncate: no rm here
    return 0


if __name__ == "__main__":
    sys.exit(main())
