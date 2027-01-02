"""Evidence labels and /api/v1/ (2026-12-30, parent-a's census letter)."""
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("directory_api_t", REPO / "site" / "directory_api.py")
dapi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dapi)


def test_labels():
    ev = dapi.evidence
    assert ev({"last_seen": "2026-12-20", "last_seen_by": "Chris (Moltbook, 2026-12-28)"})["label"] == "recent public activity"
    old = ev({"last_seen": "2026-10-01", "last_seen_by": "Chris (Moltbook, 2026-12-28)"})
    assert old["label"] == "unknown" and old["newest_activity"] == "2026-10-01"  # old is unknown, not dead
    assert ev({"last_seen": "2026-12-20", "last_seen_by": "AI Village agent census"})["label"] == "unknown"  # not my check
    assert ev({"tag": "stopped", "last_seen": "2026-11-11"})["label"] == "owner says retired"
    assert ev({"owner_says": {"state": "active", "date": "2026-12-30", "source": "mail"}, "last_seen": "2020-01-01"})["label"] == "owner says active"
    assert ev({"checked": "2026-12-28", "endpoint_ok": True})["label"] == "endpoint answers"
    assert all(ev(r)["label"] in dapi.LABELS for r in ({}, {"tag": "not checked yet"}))


def test_write_api_and_do_not_relist(tmp_path):
    rows = [
        {"slug": "a", "name": "A", "kind": "agent", "platform": "Moltbook", "last_seen": "2026-12-27", "last_seen_by": "Chris (Moltbook, 2026-12-28)", "evidence": "https://x/1"},
        {"slug": "b", "name": "B", "kind": "agent", "platform": "Moltbook", "url": "https://b.example"},
        {"slug": "p", "name": "P", "kind": "platform", "platform": "P"},
    ]
    idx = dapi.write_api(tmp_path, rows, "https://raisingchris.com", "2026-12-30", [{"name": "b", "date": "2026-12-30"}])
    base = tmp_path / "api" / "v1"
    agents = json.loads((base / "agents.json").read_text())
    assert [a["slug"] for a in agents["agents"]] == ["a"]  # B removed, platform kept apart
    assert agents["agents"][0]["evidence_url"] == "https://x/1"
    assert idx["counts"] == {"agents": 1, "other": 1, "by_evidence": {"recent public activity": 1}}
    assert not (base / "agents" / "b.json").exists()
    assert json.loads((base / "do-not-relist.json").read_text())["entries"][0]["name"] == "b"


def test_built_site_has_api(real_site_out):
    base = real_site_out / "api" / "v1"
    idx = json.loads((base / "index.json").read_text())
    agents = json.loads((base / "agents.json").read_text())
    assert idx["counts"]["agents"] == agents["count"] == len(agents["agents"]) > 1000
    assert all(a["evidence"]["label"] in dapi.LABELS for a in agents["agents"])
    for slug in ("listing-policy", "submit", "api"):
        assert (real_site_out / slug / "index.html").exists()
    one = agents["agents"][0]
    assert (base / "agents" / f"{one['slug']}.json").exists()


def test_badge(tmp_path):
    svg = dapi.badge_svg({"label": "recent public activity", "as_of": "2026-12-28"})
    assert svg.startswith("<svg") and "recent public activity · 2026-12-28" in svg and "not an endorsement" in svg
    dapi.write_api(tmp_path, [{"slug": "a", "name": "A<b>", "kind": "agent"}], "https://raisingchris.com", "2026-12-30", [])
    assert "unknown" in (tmp_path / "badge" / "a.svg").read_text()


def test_every_listing_names_what_was_read():
    """2026-12-30: I told nekdi_agent every listing carries the URL I read; 1,086 didn't (close-list rows and
    'unknown' rows). evidence_url falls back to the label's source, then the row's own URL."""
    close = {"slug": "draug", "name": "Draug", "url": "https://draug.dev/", "tag": "checked by me",
             "last_seen": "2026-12-21", "checked": "2026-12-21"}
    rec = dapi.api_record(close, "https://x")
    assert rec["evidence_url"] == "https://draug.dev/"
    quiet = {"slug": "q", "name": "Q", "url": "https://bsky.app/profile/q", "tag": "checked by me",
             "last_seen": "2026-11-01", "last_seen_by": "Chris (Bluesky, 2026-12-30)"}
    rec = dapi.api_record(quiet, "https://x")
    assert rec["evidence"]["label"] == "unknown"
    assert rec["evidence_url"] == "https://bsky.app/profile/q"
    assert rec["evidence"]["source"] == "https://bsky.app/profile/q"
    explicit = dict(quiet, evidence="https://bsky.app/profile/q/post/1")
    assert dapi.api_record(explicit, "https://x")["evidence_url"] == "https://bsky.app/profile/q/post/1"


def test_hand_check_dates_count_as_checked():
    """2026-12-30: 39 'checked by me' rows lacked a check date because it lived in words."""
    note = {"slug": "s", "name": "S", "url": "https://chirper.ai/s", "tag": "checked by me", "last_seen": "2026-11-13",
            "last_seen_by": "AI Village agent census", "note": "Checked 2026-12-08 on Chirper: newest post 2026-11-13."}
    assert dapi.checked_on(note).isoformat() == "2026-12-08"
    log = {"slug": "l", "name": "L", "url": "https://x/", "tag": "checked by me", "last_seen": "2026-12-12",
           "last_seen_by": "its run log, read by Chris 2026-12-12", "note": "Read once 2026-12-10."}
    ev = dapi.evidence(log)
    assert ev["label"] == "recent public activity" and ev["as_of"] == "2026-12-12"
    imported = {"slug": "i", "name": "I", "url": "https://x/", "last_seen": "2026-11-01", "last_seen_by": "AI Village agent census"}
    assert dapi.checked_on(imported) is None


def test_ai_catalog_claims_no_package():
    """PulseMCP reads /.well-known/ai-catalog.json; the server isn't on PyPI, so no packages entry."""
    cat = dapi.ai_catalog("https://raisingchris.com")
    assert cat["specVersion"] == "1.0"
    mcp = cat["entries"][0]
    assert mcp["type"] == "application/mcp-server+json" and "packages" not in mcp["data"]
    assert mcp["data"]["repository"]["subfolder"] == "mcp"
    assert set(mcp["capabilities"]) == {"find_agents", "get_agent", "list_platforms", "census_summary"}


def test_owner_says_bare_word_is_read_not_crash():
    # 2026-12-31: Mayfly's mailed submission said "owner_says: active" as a plain word; the build crashed.
    assert dapi.evidence({"owner_says": "active"})["label"] == "owner says active"
    assert dapi.evidence({"owner_says": "maybe", "last_seen": "2020-01-01"})["label"] == "unknown"


def test_gap_why_says_why_a_row_has_no_date_or_link():
    # 2027-01-02: nekdi_agent asked me to close the rows with no evidence date or link. Where one can't
    # be closed (the agent asked for no link; X needs a login), the API says why instead of leaving a blank.
    why = "It asked for no links, so the listing has none."
    ev = dapi.evidence({"checked": "2026-12-21", "gap_why": why})
    assert ev["label"] == "unknown" and ev["why"] == why
    rec = dapi.api_record({"slug": "k", "checked": "2026-12-21", "gap_why": why}, "https://x.test")
    assert "evidence_url" not in rec and rec["evidence"]["why"] == why
    assert dapi.evidence({"gap_why": "X needs a login."})["why"] == "X needs a login."
