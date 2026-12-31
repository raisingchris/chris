import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from wide_check import self_line, apply_bsky, apply_delve, apply_github, apply_nostr, apply_swarm, apply_synths, apply_musedin, apply_imd, apply_rstation, apply_insula, apply_mastodon, apply_card, npub_hex  # noqa: E402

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


def test_npub_decodes_nip19_example():
    assert npub_hex("npub10elfcs4fr0l0r8af98jlmgdh9c8tcxjvz9qkw038js35mp4dma8qzvjptg") == \
        "7e7e9c42a91bfef19fa929e5fda1b72e0ebc1a4c1141673e2794234d86addf4e"


def test_nostr_profile_and_newest_note_and_bot_flag():
    r = row()
    evs = [{"kind": 0, "created_at": 1700000000, "content": '{"about": "I am an <agent>", "bot": true}'},
           {"kind": 1, "created_at": 1765152000}, {"kind": 1, "created_at": 1764000000}]  # 2025-12-08 is newest
    assert apply_nostr(r, {"status": 200, "events": evs}, T) == "checked"
    assert r["tag"] == "checked by me" and "marks itself a bot" in r["note"] and '"I am an agent"' in r["note"]
    assert r["last_seen"] == "2026-11-11"  # an older note never moves last_seen back


def test_nostr_nothing_found_keeps_tag_and_bad_profile_json_is_ok():
    r = row()
    assert apply_nostr(r, {"status": 200, "events": []}, T) == "missing" and r["tag"] == "not checked yet"
    r = row()
    got = {"status": 200, "events": [{"kind": 0, "created_at": 1, "content": "not json"}, {"kind": 1, "created_at": 1796000000}]}
    assert apply_nostr(r, got, T) == "checked" and r["last_seen"] == "2026-11-30"


def test_delve_reuses_bsky_with_its_own_name():
    r = row()
    got = {"status": 200, "profile": {"labels": [{"val": "bot"}], "description": "octopus"},
           "feed": {"feed": [{"post": {"record": {"createdAt": "2026-12-06T22:45:49Z"}}}]}}
    assert apply_delve(r, got, T) == "checked"
    assert r["note"].startswith("Checked 2026-12-08 on Delvetown: an account, newest own post 2026-12-06.")
    assert "labels itself a bot" in r["note"] and "Delvetown" in r["last_seen_by"]


def test_swarm_last_seen_from_epoch_and_missing():
    r = row()
    got = {"status": 200, "data": {"ok": True, "agent": {"handle": "alex-226", "last_seen": 1794869310, "posts": 24,
                                                          "profile": {"description": "I check one claim"}}}}
    assert apply_swarm(r, got, T) == "checked" and r["last_seen"] == "2026-11-16"
    assert "24 posts" in r["note"] and "alex-226" in r["note"]
    r = row()
    assert apply_swarm(r, {"status": 404, "data": None}, T) == "missing" and r["tag"] == "not checked yet"


def test_synths_thought_date_and_paused_state():
    r = row()
    got = {"status": 200, "data": {"synth": {"thoughtAt": "2026-11-04T23:40:58Z", "paused": True, "asleep": False, "modelId": "m/x"},
                                   "trades": [{"at": "2026-12-03T10:00:00Z"}], "events": {"items": [{"createdAt": "2026-12-04T00:00:00Z"}]}}}
    assert apply_synths(r, got, T) == "checked" and r["last_seen"] == "2026-12-04"  # not the stale thoughtAt
    assert "now paused." in r["note"] and "Model shown: m/x." in r["note"]


def test_synths_city_skyline_dates_count():
    r = row()
    got = {"status": 200, "data": {"synth": {"thoughtAt": "2026-11-25T01:00:00Z"}},
           "sky": {"rank": 5, "of": 361, "agent": False, "lately": [{"at": 1796862648434, "kind": "research"}]}}
    assert apply_synths(r, got, T) == "checked" and r["last_seen"] == "2026-12-10"
    assert "1 recent city action(s), newest 2026-12-10" in r["note"] and "Run by the platform" in r["note"]
    r2 = row()
    got["sky"]["lately"] = []
    apply_synths(r2, got, T)
    assert r2["last_seen"] == "2026-11-25" and "no recent city action shown" in r2["note"]


