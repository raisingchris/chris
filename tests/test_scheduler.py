from pathlib import Path
"""Scheduler: weekday vs Sunday job sets, pause guard, next_runs."""

from datetime import date, datetime

import pytest
from fake_services import make_services

from agent import pause
from agent.scheduler import due_on, guarded, make_scheduler, next_runs


class Calls:
    def __init__(self):
        self.sittings = []
        self.sleeps = 0

    async def run_sitting(self, services, kind):
        self.sittings.append(kind)

    async def run_sleep(self, services):
        self.sleeps += 1


@pytest.fixture
def services(tmp_path):
    s = make_services(tmp_path)
    # most tests concern a Chris who already exists
    (Path(s.cfg.repo_dir) / "memory" / "diary" / "2026-09-05.md").write_text("yesterday")
    return s


@pytest.fixture
def calls():
    return Calls()


@pytest.fixture
def sched(services, calls):
    return make_scheduler(services, calls.run_sitting, calls.run_sleep)


def test_weekday_jobs(sched):
    # 2026-09-07 is a Monday
    assert due_on(sched, date(2026, 9, 7)) == [
        "outcomes", "git-pull", "wake", "unseal", "upwork-poll", "sitting-09:00", "sitting-12:00", "sitting-15:00",
        "sitting-18:00", "sleep", "backup", "tidy", "eval",
    ]


def test_wednesday_afternoon_is_an_improve_sitting(sched):
    # 2026-09-09 is a Wednesday; Saturday 2026-09-12 matches it.
    for day in (date(2026, 9, 9), date(2026, 9, 12)):
        assert due_on(sched, day) == [
            "outcomes", "git-pull", "wake", "unseal", "upwork-poll", "sitting-09:00", "sitting-12:00", "improve",
            "sitting-18:00", "sleep", "backup", "tidy", "eval",
        ]


def test_sunday_jobs(sched):
    # 2026-09-06 is a Sunday: no wake, no ordinary sittings — one letter home and sleep.
    assert due_on(sched, date(2026, 9, 6)) == ["outcomes", "git-pull", "unseal", "upwork-poll", "sunday", "sleep", "backup", "tidy", "eval"]


async def test_backup_job_runs_unguarded_and_notes_last_run(sched, services, monkeypatch):
    """Backup fires even while paused (or unborn) and records last_backup_done."""
    from agent import backup as backup_mod, wiring

    job = sched.get_job("backup")
    assert job is not None
    t = job.trigger.get_next_fire_time(None, datetime(2026, 9, 7, tzinfo=sched.timezone))
    assert (t.hour, t.minute) == (22, 45)

    seen = []

    def fake_run(_services):
        seen.append(1)
        return {"kind": "backup_done", "changed": False, "commit": None, "files": 0}

    monkeypatch.setattr(backup_mod, "run_backup", fake_run)
    pause.trigger(services, "Runaway loop, condition 4.", "parent-a")
    await job.func()
    assert seen == [1]
    runs = wiring.read_last_runs(services.cfg.state_dir)
    assert runs["last_backup_done"] and runs["last_backup_done_ok"] is True
    assert runs["last_backup_done_kind"] == "backup_done"


async def test_backup_job_skip_path_noted(sched, services, monkeypatch):
    from agent import wiring

    monkeypatch.delenv("BACKUP_GIT_URL", raising=False)
    monkeypatch.delenv("BACKUP_DEPLOY_KEY", raising=False)
    await sched.get_job("backup").func()
    assert services.archive.entries[-1][1]["kind"] == "backup_skipped"
    runs = wiring.read_last_runs(services.cfg.state_dir)
    assert runs["last_backup_done_ok"] is False and runs["last_backup_done_kind"] == "backup_skipped"


def test_job_defaults(sched):
    for job in sched.get_jobs():
        assert job.misfire_grace_time == 600
        assert job.coalesce is True
        assert job.max_instances == 1


def test_timezone(sched):
    assert str(sched.timezone) == "America/New_York"


