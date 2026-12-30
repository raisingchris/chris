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
