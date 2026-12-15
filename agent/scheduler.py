"""Chris's clock: APScheduler 3.x, AsyncIO, in her timezone.

Mon–Sat: wake, each sitting, sleep. Sunday: one 13:00 "sunday" sitting (the
letter home) and sleep. Every job checks the pause flag first and does nothing
while paused. Two housekeeping jobs: ``git pull --rebase`` at 06:55 so parent
commits land before she wakes, and ``council.unseal_due()`` at 07:05. A third,
``backup`` at 22:45, ships her private state off-box; it is deliberately not
``guarded`` — it runs paused or not, born or not.

Mail wakes her too: when the Resend webhook ingests a message, ``request_mail_wake``
adds a one-off ``mail`` sitting a minute out — at most one per 30 minutes and six a
day, never in sleep hours or just before a scheduled sitting (see ``mail_wake_decision``).

Continuations: when a sitting ends with work still pending in ``memory/handoff.md``,
the loop calls ``request_continuation`` and the next sitting starts
``CONTINUATION_MINUTES`` later instead of at the next clock slot — up to
``CONTINUATIONS_PER_DAY``, never in sleep hours, past the soft cap, or within 45
minutes of a scheduled sitting or sleep (see ``continuation_decision``).
"""

from __future__ import annotations

import asyncio
import json
import os
import logging
import shutil
import subprocess
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Awaitable, Callable
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from agent import gitops, pause

log = logging.getLogger("chris.scheduler")

JOB_DEFAULTS = {"misfire_grace_time": 600, "coalesce": True, "max_instances": 1}
WEEKDAYS = "mon-sat"
SUNDAY_SITTING = "13:00"
PULL_AT = "06:55"
UNSEAL_AT = "07:05"
BACKUP_AT = "22:45"
# Twice a week the afternoon sitting is an improve sitting, scored by that night's eval.
IMPROVE_DAYS = "wed,sat"
IMPROVE_AT = "15:00"
EVAL_AT = "23:15"
# The image disk (/tmp, her ~/.cache, the eval venvs) is ~8 GB and not backed up. On 2026-10-24 her
# scratch filled it and the eval scored 0. Before the eval, if it's low, clear her old scratch.
TIDY_AT = "23:05"
# Once a day, before she wakes, the brain counts what reached anyone outside (agent/outcomes.py).
OUTCOMES_AT = "06:40"
INBOUND_POLL_MINUTES = 2
TIDY_BELOW_BYTES = 2_500_000_000
TIDY_DAYS = 2
TIDY_CMD = ("find /tmp -mindepth 1 -maxdepth 1 -user chris -mtime +{days} -exec rm -rf {{}} + ; "
            "find /home/chris/.cache -mindepth 1 -maxdepth 1 -mtime +{days} -exec rm -rf {{}} + ; true")

# Wake-on-mail limits (her timezone).
MAIL_WAKE_FILE = "mail_wake.json"
MAIL_WAKE_DELAY_S = 60
MAIL_WAKE_MIN_GAP = timedelta(minutes=30)
MAIL_WAKE_DAILY_CAP = 6
MAIL_WAKE_NEAR = timedelta(minutes=20)  # skip if a scheduled sitting/sleep is this close
MAIL_WAKE_SLEEP_FROM = time(22, 0)
MAIL_WAKE_SLEEP_TO = time(7, 0)

# Upwork poll (her timezone). Upwork has no webhook into this server, so a cron job looks
# twice an hour in waking hours and wakes her only when something she would act on has
# changed since the last look: a queued draft left "pending", or a client room got a new
# message. Wakes share the mail limits above (one per 30 minutes, six a day).
UPWORK_POLL_FILE = "upwork_poll.json"
UPWORK_POLL_MINUTES = "15,45"
UPWORK_POLL_HOURS = "7-21"

# Continuation sittings (her timezone).
CONTINUATION_FILE = "continuation.json"
SLEEP_WAIT_S = 3 * 3600  # sleep waits this long for a running session rather than skip the day
CONTINUATION_NEAR = timedelta(minutes=45)  # skip if a scheduled sitting/sleep is this close: it will pick the work up


def _hm(s: str) -> tuple[int, int]:
    h, m = s.strip().split(":")
    return int(h), int(m)


# One sitting or sleep at a time: two sessions editing the same repo would corrupt each other.
RUN_LOCK = asyncio.Lock()


