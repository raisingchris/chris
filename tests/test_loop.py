"""run_sitting: birth detection, pause skip, hard-cap skip, prompt composition, commit via fake git."""

from types import SimpleNamespace

from agent import loop
from conftest import archive_text
from test_session import fake_messages


class FakeGit:
    def __init__(self, dirty=True):
        self.calls = []
        self.dirty = dirty

    def __call__(self, repo_dir, *args, check=True):
        self.calls.append(args)
        if args[:1] == ("status",):
            return SimpleNamespace(stdout=" M memory/handoff.md\n" if self.dirty else "", returncode=0)
        if args[:1] == ("rev-parse",):
            return SimpleNamespace(stdout="abc123\n", returncode=0)
        return SimpleNamespace(stdout="", returncode=0)


async def test_birth_when_diary_empty(services, repo):
    seen = {}

    async def query_fn(prompt, options):
        seen["prompt"] = prompt
        async for m in fake_messages()(prompt, options):
            yield m

    git = FakeGit()
    await loop.run_sitting(services, "sitting", query_fn=query_fn, git_run=git)
    assert "first day" in seen["prompt"]
    assert "## Meters" in seen["prompt"] and "Unread mail" in seen["prompt"]
    assert ("commit", "-m", loop.datetime.now(services.archive.tz).strftime("birth: %Y-%m-%d sitting 1")) in git.calls
    assert ("push",) not in git.calls  # dry_run
    assert '"kind": "sitting_done"' in archive_text(services) or "sitting_done" in archive_text(services)


async def test_sitting_prompt_when_diary_exists(services, repo):
    for d in ("2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04"):
        (repo / "memory/diary" / f"{d}.md").write_text(f"diary {d}\n")
    (repo / "memory/diary/2026-09-04.agent.md").write_text("AGENT TWIN\n")
    (repo / "memory/handoff.md").write_text("Next: reply to mail.\n")
    (repo / "memory/inbox/2026-09-04-note.md").write_text('---\nfrom: parent-b\nsubject: "Breakfast note"\n---\n\nHi.\n')
    prompt = loop.compose_user_prompt(services, "sitting")
    assert "This is a sitting" in prompt
    assert "diary 2026-09-01" not in prompt and "diary 2026-09-02" in prompt  # last three only
    assert "AGENT TWIN" not in prompt
    assert "Next: reply to mail." in prompt
    assert "- Breakfast note" in prompt


async def test_sitting_prompt_carries_commitments_when_present(services, repo):
    (repo / "memory/diary/2026-09-01.md").write_text("diary\n")
    prompt = loop.compose_user_prompt(services, "sitting")
    assert "commitments.md" not in prompt  # no file, no section
    self_dir = repo / "memory/wiki/self"
    self_dir.mkdir(parents=True, exist_ok=True)
    (self_dir / "commitments.md").write_text("| 1 | Cairn | add the row | reply | OPEN |\n")
    prompt = loop.compose_user_prompt(services, "sitting")
    assert "## memory/wiki/self/commitments.md" in prompt
    assert "| 1 | Cairn | add the row | reply | OPEN |" in prompt


async def test_paused_skips(services):
    services.state_dir.mkdir(parents=True, exist_ok=True)
    (services.state_dir / "paused").write_text("reason\n")
    git = FakeGit()
    assert await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=git) is None
    assert git.calls == []
    assert '"reason": "paused"' in archive_text(services)


async def test_hard_cap_skip_writes_handoff(services, repo):
    services.inference.add_usd(45.0, "burned")
    git = FakeGit()
    assert await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=git) is None
    handoff = (repo / "memory/handoff.md").read_text()
    assert "Sitting skipped: daily food bill hit the hard cap ($45.00 of $40.00)." in handoff
    assert git.calls == []


async def test_nothing_to_commit(services, repo):
    (repo / "memory/diary/2026-09-01.md").write_text("x\n")
    git = FakeGit(dirty=False)
    res = await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=git)
    assert res.cost_usd == 0.42
    assert not any(c[:1] == ("commit",) for c in git.calls)


async def test_redaction_runs_before_commit(services, repo, tmp_path):
    (repo / "memory/diary/2026-09-01.md").write_text("Met Alice Realname today.\n")
    await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=FakeGit())
    assert "Alice Realname" not in (repo / "memory/diary/2026-09-01.md").read_text()
    logs = list((tmp_path / "redaction").glob("*.json"))
    assert logs and "Alice" not in logs[0].read_text()


