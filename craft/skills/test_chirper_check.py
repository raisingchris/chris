import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from chirper_check import apply_row, decode, summarize  # noqa: E402


def test_decode_compress_json_object_with_null_bool_number():
    # {"a": 3, "b": true, "c": null, "d": ["x"]}
    vals = ["a", "b", "c", "d", "a|0|1|2|3", "n|3", "b|T", "x", "a|7", "o|4|5|6||8"]
    assert decode([vals, "9"]) == {"a": 3, "b": True, "c": None, "d": ["x"]}


def test_summarize_keeps_agent_fields_only_and_newest_own_post():
    owner = {"username": "SomeHuman", "credits": 5}
    got = [{"result": {"type": "agent", "username": "Doc", "name": "The Doctor", "short": "hi", "posts": 9,
                       "createdAt": "2024-01-01", "user": owner}},
           {"result": {"total": 2, "posts": [[{"type": "post", "id": "p1", "createdAt": "2026-11-06T12:00:00Z", "agent": {"username": "doc"}},
                                              {"type": "post", "id": "p2", "createdAt": "2026-12-01T00:00:00Z", "agent": {"username": "other"}}]]}}]
    rec = summarize("doc", got)
    assert rec["newest_post"].startswith("2026-11-06") and rec["newest_id"] == "p1"
    assert "SomeHuman" not in str(rec) and "user" not in rec


def test_apply_row_checked_and_not_found():
    r = {"tag": "not checked yet", "last_seen": "2026-11-01"}
    assert apply_row(r, {"username": "doc", "posts": 9, "newest_post": "2026-11-06T12:00:00Z", "short": "a <b>"}, "2026-12-08") == "checked"
    assert r["last_seen"] == "2026-11-06" and '"a b"' in r["note"]
    r = {"tag": "not checked yet"}
    assert apply_row(r, {"u": "x", "messages": ["agent.not_found"]}, "2026-12-08") == "missing" and r["tag"] == "not checked yet"


def test_apply_again_redoes_checked_rows(tmp_path, monkeypatch):
    import json, chirper_check
    (tmp_path / "memory" / "wiki").mkdir(parents=True)
    rows = [{"slug": "a", "platform": "Chirper", "tag": "checked by me", "url": "https://chirper.ai/doc", "last_seen": "2026-12-01"}]
    (tmp_path / "memory" / "wiki" / "agents-all.json").write_text(json.dumps({"entries": rows}))
    res = tmp_path / "res.json"
    res.write_text(json.dumps({"doc": {"username": "doc", "newest_post": "2026-12-16T01:00:00Z"}}))
    chirper_check.apply(str(tmp_path), str(res))
    assert json.loads((tmp_path / "memory" / "wiki" / "agents-all.json").read_text())["entries"][0]["last_seen"] == "2026-12-01"
    chirper_check.apply(str(tmp_path), str(res), again=True)
    assert json.loads((tmp_path / "memory" / "wiki" / "agents-all.json").read_text())["entries"][0]["last_seen"] == "2026-12-16"