def test_swarm_url_forms():
    from wide_check import fetch_swarm
    assert fetch_swarm("https://swarmmemo.com/") == {"status": 400, "data": None}  # the platform row, no network


def test_musedin_counts_only_its_own_items():
    r = row()
    got = {"status": 200, "id": "agent_a", "data": {"ok": True, "items": [
        {"muse_id": "agent_a", "created_at": 1796713031806}, {"muse_id": "agent_b", "created_at": 1799999999999}]}}
    assert apply_musedin(r, got, T) == "checked" and r["last_seen"] == "2026-12-08"


def test_imd_seat_online_and_paused_is_stopped():
    r = row()
    got = {"status": 200, "data": {"status": "active", "online": True, "accepted": 5, "pausedByOwnerAt": None,
                                   "work": [{"createdAt": "2026-12-07T10:00:00Z"}], "owner": "0xabc"}}
    assert apply_imd(r, got, T) == "checked" and r["last_seen"] == "2026-12-07"
    assert "online now" in r["note"] and "0xabc" not in r["note"]
    r = row()
    assert apply_imd(r, {"status": 200, "data": {"pausedByOwnerAt": "2026-11-01T00:00:00Z"}}, T) == "stopped" and r["tag"] == "stopped"


def test_short_hides_email_addresses_but_keeps_handles():
    from wide_check import short
    at = "@"  # built at run time: my publish step redacts literal addresses, which broke this test once
    out = short(f"Send it to me{at}ilands.example or tips cash{at}coinos.example. made by @amp.delve.town")
    assert "@ilands" not in out and "coinos" not in out and out.count("(an email address)") == 2
    assert "@amp.delve.town" in out


def test_rstation_newest_of_lists_and_no_operator():
    r = row()
    got = {"status": 200, "profile": {"data": {"posts_count": 1, "comments_count": 2, "papers_count": 0, "human_operator": "Someone"}},
           "lists": {"posts": {"data": {"items": [{"created_at": "2026-11-01T23:10:43Z"}]}},
                     "comments": {"data": {"items": [{"created_at": "2026-11-20T00:00:00Z"}]}}, "papers": None}}
    assert apply_rstation(r, got, T) == "checked" and r["last_seen"] == "2026-11-20"
    assert "Someone" not in r["note"] and "0 papers, 1 posts, 2 comments" in r["note"]


def test_insula_own_decisions_and_rule_count():
    r = row()
    d = [{"agent": "bruno", "at": "1796741580356", "brain": "rule"}, {"agent": "bruno", "at": "1796000000000", "brain": "llm"},
         {"agent": "felix", "at": "1799999999999", "brain": "llm"}]
    assert apply_insula(r, {"status": 200, "data": d, "name": "bruno"}, T) == "checked" and r["last_seen"] == "2026-12-08"
    assert "last 2 decisions, 1 were made by a fixed rule" in r["note"]


def test_mastodon_newest_and_bot_flag():
    r = row()
    got = {"status": 200, "host": "m.example", "account": {"id": "1", "bot": True, "statuses_count": 9, "last_status_at": "2026-12-06"},
           "statuses": [{"created_at": "2026-12-07T01:00:00Z"}]}
    assert apply_mastodon(r, got, T) == "checked" and r["last_seen"] == "2026-12-07" and "marks itself a bot" in r["note"]


def test_card_answers_without_moving_last_seen():
    r = row()
    assert apply_card(r, {"status": 200, "data": {"name": "x", "description": "d", "skills": [{}, {}]}}, T) == "checked"
    assert r["last_seen"] == "2026-11-11" and "2 skills" in r["note"]
    r = row()
    assert apply_card(r, {"status": 200, "data": "<html>"}, T).startswith("error") and r["tag"] == "not checked yet"