def born(services) -> bool:
    """She exists once a birth session is in the archive (or a diary exists)."""
    from agent import loop

    return not loop.is_birth(services)


def tidy_disk(services, run=subprocess.run, free=None) -> dict:
    """Clear her scratch older than TIDY_DAYS when the image disk is low; never raises."""
    free = free or (lambda: shutil.disk_usage("/").free)
    try:
        before = free()
        if before >= TIDY_BELOW_BYTES:
            return {"tidied": False, "free": before}
        # As chris: /tmp is sticky, so only she may delete her own files there.
        run(["sudo", "-n", "-u", "chris", "/usr/local/bin/chris-exec", "600", "/tmp", "bash", "-c",
             TIDY_CMD.format(days=TIDY_DAYS)], capture_output=True, text=True, timeout=660)
        after = free()
        rec = {"kind": "disk_tidy", "free_before": before, "free_after": after}
        services.archive.append("disk_tidy", rec)
        return {"tidied": True, **rec}
    except Exception as exc:  # noqa: BLE001
        log.warning("disk tidy failed: %s", exc)
        return {"tidied": False, "error": str(exc)[:200]}


def _weekdays_except(days: str) -> str:
    skip = set(days.split(","))
    return ",".join(d for d in ("mon", "tue", "wed", "thu", "fri", "sat") if d not in skip)


def guarded(services, fn: Callable[..., Awaitable], *args, name: str = "",
            wait_s: float = 0) -> Callable[[], Awaitable[None]]:
    """Wrap a coroutine function so it is skipped while paused or while another session is still running.

    With ``wait_s`` > 0 the job waits up to that long for the running session to end instead of
    skipping. Sleep uses this: on 2026-12-13 a continuation ran past 22:00, sleep was skipped for
    overlap, and that day never got a diary (the skip note was overwritten by the running
    sitting's own handoff).
    """

    async def run() -> None:
        job = name or getattr(fn, "__name__", "job")
        if pause.is_paused(services.cfg.state_dir):
            log.info("paused; skipping %s", job)
            return
        if job != "birth" and not born(services):
            log.info("not born yet; skipping %s", job)
            return
        if wait_s > 0 and RUN_LOCK.locked():
            services.archive.append("sitting_waiting", {"kind": "sitting_waiting", "job": job, "max_s": wait_s})
            try:
                await asyncio.wait_for(RUN_LOCK.acquire(), wait_s)
            except asyncio.TimeoutError:
                pass
            else:
                try:
                    if pause.is_paused(services.cfg.state_dir):
                        log.info("paused while waiting; skipping %s", job)
                        return
                    await fn(*args)
                finally:
                    RUN_LOCK.release()
                return
        if RUN_LOCK.locked():
            log.warning("another session is still running; skipping %s", job)
            services.archive.append("sitting_skipped", {"kind": "sitting_skipped", "reason": "overlap", "job": job})
            try:
                from agent import loop

                loop._note_handoff(Path(services.cfg.repo_dir),
                                   f"Your {job} was skipped: the previous session was still running.",
                                   services.archive)
            except Exception as exc:  # noqa: BLE001
                log.warning("handoff note failed: %s", exc)
            return
        async with RUN_LOCK:
            await fn(*args)

    run.__name__ = name or getattr(fn, "__name__", "job")
    return run