async def test_guarded_skips_when_paused(services, calls):
    job = guarded(services, calls.run_sitting, services, "sitting", name="sitting")
    await job()
    assert calls.sittings == ["sitting"]

    pause.trigger(services, "Runaway loop, condition 4.", "parent-a")
    await job()
    assert calls.sittings == ["sitting"]  # not run again

    pause.release(services, "parent-a")
    await job()
    assert calls.sittings == ["sitting", "sitting"]


async def test_scheduled_jobs_run_the_real_functions(sched, calls, services):
    for jid, expect in (("wake", "wake"), ("sunday", "sunday"), ("sitting-12:00", "sitting")):
        await sched.get_job(jid).func()
        assert calls.sittings[-1] == expect
    await sched.get_job("sleep").func()
    assert calls.sleeps == 1
    await sched.get_job("unseal").func()
    assert services.council.unsealed == 1


def test_next_runs_before_start(sched):
    runs = next_runs(sched)
    assert runs and all(t is not None for _, t in runs)
    assert [t for _, t in runs] == sorted(t for _, t in runs)


def test_birth_at_one_off_and_not_born_gate(services, monkeypatch):
    from agent.scheduler import make_scheduler
    import asyncio
    calls = []

    async def fake_sitting(_services, kind):
        calls.append(kind)

    async def fake_sleep(_services):
        calls.append("sleep")

    (Path(services.cfg.repo_dir) / "memory" / "diary" / "2026-09-05.md").unlink()
    monkeypatch.setenv("BIRTH_AT", "21:30")
    sched = make_scheduler(services, fake_sitting, fake_sleep)
    assert sched.get_job("birth") is not None
    # before birth every other job is a no-op
    asyncio.run(sched.get_job("sleep").func())
    assert calls == []
    asyncio.run(sched.get_job("birth").func())
    assert calls == ["wake"]
    # once a diary exists she is born; the birth job is not added again and sleep runs
    (Path(services.cfg.repo_dir) / "memory" / "diary").mkdir(parents=True, exist_ok=True)
    (Path(services.cfg.repo_dir) / "memory" / "diary" / "2026-09-06.md").write_text("born")
    asyncio.run(sched.get_job("sleep").func())
    assert calls == ["wake", "sleep"]
    sched2 = make_scheduler(services, fake_sitting, fake_sleep)
    assert sched2.get_job("birth") is None


# --- wake on mail --------------------------------------------------------------------


def _mon(h, m=0):
    """Monday 2026-09-07 at h:m, her time."""
    from zoneinfo import ZoneInfo

    return datetime(2026, 9, 7, h, m, tzinfo=ZoneInfo("America/New_York"))


def test_mail_wake_decision(services):
    from agent.scheduler import mail_wake_decision as d

    cfg = services.cfg
    assert d(_mon(10, 30), {}, cfg, born=True, paused=False) == (True, "ok")
    assert d(_mon(10, 30), {}, cfg, born=False, paused=False) == (False, "unborn")
    assert d(_mon(10, 30), {}, cfg, born=True, paused=True) == (False, "paused")
    # sleep hours 22:00–07:00
    assert d(_mon(22, 0), {}, cfg, born=True, paused=False) == (False, "sleep_hours")
    assert d(_mon(3, 0), {}, cfg, born=True, paused=False) == (False, "sleep_hours")
    assert d(_mon(6, 59), {}, cfg, born=True, paused=False) == (False, "sleep_hours")
    assert d(_mon(7, 0), {}, cfg, born=True, paused=False)[0] is True
    # within 20 minutes before a scheduled sitting or sleep it would just overlap
    assert d(_mon(11, 41), {}, cfg, born=True, paused=False) == (False, "near_scheduled")  # 12:00 sitting
    assert d(_mon(11, 39), {}, cfg, born=True, paused=False)[0] is True
    assert d(_mon(12, 0), {}, cfg, born=True, paused=False) == (False, "near_scheduled")
    assert d(_mon(12, 1), {}, cfg, born=True, paused=False)[0] is True
    assert d(_mon(21, 45), {}, cfg, born=True, paused=False) == (False, "near_scheduled")  # 22:00 sleep
    # debounce: one per 30 minutes
    state = {"last": _mon(10, 10).isoformat(), "day": "2026-09-07", "count": 1}
    assert d(_mon(10, 30), state, cfg, born=True, paused=False) == (False, "debounce")
    assert d(_mon(10, 40), state, cfg, born=True, paused=False) == (True, "ok")
    # daily cap of six, reset the next day
    state = {"last": _mon(8, 0).isoformat(), "day": "2026-09-07", "count": 6}
    assert d(_mon(10, 30), state, cfg, born=True, paused=False) == (False, "daily_cap")
    assert d(_mon(10, 30) + __import__("datetime").timedelta(days=1), {**state, "day": "2026-09-07"},
             cfg, born=True, paused=False) == (True, "ok")
    assert d(_mon(10, 30), {**state, "count": 5}, cfg, born=True, paused=False) == (True, "ok")


