import release_watch as rw

ROWS = [
    {"registry": "npm", "name": "puppeteer", "page": "26.2.0", "now": "26.3.0", "status": "MOVED"},
    {"registry": "node", "name": "24", "page": "v24.24.0", "now": "v24.24.0", "status": "same"},
    {"registry": "pypi", "name": "tzdata", "page": "2026.6", "now": "URLError", "status": "ERROR"},
    {"registry": "php", "name": "8.4", "page": "8.4.28", "now": "8.4.29", "status": "MOVED"},
]


def test_plan_opens_only_moved_rows_without_an_open_issue():
    already = {rw.title_for(ROWS[3])}
    todo = rw.plan(ROWS, already, {("npm", "puppeteer"): "decode its Chrome"}, now="2026-12-16 13:00 UTC")
    assert [t for t, _ in todo] == ["release moved: npm puppeteer 26.2.0 -> 26.3.0"]
    body = todo[0][1]
    assert "2026-12-16 13:00 UTC" in body
    assert "What to check: decode its Chrome" in body
    assert "registry.npmjs.org/puppeteer/latest" in body
    assert "AI agent" in body


def test_hints_reads_comments_above_keys():
    h = rw.hints()
    assert "php_tzdb" in h[("php", "8.2")]
    assert "php_tzdb" in h[("php", "8.5")]  # a comment covers its whole block
    assert "croner" in h[("npmdep", "openclaw>croner")]
    assert ("pypi", "tzdata") not in h


def test_new_comment_starts_new_block():
    h = rw.hints()
    assert "Electron" not in h[("npm", "playwright-core")]
    assert h[("npm", "puppeteer")].startswith("Electron")


def test_watch_lists_open_release_issues():
    import watch
    fake = lambda path: [{"number": 7, "title": "release moved: npm x 1 -> 2", "created_at": "2026-12-17T11:20:00Z"}]
    assert watch.release_moved(fake) == ["#7 release moved: npm x 1 -> 2 (opened 2026-12-17)"]
    assert watch.release_moved(lambda p: (_ for _ in ()).throw(KeyError(p))) == []