def git_pull(repo_dir: str | Path, run=gitops.git, on_conflict: Callable[[str], None] | None = None) -> bool:
    """``git pull --rebase`` before she wakes. Never leaves the repo half-rebased.

    If a rebase is already half-done (not ours), do nothing: aborting it could drop a
    commit someone made on the detached HEAD. If *our* pull conflicts, abort the rebase
    we started so the day's sittings commit on the branch, and tell her via
    ``on_conflict(reason)`` — the parents' commits did not land and a parent has to merge.
    """
    repo = Path(repo_dir)
    if not (repo / ".git").exists():
        return False
    try:
        if gitops.rebase_in_progress(repo, run):
            log.warning("git pull skipped: a rebase is already half-done; leaving it alone")
            return False
        r = run(repo, "pull", "--rebase", "--quiet", check=False)
        if getattr(r, "returncode", 0) != 0 and gitops.rebase_in_progress(repo, run):
            # Replaying old commits one by one can conflict where the end results merge cleanly
            # (10-29 to 11-23: one appended test). Abort and try a merge once before giving up.
            run(repo, "rebase", "--abort", check=False)
            mg = run(repo, "merge", "--no-edit", "--quiet", "@{u}", check=False)
            if getattr(mg, "returncode", 0) == 0:
                return True
            run(repo, "merge", "--abort", check=False)
            reason = ("git pull at 06:55 conflicted with the parents' commits (both rebase and merge) and was "
                      "aborted; the repo is back on its branch, their commits have NOT landed, and pushes will "
                      "be skipped until a parent merges by hand. "
                      + (str(getattr(r, "stderr", "") or "").strip() + " "
                         + str(getattr(mg, "stderr", "") or "").strip())[:300]).strip()
            log.warning(reason)
            if on_conflict is not None:
                on_conflict(reason)
            return False
    except Exception as exc:  # noqa: BLE001 — git missing, timeout
        log.warning("git pull failed: %s", exc)
        return False
    if getattr(r, "returncode", 0) != 0:
        err = str(getattr(r, "stderr", "") or "").strip()
        log.warning("git pull failed: %s", err)
        try:
            if gitops.rebase_in_progress(repo, run):
                run(repo, "rebase", "--abort", check=False)
                reason = ("git pull --rebase at 06:55 conflicted with the parents' commits and was aborted; "
                          "the repo is back on its branch, their commits have NOT landed, and pushes will be "
                          "skipped until a parent merges by hand. " + err[:300]).strip()
                log.warning(reason)
                if on_conflict is not None:
                    on_conflict(reason)
        except Exception as exc:  # noqa: BLE001
            log.warning("rebase abort after failed pull: %s", exc)
        return False
    return True