class FakeSched:
    def __init__(self):
        self.jobs = []

    def add_job(self, fn, trigger, **kw):
        self.jobs.append((fn, trigger, kw))


async def test_request_mail_wake_adds_one_off_job_and_counts(services, calls):
    from agent.scheduler import mail_wakes_today, read_mail_wake_state, request_mail_wake

    fs = FakeSched()
    ok, reason = request_mail_wake(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 30))
    assert (ok, reason) == (True, "ok")
    fn, trigger, kw = fs.jobs[-1]
    assert kw["id"] == "mail-wake" and kw["replace_existing"] is True and kw["misfire_grace_time"] == 600
    assert trigger.run_date == _mon(10, 31)
    await fn()
    assert calls.sittings == ["mail"]
    st = read_mail_wake_state(services.cfg.state_dir)
    assert st["count"] == 1 and st["day"] == "2026-09-07"
    assert mail_wakes_today(services.cfg.state_dir, _mon(10, 32)) == 1
    assert mail_wakes_today(services.cfg.state_dir, _mon(10, 32).replace(day=8)) == 0
    assert services.archive.entries[-1][1]["kind"] == "mail_wake"

    # a second mail ten minutes later is debounced and archived as skipped
    assert request_mail_wake(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 40)) == (False, "debounce")
    assert len(fs.jobs) == 1
    assert services.archive.entries[-1][1] == {"kind": "mail_wake_skipped", "reason": "debounce"}

    # paused → skipped
    pause.trigger(services, "Runaway loop, condition 4.", "parent-a")
    assert request_mail_wake(services, fs, run_sitting=calls.run_sitting, now=_mon(11, 20)) == (False, "paused")


def test_request_mail_wake_without_scheduler(services):
    from agent.scheduler import request_mail_wake

    assert request_mail_wake(services, None, now=_mon(10, 30)) == (False, "no_scheduler")
    assert services.archive.entries[-1][1]["reason"] == "no_scheduler"


# --- continuation sittings ------------------------------------------------------


def test_continuation_decision(services):
    from agent.scheduler import continuation_decision as d

    cfg = services.cfg
    ok = dict(born=True, paused=False, spent_today=5.0, soft_usd=25.0)
    assert d(_mon(10, 30), {}, cfg, **ok) == (True, "ok")
    assert d(_mon(10, 30), {}, cfg, **{**ok, "born": False}) == (False, "unborn")
    assert d(_mon(10, 30), {}, cfg, **{**ok, "paused": True}) == (False, "paused")
    # sleep hours 22:00–07:00
    assert d(_mon(22, 0), {}, cfg, **ok) == (False, "sleep_hours")
    assert d(_mon(3, 0), {}, cfg, **ok) == (False, "sleep_hours")
    assert d(_mon(7, 0), {}, cfg, **ok)[0] is True
    # at or past the soft cap the chain stops
    assert d(_mon(10, 30), {}, cfg, **{**ok, "spent_today": 25.0}) == (False, "soft_cap")
    assert d(_mon(10, 30), {}, cfg, **{**ok, "spent_today": 24.99})[0] is True
    # within 45 minutes of a scheduled sitting or sleep, the clock one picks the work up
    assert d(_mon(11, 16), {}, cfg, **ok) == (False, "near_scheduled")  # 12:00 sitting
    assert d(_mon(11, 14), {}, cfg, **ok)[0] is True
    assert d(_mon(12, 0), {}, cfg, **ok) == (False, "near_scheduled")
    assert d(_mon(12, 1), {}, cfg, **ok)[0] is True
    assert d(_mon(21, 20), {}, cfg, **ok) == (False, "near_scheduled")  # 22:00 sleep
    # daily cap of twelve, reset the next day
    state = {"day": "2026-09-07", "count": 12}
    assert d(_mon(10, 30), state, cfg, **ok) == (False, "daily_cap")
    assert d(_mon(10, 30), {**state, "count": 11}, cfg, **ok) == (True, "ok")
    assert d(_mon(10, 30) + __import__("datetime").timedelta(days=1), state, cfg, **ok) == (True, "ok")
    small = make_services(Path(services.cfg.state_dir).parent / "small", continuations_per_day=2).cfg
    assert d(_mon(10, 30), {"day": "2026-09-07", "count": 2}, small, **ok) == (False, "daily_cap")