async def test_birth_decided_by_archive_not_diary(services, repo):
    """A failed birth (no diary written) is not repeated: the next sitting is a normal one."""
    async def dying(prompt, options):
        raise RuntimeError("cli crashed")
        yield  # pragma: no cover

    await loop.run_sitting(services, "sitting", query_fn=dying, git_run=FakeGit())
    assert not loop.diary_entries(repo)
    assert services.archive.any("session_start", "birth")
    assert "birth" in (repo / "memory/handoff.md").read_text() and "failed" in (repo / "memory/handoff.md").read_text()

    seen = {}

    async def query_fn(prompt, options):
        seen["prompt"] = prompt
        async for m in fake_messages()(prompt, options):
            yield m

    git = FakeGit()
    await loop.run_sitting(services, "sitting", query_fn=query_fn, git_run=git)
    assert "This is a sitting" in seen["prompt"] and "first day" not in seen["prompt"]
    assert any(c[:2] == ("commit", "-m") and c[2].startswith("sitting:") for c in git.calls)


def test_is_birth(services, repo):
    assert loop.is_birth(services)
    services.archive.append("session_start", {"kind": "sitting"})
    assert loop.is_birth(services)  # an ordinary session_start does not count
    services.archive.append("session_start", {"kind": "birth"})
    assert not loop.is_birth(services)


async def test_mail_kind_uses_sitting_prompt_with_header(services, repo):
    (repo / "memory/diary/2026-09-04.md").write_text("diary\n")
    prompt = loop.compose_user_prompt(services, "mail")
    assert prompt.startswith("You were woken by new mail.\n\n")
    assert "This is a sitting" in prompt
    assert "You were woken by new mail." not in loop.compose_user_prompt(services, "sitting")

    seen = {}

    async def query_fn(prompt, options):
        seen["prompt"] = prompt
        async for m in fake_messages()(prompt, options):
            yield m

    git = FakeGit()
    await loop.run_sitting(services, "mail", query_fn=query_fn, git_run=git)
    assert seen["prompt"].startswith("You were woken by new mail.")
    assert ("commit", "-m", loop.datetime.now(services.archive.tz).strftime("mail: %Y-%m-%d sitting 1")) in git.calls
    assert '"kind": "mail"' in archive_text(services)


# --- continuation sittings ------------------------------------------------------


def test_handoff_has_pending():
    h = loop.handoff_has_pending
    assert h("") is False
    assert h("Wrote the diary. All good.\n") is False
    assert h("Next: reply to Cairn.\n") is True
    assert h("NEXT: reply to Cairn.\n") is True
    assert h("- [ ] finish the sitemap\n") is True
    assert h("- [x] finish the sitemap\n") is False
    assert h("TODO: check the ledger\n") is True
    assert h("Pending: the letter home\n") is True
    assert h("  todo: indented still counts\n") is True
    assert h("The next: thing mid-line does not count\n") is False
    # a closing line stops the chain, wherever it sits
    assert h("Next: reply to Cairn.\nnothing pending\n") is False
    assert h("Next: reply to Cairn.\nNothing pending.\n") is False
    assert h("- [ ] x\nDone for now\n") is False
    assert h("todo: y\nNo work pending\n") is False
    assert h("nothing pending\n") is False


def test_handoff_pending_dated_later_is_not_pending_now():
    from datetime import date

    h = loop.handoff_has_pending
    d = date(2026, 11, 10)
    real = "next: 11-11 07:00, send sol-reply-3 after a cold reread.\n"
    assert h(real) is True  # no date given: old behaviour
    assert h(real, d) is False
    assert h("next: 2026-11-16 run step_zero\n", d) is False
    assert h("Next: tomorrow, send the letter\n", d) is False
    assert h("next: (11-11) send it\n", d) is False
    # today, the past, or a date later in the line: still pending now
    assert h("next: 11-10 15:00 rerun the tests\n", d) is True
    assert h("next: 11-09 overdue thing\n", d) is True
    assert h("next: send it by 11-16\n", d) is True
    assert h("next: 13-45 is not a date\n", d) is True
    # one undated line among dated ones keeps the chain going
    assert h("next: 11-11 send letter\nnext: finish the test\n", d) is True
    assert h("next: 11-11 send letter\ntodo: 11-12 watch\n", d) is False
    # a bare MM-DD across New Year is next year, not the past
    dec = date(2026, 12, 30)
    assert h("next: 01-02 send letter\n", dec) is False
    assert h("next: 12-29 overdue\n", dec) is True
    assert h("next: 2026-01-02 really old\n", dec) is True  # a written year is kept