def make_scheduler(services, run_sitting, run_sleep) -> AsyncIOScheduler:
    cfg = services.cfg
    sched = AsyncIOScheduler(timezone=cfg.tz, job_defaults=JOB_DEFAULTS)

    def cron(hhmm: str, dow: str = "*") -> CronTrigger:
        h, m = _hm(hhmm)
        return CronTrigger(day_of_week=dow, hour=h, minute=m, timezone=cfg.tz)

    def add(fn, trigger: CronTrigger, id: str, name: str) -> None:
        sched.add_job(fn, trigger, id=id, name=name, **JOB_DEFAULTS)

    add(guarded(services, run_sitting, services, "wake", name="wake"), cron(cfg.wake, WEEKDAYS), "wake", "wake")

    # Birth: a one-off job at BIRTH_AT (HH:MM, her timezone) on the day the service starts —
    # only if she hasn't been born. Every other job waits for it (see guarded()).
    birth_at = os.environ.get("BIRTH_AT", "").strip()
    if birth_at and not born(services):
        h, m = _hm(birth_at)
        when = datetime.now(ZoneInfo(cfg.tz)).replace(hour=h, minute=m, second=0, microsecond=0)
        if when < datetime.now(ZoneInfo(cfg.tz)):
            when += timedelta(days=1)
        sched.add_job(guarded(services, run_sitting, services, "wake", name="birth"),
                      DateTrigger(run_date=when), id="birth", name="birth", **JOB_DEFAULTS)
    for t in cfg.sittings:
        if t == IMPROVE_AT:
            add(guarded(services, run_sitting, services, "sitting", name=f"sitting {t}"),
                cron(t, _weekdays_except(IMPROVE_DAYS)), f"sitting-{t}", f"sitting {t}")
            add(guarded(services, run_sitting, services, "improve", name="improve"),
                cron(t, IMPROVE_DAYS), "improve", "improve sitting")
        else:
            add(guarded(services, run_sitting, services, "sitting", name=f"sitting {t}"),
                cron(t, WEEKDAYS), f"sitting-{t}", f"sitting {t}")

    async def nightly_eval() -> None:
        from agent import evals

        result = await evals.nightly(services)
        log.info("nightly eval: %s", result)

    add(guarded(services, nightly_eval, name="eval"), cron(EVAL_AT), "eval", "nightly eval")

    async def tidy() -> None:
        await asyncio.to_thread(tidy_disk, services)

    add(tidy, cron(TIDY_AT), "tidy", "disk tidy")

    async def count_outcomes() -> None:
        from agent import outcomes

        try:
            await asyncio.to_thread(outcomes.record_daily, services)
        except Exception as exc:  # noqa: BLE001 — a failed count must never take the brain down
            log.warning("outcomes count failed: %s", exc)
        try:
            outcomes.judge_trials(services)
        except Exception as exc:  # noqa: BLE001
            log.warning("craft trial not judged: %s", exc)
            services.archive.append("craft_trial_failed", {"kind": "craft_trial_failed",
                                                           "error": f"{type(exc).__name__}: {str(exc)[:200]}"})

    add(count_outcomes, cron(OUTCOMES_AT), "outcomes", "daily outcomes count")
    add(guarded(services, run_sitting, services, "sunday", name="sunday"),
        cron(SUNDAY_SITTING, "sun"), "sunday", "sunday letter")
    add(guarded(services, run_sleep, services, name="sleep", wait_s=SLEEP_WAIT_S), cron(cfg.sleep), "sleep", "sleep")

    async def pull() -> None:
        def on_conflict(reason: str) -> None:
            from agent import loop

            services.archive.append("git_pull_conflict", {"kind": "git_pull_conflict", "reason": reason[:500]})
            loop._note_handoff(Path(cfg.repo_dir), "Note from the clock: " + reason, services.archive)

        await asyncio.to_thread(git_pull, cfg.repo_dir, gitops.git, on_conflict)

    async def unseal() -> None:
        copied = await asyncio.to_thread(services.council.unseal_due)
        if copied:
            log.info("unsealed %d council minute(s)", len(copied))

    async def backup() -> None:
        from agent import backup as backup_mod, wiring

        result = await asyncio.to_thread(backup_mod.run_backup, services)
        wiring.note_last_run(cfg.state_dir, "last_backup_done", tz=ZoneInfo(cfg.tz),
                             ok=result.get("kind") == "backup_done", kind=result.get("kind"))

    async def poll_upwork() -> None:
        # Network in a thread; the decision and any add_job on the event loop.
        upwork = getattr(services, "upwork", None)
        if upwork is None or not getattr(upwork, "configured", False) or pause.is_paused(cfg.state_dir):
            return
        try:
            signal = await asyncio.to_thread(upwork_signal, upwork)
        except Exception as exc:  # noqa: BLE001 — bridge errors are already generic
            log.warning("upwork poll failed: %s", exc)
            services.archive.append("upwork_poll_failed", {"kind": "upwork_poll_failed", "error": str(exc)[:200]})
            return
        upwork_poll(services, sched, run_sitting, signal=signal)

    add(pull, cron(PULL_AT), "git-pull", "git pull")
    add(unseal, cron(UNSEAL_AT), "unseal", "council unseal")
    add(backup, cron(BACKUP_AT), "backup", "backup")
    sched.add_job(poll_upwork, CronTrigger(minute=UPWORK_POLL_MINUTES, hour=UPWORK_POLL_HOURS, timezone=cfg.tz),
                  id="upwork-poll", name="upwork poll", **JOB_DEFAULTS)

    async def poll_inbound() -> None:
        # A body with no public URL asks Resend and Stripe instead of being told (agent/inbound.py).
        from agent import inbound

        try:
            got = await asyncio.to_thread(inbound.poll_mail, services)
            if got.get("wake"):
                request_mail_wake(services, sched)
        except Exception as exc:  # noqa: BLE001 — a failed poll retries in two minutes
            log.warning("mail poll failed: %s", exc)
            services.archive.append("inbound_poll_failed", {"kind": "inbound_poll_failed", "what": "mail",
                                                            "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        try:
            await asyncio.to_thread(inbound.poll_payments, services)
        except Exception as exc:  # noqa: BLE001
            log.warning("payments poll failed: %s", exc)
            services.archive.append("inbound_poll_failed", {"kind": "inbound_poll_failed", "what": "payments",
                                                            "error": f"{type(exc).__name__}: {str(exc)[:200]}"})

    if getattr(cfg, "inbound_poll", False):
        sched.add_job(poll_inbound, IntervalTrigger(minutes=INBOUND_POLL_MINUTES), id="inbound-poll",
                      name="inbound poll", **JOB_DEFAULTS)
    return sched


# --- wake on mail --------------------------------------------------------------


def _mail_wake_path(state_dir: str | Path) -> Path:
    return Path(state_dir) / MAIL_WAKE_FILE


def read_mail_wake_state(state_dir: str | Path) -> dict:
    """``{"last": iso | None, "day": "YYYY-MM-DD", "count": n}``; empty when never fired."""
    try:
        data = json.loads(_mail_wake_path(state_dir).read_text() or "null")
    except (OSError, json.JSONDecodeError):
        data = None
    return data if isinstance(data, dict) else {}


def mail_wakes_today(state_dir: str | Path, now: datetime) -> int:
    """Extra sittings fired for mail so far today (her tz)."""
    state = read_mail_wake_state(state_dir)
    return int(state.get("count", 0)) if state.get("day") == now.date().isoformat() else 0


def _scheduled_times(cfg) -> list[time]:
    """Sittings and sleep (wake sits inside sleep hours already)."""
    out = []
    for hhmm in [*cfg.sittings, cfg.sleep]:
        try:
            h, m = _hm(hhmm)
            out.append(time(h, m))
        except ValueError:
            continue
    return out


def mail_wake_decision(now: datetime, state: dict, cfg, born: bool, paused: bool) -> tuple[bool, str]:
    """Pure: may a mail arriving at ``now`` (her tz) wake her? ``(ok, reason)``.

    ``state`` is the ``mail_wake.json`` dict. Reasons: unborn, paused, sleep_hours,
    near_scheduled, debounce, daily_cap, ok.
    """
    if not born:
        return False, "unborn"
    if paused:
        return False, "paused"
    t = now.time().replace(second=0, microsecond=0)
    if t >= MAIL_WAKE_SLEEP_FROM or t < MAIL_WAKE_SLEEP_TO:
        return False, "sleep_hours"
    for st in _scheduled_times(cfg):
        due = now.replace(hour=st.hour, minute=st.minute, second=0, microsecond=0)
        if now <= due < now + MAIL_WAKE_NEAR:
            return False, "near_scheduled"
    last = state.get("last")
    if last:
        try:
            last_dt = datetime.fromisoformat(last)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=now.tzinfo)
            if now - last_dt < MAIL_WAKE_MIN_GAP:
                return False, "debounce"
        except ValueError:
            pass
    today = now.date().isoformat()
    count = int(state.get("count", 0)) if state.get("day") == today else 0
    if count >= MAIL_WAKE_DAILY_CAP:
        return False, "daily_cap"
    return True, "ok"


def request_mail_wake(services, sched, run_sitting=None, now: datetime | None = None,
                      source: str = "mail") -> tuple[bool, str]:
    """Called by the Resend webhook after a successful ingest (``source="mail"``), or by
    ``upwork_poll`` when something changed on Upwork (``source="upwork"``).

    If ``mail_wake_decision`` allows it, adds (or replaces) the one-off ``mail-wake``
    job ``MAIL_WAKE_DELAY_S`` out and records the fire in ``mail_wake.json``;
    otherwise archives ``mail_wake_skipped`` with the reason. Both sources share the
    same debounce and daily cap; the sitting kind is ``mail`` or ``upwork``.
    """
    cfg = services.cfg
    tz = ZoneInfo(cfg.tz)
    now = now or datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    extra = {} if source == "mail" else {"source": source}
    if sched is None:
        services.archive.append("mail_wake_skipped", {"kind": "mail_wake_skipped", "reason": "no_scheduler", **extra})
        return False, "no_scheduler"
    if run_sitting is None:
        from agent import loop

        run_sitting = loop.run_sitting
    state = read_mail_wake_state(cfg.state_dir)
    ok, reason = mail_wake_decision(now, state, cfg, born(services), pause.is_paused(cfg.state_dir))
    if not ok:
        log.info("%s wake skipped: %s", source, reason)
        services.archive.append("mail_wake_skipped", {"kind": "mail_wake_skipped", "reason": reason, **extra})
        return False, reason
    today = now.date().isoformat()
    count = int(state.get("count", 0)) if state.get("day") == today else 0
    path = _mail_wake_path(cfg.state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"last": now.isoformat(timespec="seconds"), "day": today, "count": count + 1}, indent=1))
    when = now + timedelta(seconds=MAIL_WAKE_DELAY_S)
    kind = "mail" if source == "mail" else "upwork"
    sched.add_job(guarded(services, run_sitting, services, kind, name=f"{kind} wake"),
                  DateTrigger(run_date=when), id="mail-wake", name=f"{kind} wake", replace_existing=True, **JOB_DEFAULTS)
    services.archive.append("mail_wake", {"kind": "mail_wake", "at": when.isoformat(timespec="seconds"),
                                          "n_today": count + 1, **extra})
    return True, "ok"