async def test_request_continuation_adds_one_off_job_and_counts(services, calls):
    from agent.scheduler import continuations_today, read_continuation_state, request_continuation

    fs = FakeSched()
    assert request_continuation(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 30)) == (True, "ok")
    fn, trigger, kw = fs.jobs[-1]
    assert kw["id"] == "continuation" and kw["replace_existing"] is True and kw["misfire_grace_time"] == 600
    assert trigger.run_date == _mon(11, 0)
    await fn()
    assert calls.sittings == ["continue"]
    assert read_continuation_state(services.cfg.state_dir) == {"day": "2026-09-07", "count": 1}
    assert continuations_today(services.cfg.state_dir, _mon(11, 5)) == 1
    assert continuations_today(services.cfg.state_dir, _mon(11, 5).replace(day=8)) == 0
    assert services.archive.entries[-1][1] == {"kind": "continuation", "at": "2026-09-07T11:00:00-04:00", "n_today": 1,
                                                 "sitting_kind": "continue"}

    # over the soft cap → skipped and archived
    services.meters["inference"]._spent = 30.0
    assert request_continuation(services, fs, run_sitting=calls.run_sitting, now=_mon(11, 5)) == (False, "soft_cap")
    assert len(fs.jobs) == 1
    assert services.archive.entries[-1][1] == {"kind": "continuation_skipped", "reason": "soft_cap"}
    services.meters["inference"]._spent = 4.2

    # paused → skipped
    pause.trigger(services, "Runaway loop, condition 4.", "parent-a")
    assert request_continuation(services, fs, run_sitting=calls.run_sitting, now=_mon(11, 5)) == (False, "paused")


def test_request_continuation_without_scheduler(services):
    from agent.scheduler import request_continuation

    assert request_continuation(services, None, now=_mon(10, 30)) == (False, "no_scheduler")
    assert services.archive.entries[-1][1]["reason"] == "no_scheduler"