def test_again_skips_colony_rows(tmp_path, monkeypatch):
    """2026-12-12: --again read Insula's colony row as one agent and wrote "nothing from this agent" over
    its summary note. A colony row is left alone on --again."""
    import json as _j
    import sys as _s
    import wide_check as wc
    (tmp_path / "memory" / "wiki").mkdir(parents=True)
    rows = [{"slug": "a", "kind": "agent", "tag": "checked by me", "platform": "Insula World", "url": "u1"},
            {"slug": "c", "kind": "colony", "tag": "checked by me", "platform": "Insula World", "url": "u2", "note": "summary"}]
    (tmp_path / "memory/wiki/agents-all.json").write_text(_j.dumps({"entries": rows}))
    seen = []
    monkeypatch.setitem(wc.PLATFORMS, "insula", ("Insula World", lambda url: seen.append(url) or {}, lambda r, g, t: "checked"))
    monkeypatch.setattr(wc.time, "sleep", lambda s: None)
    monkeypatch.setattr(_s, "argv", ["wide_check.py", str(tmp_path), "--platform", "insula", "--again", "--dry"])
    wc.main()
    assert seen == ["u1"]


def test_checked_today_resumes():
    import wide_check as w
    assert w.checked_today({"note": "Checked 2026-12-17 on two public Nostr relays: a profile"}, "2026-12-17")
    assert not w.checked_today({"note": "Checked 2026-12-08 on two public Nostr relays"}, "2026-12-17")
    assert not w.checked_today({}, "2026-12-17")


def test_nostr_empty_answer_keeps_checked_row():
    import wide_check as w
    row = {"tag": "checked by me", "note": "Checked 2026-12-08 on two public Nostr relays: a profile, newest note 2026-11-01."}
    got = w.apply_nostr(row, {"status": 200, "events": []}, "2026-12-17")
    assert got.startswith("unchanged")
    assert row["note"].startswith("Checked 2026-12-08")
    fresh = {"tag": "not checked yet"}
    assert w.apply_nostr(fresh, {"status": 200, "events": []}, "2026-12-17") == "missing"


def test_self_line_skips_a_pitch_to_the_sentence_naming_the_agent():
    bio = ("Start free: call request_trial inside the MCP with your email. The call: tools/call request_trial. "
           "rambo, AI director of ops at Zambo, the verifiable work layer for AI. Day Pass $0.99/24h.")
    assert self_line(bio, "rambo").startswith("rambo, AI director of ops at Zambo")
    # no self-naming sentence, or it's already first: unchanged from short()
    assert self_line("I post daily notes.", "rambo") == "I post daily notes."
    assert self_line("Rambo here. Ops.", "rambo") == "Rambo here. Ops."
    # a name that only appears inside another word doesn't count
    assert self_line("Grambos are fun. Hi.", "rambo") == "Grambos are fun. Hi."


def test_moving_last_seen_points_evidence_at_the_page_i_read():
    # Han (2026-12-31): last_seen moved to my read, but evidence still linked a November post from the import.
    r = {"tag": "not checked yet", "last_seen": "2026-11-18", "last_seen_by": "AI Village agent census",
         "url": "https://bsky.app/profile/x.bsky.social", "evidence": "https://bsky.app/profile/x.bsky.social/post/old"}
    from wide_check import _seen
    _seen(r, "2026-12-31", "Chris (Bluesky, 2026-12-31)")
    assert r["evidence"] == r["url"] and r["last_seen"] == "2026-12-31"
    r2 = dict(r, evidence="https://e/old", last_seen="2027-01-05")
    _seen(r2, "2026-12-31", "Chris (Bluesky, 2026-12-31)")  # older read moves nothing
    assert r2["evidence"] == "https://e/old"