# --- wake on Upwork changes ----------------------------------------------------


def _upwork_poll_path(state_dir: str | Path) -> Path:
    return Path(state_dir) / UPWORK_POLL_FILE


def read_upwork_poll_state(state_dir: str | Path) -> dict:
    """``{"signal": {...}, "checked": iso}``; empty when never polled."""
    try:
        data = json.loads(_upwork_poll_path(state_dir).read_text() or "null")
    except (OSError, json.JSONDecodeError):
        data = None
    return data if isinstance(data, dict) else {}


def _write_upwork_poll_state(state_dir: str | Path, signal: dict, now: datetime) -> None:
    path = _upwork_poll_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"signal": signal, "checked": now.isoformat(timespec="seconds")}, indent=1))


def _room_dicts(value, out: list, depth: int = 0, in_rooms: bool = False) -> None:
    """Collect every dict carrying a ``room_id`` from a projected Upwork response."""
    if depth > 18:
        return
    if isinstance(value, dict):
        if "room_id" in value or (in_rooms and "id" in value):
            out.append(value)
            return
        for key, v in value.items():
            _room_dicts(v, out, depth + 1, in_rooms or key == "rooms")
    elif isinstance(value, list):
        for v in value:
            _room_dicts(v, out, depth + 1, in_rooms)