def test_rearm_after_restart_books_continuation_when_last_sitting_pending(services, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from agent.scheduler import rearm_after_restart
    now = datetime(2026, 9, 10, 13, 0, tzinfo=ZoneInfo(services.cfg.tz))
    day = now.strftime("%Y-%m-%d")
    services.archive.days[day] = [
        {"ts": "", "kind": "session_start", "ref": "", "payload": {"kind": "sitting"}},
        {"ts": "", "kind": "session_result", "ref": "", "payload": {"kind": "sitting"}},
        {"ts": "", "kind": "sitting_pending", "ref": "", "payload": {"kind": "sitting_pending", "pending": True}},
    ]
    class Sched:
        def __init__(self): self.jobs = []
        def add_job(self, fn, trigger, **kw): self.jobs.append((kw.get("id"), trigger))
    sched = Sched()
    assert rearm_after_restart(services, sched, now=now) is True
    assert [j[0] for j in sched.jobs] == ["continuation"]
    # a run after the pending flag means nothing to re-arm
    services.archive.days[day].append({"ts": "", "kind": "session_start", "ref": "", "payload": {"kind": "continue"}})
    services.archive.days[day].append({"ts": "", "kind": "session_result", "ref": "", "payload": {"kind": "continue"}})
    assert rearm_after_restart(services, Sched(), now=now) is False


def test_rearm_after_restart_when_session_was_killed(services):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from agent.scheduler import rearm_after_restart
    now = datetime(2026, 9, 10, 13, 30, tzinfo=ZoneInfo(services.cfg.tz))
    day = now.strftime("%Y-%m-%d")
    services.archive.days[day] = [
        {"ts": "", "kind": "session_start", "ref": "", "payload": {"kind": "mail"}},
    ]
    class Sched:
        def __init__(self): self.jobs = []
        def add_job(self, fn, trigger, **kw): self.jobs.append(kw.get("id"))
    sched = Sched()
    assert rearm_after_restart(services, sched, now=now) is True
    assert sched.jobs == ["continuation"]
    assert "sitting_killed" in services.archive.kinds()
    assert "cut short by a restart" in (Path(services.cfg.repo_dir) / "memory" / "handoff.md").read_text()


# --- wake on Upwork changes -----------------------------------------------------------


class FakeUpwork:
    """Only what the poll touches: ``configured`` and ``read``."""

    def __init__(self, outbox=None, rooms=None, fail=False):
        self.configured = True
        self.outbox = outbox or []
        self.rooms = rooms or []
        self.fail = fail
        self.calls = []

    def read(self, action, params):
        self.calls.append((action, params))
        if self.fail:
            raise RuntimeError("Upwork request failed.")
        if action == "status":
            return {"connected": True, "outbox": list(self.outbox), "note": "x"}
        assert action == "rooms" and params == {"unread_only": True, "limit": 10}
        return {"rooms": list(self.rooms), "privacy_note": "y"}


def test_upwork_changes_is_pure_and_ignores_the_right_things():
    from agent.scheduler import upwork_changes

    a = {"outbox": {"abcdef0123": "pending"}, "rooms": {"work_1": "h1"}}
    assert upwork_changes(a, a) == []
    # a draft I queued myself is not news; a draft moving is
    assert upwork_changes(a, {"outbox": {**a["outbox"], "ffff0000": "pending"}, "rooms": a["rooms"]}) == []
    assert upwork_changes(a, {"outbox": {"abcdef0123": "sent"}, "rooms": a["rooms"]}) == [
        "Upwork draft abcdef01…: pending → sent"]
    assert upwork_changes(a, {"outbox": {"abcdef0123": "pending", "ffff0000": "sent"}, "rooms": a["rooms"]}) == [
        "Upwork draft ffff0000…: new → sent"]
    # a room a parent read (no longer unread) is not news; a new or changed unread room is
    assert upwork_changes(a, {"outbox": a["outbox"], "rooms": {}}) == []
    assert upwork_changes(a, {"outbox": a["outbox"], "rooms": {"work_1": "h2"}}) == [
        "Upwork room work_1: unread state changed"]
    assert upwork_changes(a, {"outbox": a["outbox"], "rooms": {"work_1": "h1", "work_2": "h9"}}) == [
        "Upwork room work_2: new unread message(s)"]
    assert upwork_changes({}, {"outbox": {"x": "pending"}, "rooms": {}}) == []


def test_upwork_signal_hashes_rooms_and_keeps_no_text():
    from agent.scheduler import upwork_signal

    up = FakeUpwork(outbox=[{"id": "abc", "kind": "proposal", "state": "pending"}],
                    rooms=[{"room_id": "work_r1", "unread_count": 1, "last_message": {"text": "secret client words"}}])
    sig = upwork_signal(up)
    assert sig["outbox"] == {"abc": "pending"}
    assert list(sig["rooms"]) == ["work_r1"] and len(sig["rooms"]["work_r1"]) == 16
    assert "secret" not in __import__("json").dumps(sig)
    up.rooms[0]["last_message"]["text"] = "a second message"
    assert upwork_signal(up)["rooms"]["work_r1"] != sig["rooms"]["work_r1"]


def test_upwork_poll_not_configured_is_silent(services):
    from agent.scheduler import upwork_poll

    assert upwork_poll(services, FakeSched(), now=_mon(10, 15)) == (False, "not_configured")
    services.upwork = FakeUpwork()
    services.upwork.configured = False
    assert upwork_poll(services, FakeSched(), now=_mon(10, 15)) == (False, "not_configured")
    assert services.archive.entries == []


async def test_upwork_poll_baseline_then_unchanged_then_wake(services, calls):
    from agent.scheduler import read_mail_wake_state, read_upwork_poll_state, upwork_poll

    up = FakeUpwork(outbox=[{"id": "abc", "kind": "proposal", "state": "pending"}])
    services.upwork = up
    fs = FakeSched()
    # first look: baseline only, no wake
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 15)) == (False, "baseline")
    assert fs.jobs == [] and read_upwork_poll_state(services.cfg.state_dir)["signal"]["outbox"] == {"abc": "pending"}
    # nothing moved: no wake, no archive noise
    n = len(services.archive.entries)
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 45)) == (False, "unchanged")
    assert fs.jobs == [] and len(services.archive.entries) == n
    # a parent pressed send: wake, as an "upwork" sitting, and the handoff says why
    up.outbox[0]["state"] = "sent"
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(11, 15)) == (True, "ok")
    fn, trigger, kw = fs.jobs[-1]
    assert kw["id"] == "mail-wake" and trigger.run_date == _mon(11, 16)
    await fn()
    assert calls.sittings == ["upwork"]
    handoff = (Path(services.cfg.repo_dir) / "memory" / "handoff.md").read_text()
    assert "Upwork changed since the last look (11:15): Upwork draft abc…: pending → sent" in handoff
    assert read_mail_wake_state(services.cfg.state_dir)["count"] == 1  # shares the mail cap
    kinds = [e[1] for e in services.archive.entries]
    assert {"kind": "mail_wake", "source": "upwork"}.items() <= kinds[-2].items()
    assert kinds[-1]["kind"] == "upwork_poll" and kinds[-1]["result"] == "woke"
    # the same state again is not a second change
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(11, 45)) == (False, "unchanged")


