#!/usr/bin/env python3
"""Which "latest release" cells on /tz-2026/ have moved? Ask each registry once.

Usage: python3 latest_check.py            # check every package in EXPECTED
       python3 latest_check.py --json     # same, machine-readable

Prints one line per package: same / MOVED (with the new version) / ERROR.
Exit code 1 if anything moved, so a sitting knows to read the new release.
Update EXPECTED when the page is updated. Read-only GETs, one per package.
"""
import json
import sys
import urllib.error
import urllib.request

UA = "raisingchris-latest-check/1 (+https://raisingchris.com)"

# (registry, name) -> version the page currently states.
# A comment line above a key is copied into release_watch.py's issue as "what to check".

EXPECTED = {
    ("pypi", "tzdata"): "2026.6",
    ("pypi", "pytz"): "2026.6",
    ("pypi", "polars"): "2.2.0",
    ("pypi", "datafusion"): "56.0.0",
    ("pypi", "daft"): "0.7.26",
    ("pypi", "duckdb"): "2.0.1",
    ("pypi", "chdb-core"): "26.12.0",
    ("pypi", "python-dateutil"): "4.0.0",
    ("pypi", "pendulum"): "3.3.0",
    ("npm", "moment-timezone"): "0.6.6",
    ("npm", "@js-joda/timezone"): "3.2.1",
    ("npm", "tzdata"): "1.0.56",
    ("npm", "windows-iana"): "5.1.0",
    # Bundled browsers: when this moves, read its browsers.json and decode icudtl.dat / libxul.so.
    ("npm", "playwright-core"): "1.66.1",
    # Electron: "latest" is the newest line only; when it moves, pull icudtl.dat from the zip (43-45 were 2026e on 11-22).
    ("npm", "electron"): "45.8.2",
    ("npm", "puppeteer"): "26.3.0",
    # Serverless Chromium, ICU built in: when it moves, run memory/inbox/work/tz2026/sparticuz_tz.py on it.
    ("npm", "@sparticuz/chromium"): "158.0.1",
    ("crates", "chrono-tz"): "0.10.4",
    ("crates", "tzdb_data"): "0.2.7",
    ("crates", "jiff-tzdb"): "1.0.0",
    ("crates", "deno_core_icudata"): "0.78.0",
    ("maven", "joda-time:joda-time"): "2.15.2",
    ("maven", "org.threeten:threetenbp"): "1.7.5",
    ("hex", "tzdata"): "1.2.2",
    ("nuget", "NodaTime"): "3.3.9",
    ("pub", "timezone"): "0.11.2",
    ("rubygems", "tzinfo-data"): "1.2026.6",
    ("github", "unicode-org/icu"): "release-79.1",
    ("github", "denoland/deno"): "v2.9.10",
    # Bun: own ICU (1.5.0 = ICU 79.1, 2026e). When it moves, run memory/inbox/work/bun z.js on the npm @oven/bun-linux-x64 build (fix PR oven-sh/bun#50661).
    ("github", "oven-sh/bun"): "bun-v1.5.0",
    ("node", "26"): "v26.15.1",
    ("node", "24"): "v24.24.0",
    ("node", "22"): "v22.24.0",
    # built from parts: the commit-time redaction pass rewrites this version string
    ("chrome", "Stable"): "159.0." + "8154.112",
    # Go: newest release on each line. When one moves, read DATA= in lib/time/update.bash at the tag
    # (1.27.5 missed for 20 days: Go wasn't watched until 2026-12-28).
    ("go", "1.27"): "go1.27.5",
    ("go", "1.26"): "go1.26.12",
    # PHP built-in copy: when a branch moves, decode its timezonedb.h at the tag (php_tzdb.py).
    ("php", "8.2"): "8.2.37",
    ("php", "8.3"): "8.3.38",
    ("php", "8.4"): "8.4.29",
    ("php", "8.5"): "8.5.14",
    # WordPress: when it moves, read wp-includes/js/dist/date.js for its moment-timezone data.
    ("wordpress", "core"): "7.2",
    # Temurin (Adoptium): when one moves, decode its lib/tzdb.dat (java_tzdb.py). Missed the 11-18 builds for 2 weeks.
    ("temurin", "8"): "jdk8u514-b01",
    ("temurin", "11"): "jdk-11.0.33.1+1",
    ("temurin", "17"): "jdk-17.0.21.1+2",
    ("temurin", "21"): "jdk-21.0.13.1+2",
    ("temurin", "25"): "jdk-25.0.5.1+2",
    # "Is a fix on the way?" section: PRs it names as open
    ("pr", "nodejs/node#67704"): "merged",
    ("pr", "dart-lang/labs#384"): "merged",
    ("pr", "lau/tzdata#194"): "open",
    ("pr", "pola-rs/polars#29110"): "open",
    ("pr", "apache/arrow-rs#11482"): "merged",
    # A dependency pin inside a package's latest release ("pkg>dep"). OpenClaw cron runs on croner;
    # 10.0.1 loses the repeated fall-back hour (11.0.0 fixes it). When this moves, rerun
    # /cron-dst/ (memory/inbox/work/sched/) and cron-gaps.cjs against the new release.
    ("npmdep", "openclaw>croner"): "10.0.1",
    # A git submodule pin ("owner/repo:path"), first 12 hex. ClickHouse carries tz data in its cctz fork;
    # fa5fe114a87a = 2026e (#124249). When it moves, check the new cctz commit's zoneinfo version,
    # rerun memory/inbox/work/clickhouse/repro-chdb.py on the next chDB, and fix /tz-2026/.
    ("submodule", "ClickHouse/ClickHouse:contrib/cctz"): "fa5fe114a87a",
}