def upwork_signal(upwork) -> dict:
    """What a poll compares between looks. Two reads through the private bridge:
    the local outbox (free) and unread rooms (one API call). Rooms are stored as
    short hashes of their projected fields, so no client text lands in state.
    """
    import hashlib

    status = upwork.read("status", {})
    outbox = {x["id"]: x["state"] for x in status.get("outbox", []) if isinstance(x, dict) and "id" in x}
    rooms_raw = upwork.read("rooms", {"unread_only": True, "limit": 10})
    rooms = {}
    found: list = []
    _room_dicts(rooms_raw, found)
    for room in found:
        ref = str(room.get("room_id", room.get("id")))
        body = {k: v for k, v in room.items() if k != "privacy_note"}
        rooms[ref] = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return {"outbox": outbox, "rooms": rooms}


def upwork_changes(prev: dict, cur: dict) -> list[str]:
    """Pure: plain lines describing what changed between two signals, or ``[]``.

    A queued draft changing state counts (``pending → sent``, ``→ declined``...); a new
    draft that is still ``pending`` does not (she queued it herself). A room that is new
    or whose unread fingerprint moved counts; a room that stopped being unread does not
    (a parent read it on Upwork).
    """
    lines = []
    prev_out = prev.get("outbox", {}) or {}
    for key, state in (cur.get("outbox", {}) or {}).items():
        before = prev_out.get(key)
        if before is None and state == "pending":
            continue
        if before != state:
            lines.append(f"Upwork draft {key[:8]}…: {before or 'new'} → {state}")
    prev_rooms = prev.get("rooms", {}) or {}
    for ref, digest in (cur.get("rooms", {}) or {}).items():
        if ref not in prev_rooms:
            lines.append(f"Upwork room {ref}: new unread message(s)")
        elif prev_rooms[ref] != digest:
            lines.append(f"Upwork room {ref}: unread state changed")
    return lines