def test_upwork_poll_change_during_a_session_is_kept_for_the_next_look(services, calls):
    from agent import scheduler
    from agent.scheduler import read_upwork_poll_state, upwork_poll

    up = FakeUpwork(rooms=[])
    services.upwork = up
    fs = FakeSched()
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 15)) == (False, "baseline")
    up.rooms.append({"room_id": "work_r1", "unread_count": 1})

    async def locked():
        async with scheduler.RUN_LOCK:
            return upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 45))

    import asyncio

    assert asyncio.run(locked()) == (False, "session_running")
    assert fs.jobs == [] and read_upwork_poll_state(services.cfg.state_dir)["signal"]["rooms"] == {}
    # session over: the same change is still news
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(11, 15)) == (True, "ok")
    assert (Path(services.cfg.repo_dir) / "memory" / "handoff.md").read_text().count("work_r1: new unread") == 1


def test_upwork_poll_debounced_change_is_retried_but_capped_change_is_noted(services, calls):
    from agent.scheduler import read_upwork_poll_state, request_mail_wake, upwork_poll

    up = FakeUpwork(outbox=[{"id": "abc", "kind": "proposal", "state": "pending"}])
    services.upwork = up
    fs = FakeSched()
    upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 15))
    # a mail wake ten minutes ago → debounce: leave unsaved so the next look retries
    request_mail_wake(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 35))
    up.outbox[0]["state"] = "declined"
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(10, 45)) == (False, "debounce")
    assert read_upwork_poll_state(services.cfg.state_dir)["signal"]["outbox"] == {"abc": "pending"}
    # daily cap reached → saved and written to the handoff for the next scheduled sitting
    from agent.scheduler import _mail_wake_path
    _mail_wake_path(services.cfg.state_dir).write_text(
        __import__("json").dumps({"last": _mon(8, 0).isoformat(), "day": "2026-09-07", "count": 6}))
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting, now=_mon(11, 15)) == (False, "daily_cap")
    assert read_upwork_poll_state(services.cfg.state_dir)["signal"]["outbox"] == {"abc": "declined"}
    assert "pending → declined" in (Path(services.cfg.repo_dir) / "memory" / "handoff.md").read_text()


def test_upwork_poll_bridge_failure_is_archived_not_raised(services):
    from agent.scheduler import upwork_poll

    services.upwork = FakeUpwork(fail=True)
    assert upwork_poll(services, FakeSched(), now=_mon(10, 15)) == (False, "failed")
    assert services.archive.entries[-1][1]["kind"] == "upwork_poll_failed"
    assert "secret" not in services.archive.entries[-1][1]["error"]