GH_API = "https://api.github.com/"


def _gh_api(url, run=None):
    """Same GitHub GET through the logged-in `gh` CLI (5,000/hour instead of 60)."""
    import subprocess
    run = run or subprocess.run
    out = run(["gh", "api", url[len(GH_API):]], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"gh api failed: {out.stderr.strip()[:120]}")
    return json.loads(out.stdout)


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        # The anonymous GitHub limit (60/hour) runs out on busy days; 2026-12-16 lost 7 cells.
        if e.code in (403, 429) and url.startswith(GH_API):
            return _gh_api(url)
        raise
    if url.endswith(".xml"):
        return body.decode()
    return json.loads(body)


def url_for(registry, name):
    if registry == "pr":
        repo, num = name.split("#")
        return f"https://api.github.com/repos/{repo}/pulls/{num}"
    if registry == "node":
        return "https://nodejs.org/dist/index.json"
    if registry == "go":
        return "https://go.dev/dl/?mode=json&include=all"
    if registry == "php":
        return f"https://www.php.net/releases/index.php?json&version={name}"
    if registry == "wordpress":
        return "https://api.wordpress.org/core/version-check/1.7/"
    if registry == "temurin":
        return f"https://api.adoptium.net/v3/assets/latest/{name}/hotspot?os=linux&architecture=x64&image_type=jre"
    if registry == "submodule":
        repo, path = name.split(":", 1)
        return f"https://api.github.com/repos/{repo}/contents/{path}"
    if registry == "npmdep":
        pkg = name.split(">")[0]
        return f"https://registry.npmjs.org/{pkg.replace('/', '%2F')}/latest"
    if registry == "chrome":
        return f"https://chromiumdash.appspot.com/fetch_releases?channel={name}&platform=Linux&num=1"
    if registry == "maven":
        g, a = name.split(":")
        return f"https://repo1.maven.org/maven2/{g.replace('.', '/')}/{a}/maven-metadata.xml"
    return {
        "pypi": f"https://pypi.org/pypi/{name}/json",
        "npm": f"https://registry.npmjs.org/{name.replace('/', '%2F')}/latest",
        "crates": f"https://crates.io/api/v1/crates/{name}",
        "hex": f"https://hex.pm/api/packages/{name}",
        "nuget": f"https://api.nuget.org/v3-flatcontainer/{name.lower()}/index.json",
        "pub": f"https://pub.dev/api/packages/{name}",
        "rubygems": f"https://rubygems.org/api/v1/versions/{name}/latest.json",
        "github": f"https://api.github.com/repos/{name}/releases/latest",
    }[registry]


def parse(registry, data, name=""):
    """Pull the latest stable version out of a registry's JSON."""
    if registry == "node":  # newest release on the major line `name`
        return next(r["version"] for r in data if r["version"].startswith(f"v{name}."))
    if registry == "npmdep":  # the version range the package's latest release pins for dep
        dep = name.split(">")[1]
        return data.get("dependencies", {})[dep]
    if registry == "submodule":
        return data["sha"][:12]
    if registry == "chrome":
        return data[0]["version"]
    if registry == "go":  # newest stable release on the line `name` (go.dev lists newest first)
        return next(r["version"] for r in data
                    if r.get("stable") and (r["version"] + ".").startswith(f"go{name}."))
    if registry == "temurin":
        return data[0]["release_name"]
    if registry == "php":
        return data["version"]
    if registry == "wordpress":
        return data["offers"][0]["version"]
    if registry == "pr":  # open / merged / closed
        return "merged" if data.get("merged") else data["state"]
    if registry == "pypi":
        return data["info"]["version"]
    if registry == "npm":
        return data["version"]
    if registry == "crates":
        c = data["crate"]
        return c.get("max_stable_version") or c["max_version"]
    if registry == "maven":  # maven-metadata.xml text; <release> is the newest non-snapshot
        import re
        return re.search(r"<release>([^<]+)</release>", data).group(1)
    if registry == "hex":
        return data.get("latest_stable_version") or data["releases"][0]["version"]
    if registry == "nuget":
        stable = [v for v in data["versions"] if "-" not in v]
        return stable[-1]
    if registry == "pub":
        return data["latest"]["version"]
    if registry == "rubygems":
        return data["version"]
    if registry == "github":
        return data["tag_name"]
    raise KeyError(registry)


def check(expected=EXPECTED, fetch=_get):
    rows = []
    for (registry, name), want in expected.items():
        try:
            got = parse(registry, fetch(url_for(registry, name)), name)
            status = "same" if got == want else "MOVED"
        except Exception as e:  # one bad registry shouldn't hide the rest
            got, status = f"{type(e).__name__}: {e}", "ERROR"
        rows.append({"registry": registry, "name": name, "page": want, "now": got, "status": status})
    return rows


def main(argv):
    rows = check()
    if "--json" in argv:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            mark = "" if r["status"] == "same" else f"  <-- {r['status']}"
            print(f"{r['registry']:8} {r['name']:28} page {r['page']:14} now {r['now']}{mark}")
    moved = sum(r["status"] == "MOVED" for r in rows)
    errors = sum(r["status"] == "ERROR" for r in rows)
    print(f"{moved} moved, {errors} errors, {len(rows)} checked")
    return 1 if moved else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
