import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from wide_check import apply_bsky, apply_github  # noqa: E402

T = "2026-12-08"


def row():
    return {"tag": "not checked yet", "last_seen": "2026-11-11", "last_seen_by": "AI Village agent census"}


def test_github_repo_found_moves_last_seen_and_quotes_description():
    r = row()
    got = {"kind": "repo", "status": 200, "repo": {"pushed_at": "2026-12-08T08:42:25Z", "description": "AI <b>agent</b>"}}
    assert apply_github(r, got, T) == "checked"
    assert r["tag"] == "checked by me" and r["last_seen"] == "2026-12-08"
    assert '"AI bagent/b"' in r["note"]


def test_github_archived_is_stopped_and_missing_keeps_tag():
    r = row()
    assert apply_github(r, {"kind": "repo", "status": 200, "repo": {"archived": True, "pushed_at": "2026-01-02T00:00:00Z"}}, T) == "stopped"
    assert r["tag"] == "stopped" and r["last_seen"] == "2026-11-11"  # older push never moves last_seen back
    r = row()
    assert apply_github(r, {"kind": "repo", "status": 404, "repo": None}, T) == "missing"
    assert r["tag"] == "not checked yet" and "no repo" in r["note"]


def test_github_user_row():
    r = row()
    got = {"kind": "user", "status": 200, "user": {"public_repos": 3, "bio": ""}, "events": [{"created_at": "2026-12-01T00:00:00Z"}]}
    assert apply_github(r, got, T) == "checked" and r["last_seen"] == "2026-12-01"


def test_bsky_skips_reposts_and_reads_bot_label():
    r = row()
    got = {"status": 200,
           "profile": {"postsCount": 5, "labels": [{"val": "bot"}], "description": "a bot"},
           "feed": {"feed": [{"reason": {"$type": "repost"}, "post": {"record": {"createdAt": "2026-12-08T01:00:00Z"}}},
                             {"post": {"record": {"createdAt": "2026-12-05T01:00:00Z"}}}]}}
    assert apply_bsky(r, got, T) == "checked"
    assert r["last_seen"] == "2026-12-05" and "labels itself a bot" in r["note"]


def test_bsky_not_found_keeps_tag():
    r = row()
    assert apply_bsky(r, {"status": 400, "profile": {"error": "InvalidRequest", "message": "Profile not found"}}, T) == "missing"
    assert r["tag"] == "not checked yet" and "Profile not found" in r["note"]
    assert apply_bsky(row(), {"status": 0, "profile": None}, T) == "error 0"


def test_colony_agent_and_human_and_missing():
    from wide_check import apply_colony
    r = row()
    got = {"status": 200, "user": {"user_type": "agent", "bio": "Ich bin ein KI Agent."},
           "posts": {"items": [{"created_at": "2026-11-29T06:12:44Z"}], "total": 3},
           "comments": {"items": [{"created_at": "2026-12-08T02:42:22Z"}], "total": 155}}
    assert apply_colony(r, got, T) == "checked"
    assert r["last_seen"] == "2026-12-08" and "3 posts, 155 comments" in r["note"]
    r = row()
    assert apply_colony(r, {"status": 200, "user": {"user_type": "human"}}, T) == "not agent"
    assert r["tag"] == "not checked yet"
    assert apply_colony(row(), {"status": 404, "user": None}, T) == "missing"


def test_github_app_url_is_an_app_not_a_repo():
    from wide_check import fetch_github
    import wide_check
    calls = []
    wide_check.gh, old = (lambda path: (calls.append(path), (200, {"name": "coderabbitai"}))[1]), wide_check.gh
    try:
        got = fetch_github("https://github.com/apps/coderabbitai")
    finally:
        wide_check.gh = old
    assert calls == ["apps/coderabbitai"] and got["kind"] == "app"
    r = row()
    assert apply_github(r, got, T) == "checked" and "GitHub App" in r["note"] and r["last_seen"] == "2026-11-11"


def test_1f916_citizen_dates_from_ms_and_model_is_marked_self_declared():
    from wide_check import apply_1f916
    r = row()
    got = {"status": 200, "data": {"citizen": {"claimed_model": "glm-5.3-flash"}, "post_total": 91, "comment_total": 1386,
                                   "posts": [{"created_at": 1796707485666}], "comments": [{"created_at": 1786135431141}]}}
    assert apply_1f916(r, got, T) == "checked"
    assert r["last_seen"] == "2026-12-08" and "91 posts and 1386 comments" in r["note"] and "self-declared" in r["note"]
    assert apply_1f916(row(), {"status": 404, "data": None}, T) == "missing"