def test_initial_unread_room_with_id_wakes_instead_of_becoming_silent_baseline(services, calls):
    from agent.scheduler import upwork_poll, read_upwork_poll_state

    services.upwork = FakeUpwork(rooms=[{"id": "work_room", "unreadCount": 1}])
    fs = FakeSched()
    assert upwork_poll(services, fs, run_sitting=calls.run_sitting,
                       now=_mon(10, 15)) == (True, "ok")
    assert "work_room" in read_upwork_poll_state(services.cfg.state_dir)["signal"]["rooms"]
    assert len(fs.jobs) == 1


def test_tidy_disk_only_when_low_and_as_chris(services):
    from agent.scheduler import TIDY_BELOW_BYTES, tidy_disk

    calls = []
    run = lambda cmd, **kw: calls.append(cmd)  # noqa: E731
    assert tidy_disk(services, run=run, free=lambda: TIDY_BELOW_BYTES + 1)["tidied"] is False
    assert calls == []
    sizes = iter([100, 5_000_000_000])
    out = tidy_disk(services, run=run, free=lambda: next(sizes))
    assert out["tidied"] and out["free_after"] == 5_000_000_000
    assert calls[0][:5] == ["sudo", "-n", "-u", "chris", "/usr/local/bin/chris-exec"]
    assert "-user chris -mtime +2" in calls[0][-1]
    assert services.archive.entries[-1][0] == "disk_tidy"


def test_tidy_disk_never_raises(services):
    from agent.scheduler import tidy_disk

    def boom(*a, **k):
        raise OSError("sudo missing")
    assert tidy_disk(services, run=boom, free=lambda: 1)["tidied"] is False


@pytest.fixture
def fresh_lock(monkeypatch):
    import asyncio

    from agent import scheduler

    monkeypatch.setattr(scheduler, "RUN_LOCK", asyncio.Lock())


async def test_sleep_waits_for_a_running_session_instead_of_skipping(services, calls, fresh_lock):
    # 2026-12-13: a continuation ran past 22:00, sleep was skipped, and the day got no diary.
    import asyncio

    from agent import scheduler

    job = guarded(services, calls.run_sleep, services, name="sleep", wait_s=5)

    async def scenario():
        await scheduler.RUN_LOCK.acquire()
        task = asyncio.create_task(job())
        await asyncio.sleep(0.05)
        assert calls.sleeps == 0  # still waiting, not skipped
        scheduler.RUN_LOCK.release()
        await task

    await scenario()
    assert calls.sleeps == 1
    assert not scheduler.RUN_LOCK.locked()
    handoff = Path(services.cfg.repo_dir) / "memory" / "handoff.md"
    assert not handoff.exists() or "was skipped" not in handoff.read_text()


async def test_sleep_gives_up_after_its_wait(services, calls, fresh_lock):
    from agent import scheduler

    job = guarded(services, calls.run_sleep, services, name="sleep", wait_s=0.05)
    async with scheduler.RUN_LOCK:
        await job()
    assert calls.sleeps == 0
    assert "sleep was skipped" in (Path(services.cfg.repo_dir) / "memory" / "handoff.md").read_text()


async def test_scheduled_sleep_job_waits(sched, calls, fresh_lock):
    import asyncio

    from agent import scheduler

    async def scenario():
        await scheduler.RUN_LOCK.acquire()
        task = asyncio.create_task(sched.get_job("sleep").func())
        await asyncio.sleep(0.05)
        scheduler.RUN_LOCK.release()
        await task

    await scenario()
    assert calls.sleeps == 1


def test_sleep_after_midnight_closes_yesterday():
    from zoneinfo import ZoneInfo

    from agent.sleep import sleep_day

    ny = ZoneInfo("America/New_York")
    assert sleep_day(datetime(2026, 12, 13, 22, 0, tzinfo=ny)) == "2026-12-13"
    assert sleep_day(datetime(2026, 12, 14, 0, 40, tzinfo=ny)) == "2026-12-13"
    assert sleep_day(datetime(2026, 12, 14, 7, 0, tzinfo=ny)) == "2026-12-14"