async def test_continue_kind_uses_sitting_prompt_with_header(services, repo):
    (repo / "memory/diary/2026-09-04.md").write_text("diary\n")
    prompt = loop.compose_user_prompt(services, "continue")
    assert prompt.startswith(loop.KIND_HEADER["continue"] + "\n\n")
    assert "You are continuing: your last sitting ended with work pending." in prompt
    assert "This is a sitting" in prompt
    assert "You are continuing" not in loop.compose_user_prompt(services, "sitting")

    seen = {}

    async def query_fn(prompt, options):
        seen["prompt"] = prompt
        async for m in fake_messages()(prompt, options):
            yield m

    git = FakeGit()
    await loop.run_sitting(services, "continue", query_fn=query_fn, git_run=git)
    assert seen["prompt"].startswith("You are continuing")
    assert ("commit", "-m", loop.datetime.now(services.archive.tz).strftime("continue: %Y-%m-%d sitting 1")) in git.calls


class FakeScheduler:
    def __init__(self):
        self.jobs = []

    def add_job(self, fn, trigger, **kw):
        self.jobs.append((fn, trigger, kw))


async def test_sitting_end_requests_continuation_when_pending(services, repo, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from agent import scheduler as scheduler_module

    (repo / "memory/diary/2026-09-04.md").write_text("diary\n")
    fs = FakeScheduler()
    services.scheduler = fs
    seen = []
    real = scheduler_module.request_continuation

    def spy(svc, sched, run_sitting=None, now=None, kind="continue"):
        seen.append((sched, kind))
        return real(svc, sched, run_sitting=run_sitting, kind=kind,
                    now=datetime(2026, 9, 7, 10, 30, tzinfo=ZoneInfo(services.cfg.tz)))

    monkeypatch.setattr(scheduler_module, "request_continuation", spy)

    # no pending work and the day's food already past the explore line → scheduler untouched
    (repo / "memory/handoff.md").write_text("All done. nothing pending\n")
    monkeypatch.setattr(loop, "_spent", lambda svc: 50.0)
    await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=FakeGit())
    assert '"pending": false' in archive_text(services)
    assert seen == [] and fs.jobs == []

    # no pending work with food left → an explore sitting 30 minutes out
    monkeypatch.setattr(loop, "_spent", lambda svc: 1.0)
    await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=FakeGit())
    assert seen == [(fs, "explore")]
    assert '"sitting_kind": "explore"' in archive_text(services)

    # pending work → the loop asks the scheduler for a continuation 30 minutes out
    seen.clear()
    (repo / "memory/handoff.md").write_text("Next: finish the sitemap.\n")
    await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=FakeGit())
    assert seen == [(fs, "continue")]
    fn, trigger, kw = fs.jobs[-1]
    assert kw["id"] == "continuation"
    assert trigger.run_date == datetime(2026, 9, 7, 11, 0, tzinfo=ZoneInfo(services.cfg.tz))
    assert '"pending": true' in archive_text(services) and '"kind": "continuation"' in archive_text(services)


async def test_sitting_end_without_scheduler_is_noop(services, repo):
    (repo / "memory/diary/2026-09-04.md").write_text("diary\n")
    (repo / "memory/handoff.md").write_text("Next: finish the sitemap.\n")
    assert getattr(services, "scheduler", None) is None
    res = await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=FakeGit())
    assert res is not None
    assert "sitting_pending" in archive_text(services)
    assert "continuation_skipped" not in archive_text(services)


def test_meters_line_counts_continuations(services):
    import json
    from datetime import datetime

    assert "continuations today" not in services.meters_line()
    services.state_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now(services.archive.tz).date().isoformat()
    (services.state_dir / "continuation.json").write_text(json.dumps({"day": today, "count": 3}))
    assert services.meters_line().endswith(" · 3 continuations today")


# --- deferred self-deploy at sitting end -----------------------------------------