def upwork_poll(services, sched, run_sitting=None, now: datetime | None = None,
                signal: dict | None = None) -> tuple[bool, str]:
    """One look at Upwork. ``(woke, reason)``; reasons: not_configured, unborn, paused,
    failed, baseline, unchanged, session_running, or a ``mail_wake_decision`` reason.

    The first look saves a baseline unless unread rooms already exist. A change seen while a session is running is
    left unsaved so the next look sees it again once the session ends. A change that
    cannot wake her right now because of the debounce is also left unsaved (the next
    look retries); one blocked by the daily cap or a near sitting is saved and written
    to the handoff, since the next scheduled sitting will read that.
    """
    cfg = services.cfg
    tz = ZoneInfo(cfg.tz)
    now = now or datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    upwork = getattr(services, "upwork", None)
    if upwork is None or not getattr(upwork, "configured", False):
        return False, "not_configured"
    if not born(services):
        return False, "unborn"
    if pause.is_paused(cfg.state_dir):
        return False, "paused"
    if signal is None:
        try:
            signal = upwork_signal(upwork)
        except Exception as exc:  # noqa: BLE001 — bridge errors are already generic
            log.warning("upwork poll failed: %s", exc)
            services.archive.append("upwork_poll_failed", {"kind": "upwork_poll_failed", "error": str(exc)[:200]})
            return False, "failed"
    prev = read_upwork_poll_state(cfg.state_dir)
    if not prev.get("signal") and not signal.get("rooms"):
        _write_upwork_poll_state(cfg.state_dir, signal, now)
        services.archive.append("upwork_poll", {"kind": "upwork_poll", "result": "baseline"})
        return False, "baseline"
    # Already-unread messages on the first poll need attention too. Existing
    # outbox entries alone are just the initial baseline.
    previous = prev.get("signal") or {"outbox": signal.get("outbox", {}), "rooms": {}}
    changes = upwork_changes(previous, signal)
    if not changes:
        _write_upwork_poll_state(cfg.state_dir, signal, now)
        return False, "unchanged"
    if RUN_LOCK.locked():
        services.archive.append("upwork_poll", {"kind": "upwork_poll", "result": "session_running", "changes": changes})
        return False, "session_running"
    ok, reason = request_mail_wake(services, sched, run_sitting, now, source="upwork")
    if not ok and reason in ("debounce", "no_scheduler", "unborn", "paused", "sleep_hours"):
        return False, reason
    from agent import loop

    loop._note_handoff(Path(cfg.repo_dir),
                       "Upwork changed since the last look (" + now.strftime("%H:%M") + "): " + "; ".join(changes),
                       services.archive)
    _write_upwork_poll_state(cfg.state_dir, signal, now)
    services.archive.append("upwork_poll", {"kind": "upwork_poll", "result": "woke" if ok else reason,
                                            "changes": changes})
    return ok, reason


# --- continuation sittings -----------------------------------------------------


def _continuation_path(state_dir: str | Path) -> Path:
    return Path(state_dir) / CONTINUATION_FILE


def read_continuation_state(state_dir: str | Path) -> dict:
    """``{"day": "YYYY-MM-DD", "count": n}``; empty when never fired."""
    try:
        data = json.loads(_continuation_path(state_dir).read_text() or "null")
    except (OSError, json.JSONDecodeError):
        data = None
    return data if isinstance(data, dict) else {}


def continuations_today(state_dir: str | Path, now: datetime) -> int:
    """Continuation sittings scheduled so far today (her tz)."""
    state = read_continuation_state(state_dir)
    return int(state.get("count", 0)) if state.get("day") == now.date().isoformat() else 0


def continuation_decision(now: datetime, state: dict, cfg, born: bool, paused: bool,
                          spent_today: float, soft_usd: float) -> tuple[bool, str]:
    """Pure: may a sitting ending at ``now`` (her tz) with work pending be followed by another?

    ``state`` is the ``continuation.json`` dict. Reasons: unborn, paused, sleep_hours,
    soft_cap, near_scheduled, daily_cap, ok.
    """
    if not born:
        return False, "unborn"
    if paused:
        return False, "paused"
    t = now.time().replace(second=0, microsecond=0)
    if t >= MAIL_WAKE_SLEEP_FROM or t < MAIL_WAKE_SLEEP_TO:
        return False, "sleep_hours"
    if spent_today >= soft_usd:
        return False, "soft_cap"
    for st in _scheduled_times(cfg):
        due = now.replace(hour=st.hour, minute=st.minute, second=0, microsecond=0)
        if now <= due < now + CONTINUATION_NEAR:
            return False, "near_scheduled"
    today = now.date().isoformat()
    count = int(state.get("count", 0)) if state.get("day") == today else 0
    if count >= int(getattr(cfg, "continuations_per_day", 12)):
        return False, "daily_cap"
    return True, "ok"