async def test_sitting_end_ships_queued_deploy(services, repo, monkeypatch):
    import json
    from pathlib import Path

    from agent import server

    monkeypatch.setenv("GIT_SHA", "old0000000")
    monkeypatch.setenv("GITHUB_DEPLOY_TOKEN", "tok")
    (repo / "memory/diary/2026-09-04.md").write_text("diary\n")
    state = Path(services.cfg.state_dir)
    state.mkdir(parents=True, exist_ok=True)
    # A deploy Chris queued earlier this sitting (FakeGit's rev-parse HEAD is abc123).
    (state / "pending_deploy.json").write_text(json.dumps({"requested_at": "x", "head_sha": "abc123"}))
    called = []
    monkeypatch.setattr(server, "dispatch_deploy", lambda token: called.append(token))

    await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=FakeGit())

    assert called == ["tok"]  # dispatched exactly once, at sitting end
    assert not (state / "pending_deploy.json").exists()  # flag cleared
    assert "self_deploy" in archive_text(services)


async def test_sitting_end_no_deploy_without_flag(services, repo, monkeypatch):
    from agent import server

    (repo / "memory/diary/2026-09-04.md").write_text("diary\n")
    called = []
    monkeypatch.setattr(server, "dispatch_deploy", lambda token: called.append(token))

    await loop.run_sitting(services, "sitting", query_fn=fake_messages(), git_run=FakeGit())

    assert called == []  # nothing queued → no dispatch, sitting is untouched


def test_last_night_gaps(tmp_path):
    from datetime import date
    from agent.sleep import DIARY_STUB
    d = tmp_path / "memory/diary"
    d.mkdir(parents=True)
    self_dir = tmp_path / "memory/wiki/self"
    self_dir.mkdir(parents=True)
    today = date(2026, 12, 14)
    assert loop.last_night_gaps(tmp_path, today) == []  # before birth: nothing to miss
    (d / "2026-12-12.md").write_text("# real diary\n" + "words " * 100)
    (self_dir / "today.md").write_text("# Today, 2026-12-13\n")
    gaps = loop.last_night_gaps(tmp_path, today)
    assert any("No diary for 2026-12-13" in g for g in gaps)
    assert any("still headed 2026-12-13" in g for g in gaps)
    (d / "2026-12-13.md").write_text(f"# 2026-12-13\n\n{DIARY_STUB}\n")
    assert any("only the placeholder" in g for g in loop.last_night_gaps(tmp_path, today))
    (d / "2026-12-13.md").write_text("# 2026-12-13\n" + "words " * 100)
    (self_dir / "today.md").write_text("# Today, 2026-12-14\n")
    assert loop.last_night_gaps(tmp_path, today) == []


def test_done_lines_keeps_what_later_handoffs_dropped():
    h2 = "# Handoff\ndone: Found why 12-13 has no diary; sleep waits 3 h now.\nnext: deploy"
    h3 = "# Handoff\ndone: checked Moltbook.\nnext: x"
    h4 = "# Handoff\ndone: checked Moltbook.\n"
    out = loop.done_lines([h2, h3, h4], current="# Handoff\ndone: answered mail.\n")
    assert out == ["- Found why 12-13 has no diary; sleep waits 3 h now.", "- checked Moltbook."]
    # a line still in the current handoff isn't repeated
    assert loop.done_lines([h3], current=h3) == []
    long = "done: " + "x" * 500
    assert len(loop.done_lines([long])[0]) <= 302


def test_earlier_today_reads_git_versions(tmp_path):
    from datetime import date
    (tmp_path / "memory").mkdir()
    (tmp_path / "memory" / "handoff.md").write_text("done: now\n")
    calls = []

    def run(repo, *args, check=True):
        calls.append(args)
        if args[0] == "log":
            return SimpleNamespace(returncode=0, stdout="aaa\nbbb\n")
        text = {"aaa:memory/handoff.md": "done: fixed sleep\n", "bbb:memory/handoff.md": "done: now\n"}[args[1]]
        return SimpleNamespace(returncode=0, stdout=text)

    assert loop.earlier_today(tmp_path, date(2026, 12, 16), run=run) == ["- fixed sleep"]
    assert "--since=2026-12-16T00:00" in calls[0]


def test_earlier_today_outside_git_is_empty(tmp_path):
    from datetime import date
    assert loop.earlier_today(tmp_path, date(2026, 12, 16)) == []