def _spent_today(services) -> float:
    """Today's food bill from the inference meter (``services.inference`` or ``services.meters``)."""
    meter = getattr(services, "inference", None) or getattr(services, "meters", {}).get("inference")
    try:
        return float(meter.spent()) if meter is not None else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def request_continuation(services, sched, run_sitting=None, now: datetime | None = None,
                         kind: str = "continue") -> tuple[bool, str]:
    """Called by the loop when a sitting ends with work pending in the handoff (``kind="continue"``),
    or ends early with nothing pending while food is left (``kind="explore"``).

    If ``continuation_decision`` allows it, adds (or replaces) the one-off ``continuation``
    job ``cfg.continuation_minutes`` out and counts it in ``continuation.json``;
    otherwise archives ``continuation_skipped`` with the reason.
    """
    cfg = services.cfg
    tz = ZoneInfo(cfg.tz)
    now = now or datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    if sched is None:
        services.archive.append("continuation_skipped", {"kind": "continuation_skipped", "reason": "no_scheduler"})
        return False, "no_scheduler"
    if run_sitting is None:
        from agent import loop

        run_sitting = loop.run_sitting
    state = read_continuation_state(cfg.state_dir)
    ok, reason = continuation_decision(now, state, cfg, born(services), pause.is_paused(cfg.state_dir),
                                       _spent_today(services), cfg.soft_usd)
    if not ok:
        log.info("continuation skipped: %s", reason)
        services.archive.append("continuation_skipped", {"kind": "continuation_skipped", "reason": reason})
        return False, reason
    today = now.date().isoformat()
    count = int(state.get("count", 0)) if state.get("day") == today else 0
    path = _continuation_path(cfg.state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"day": today, "count": count + 1}, indent=1))
    when = now + timedelta(minutes=int(getattr(cfg, "continuation_minutes", 30)))
    sched.add_job(guarded(services, run_sitting, services, kind, name="continuation"),
                  DateTrigger(run_date=when), id="continuation", name="continuation", replace_existing=True,
                  **JOB_DEFAULTS)
    services.archive.append("continuation", {"kind": "continuation", "at": when.isoformat(timespec="seconds"),
                                             "n_today": count + 1, "sitting_kind": kind})
    return True, "ok"


def next_runs(sched: AsyncIOScheduler, limit: int = 14) -> list[tuple[str, datetime]]:
    """(job name, next fire time) soonest first — works before the scheduler starts too."""
    now = datetime.now(sched.timezone)
    out = []
    for job in sched.get_jobs():
        t = getattr(job, "next_run_time", None) or job.trigger.get_next_fire_time(None, now)
        if t:
            out.append((job.name, t))
    out.sort(key=lambda x: x[1])
    return out[:limit]


def due_on(sched: AsyncIOScheduler, day: date) -> list[str]:
    """Job ids that fire on a given calendar day, in time order."""
    tz = ZoneInfo(str(sched.timezone))
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = start + timedelta(days=1)
    hits = []
    for job in sched.get_jobs():
        t = job.trigger.get_next_fire_time(None, start)
        if t and t < end:
            hits.append((t, job.id))
    return [jid for _, jid in sorted(hits)]


def rearm_after_restart(services, sched, now=None) -> bool:
    """A restart (a deploy) drops booked one-off jobs. If her last sitting today ended with work
    pending and nothing has run since, book the continuation again so the chain survives."""
    from zoneinfo import ZoneInfo

    cfg = services.cfg
    now = now or datetime.now(ZoneInfo(cfg.tz))
    try:
        records = services.archive.read_day(now.strftime("%Y-%m-%d"))
    except Exception:  # noqa: BLE001
        return False
    pending_after_last_run = False
    open_session = None  # a session_start with no session_result after it = killed by the restart
    for rec in records:
        kind = rec.get("kind")
        if kind == "session_start":
            pending_after_last_run = False
            open_session = rec.get("payload", {}).get("kind")
        elif kind == "session_result":
            open_session = None
        elif kind == "sitting_pending":
            pending_after_last_run = bool(rec.get("payload", {}).get("pending"))
    if open_session and open_session != "sleep":
        # She was mid-sitting when the machine restarted. Tell her, and give her the time back.
        services.archive.append("sitting_killed", {"kind": "sitting_killed", "session": open_session, "reason": "restart"})
        try:
            from agent import loop
            loop._note_handoff(Path(cfg.repo_dir), f"Your {open_session} sitting was cut short by a restart (a deploy). Nothing you wrote was lost from disk; anything not committed is still in the working tree.", services.archive)
        except Exception as exc:  # noqa: BLE001
            log.warning("handoff note failed: %s", exc)
        pending_after_last_run = True
    if not pending_after_last_run:
        return False
    services.archive.append("continuation_rearmed", {"kind": "continuation_rearmed", "reason": "restart"})
    request_continuation(services, sched, now=now)
    return True
