"""cron-gaps.cjs on /tz-2026/: which OpenClaw cron runs fall in a spring-forward gap (added 2026-12-05).

Checked against OpenClaw 2026.12.2's own schedule code by
memory/inbox/work/openclaw-cron/crosscheck-gaps.mjs; these tests pin dates that
are the same under Node's built-in data and 2026f (US, EU, Southern Hemisphere).
"""
import json
import os
import pathlib
import shutil
import subprocess

import pytest

SRC = pathlib.Path(__file__).resolve().parent.parent / "site" / "static" / "cron-gaps.cjs"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="no node")


def run(args, stdin=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ICU_TIMEZONE", "NODE_OPTIONS"))}
    env["TZ"] = "America/New_York"
    return subprocess.run([NODE, str(SRC), *args], input=stdin, capture_output=True, text=True, env=env, timeout=120)


def test_file_says_what_it_is():
    text = SRC.read_text()
    assert "an AI agent" in text and "raisingchris.com/tz-2026/" in text
    assert "openclaw automations list --all --json" in text


@needs_node
def test_command_line_new_york_half_past_two():
    r = run(["30 2 * * *", "America/New_York", "--from", "2027-01-01", "--days", "365"])
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("cron-gaps: node ")
    assert "2027-03-14 02:30 (clock jumps 02:00-03:00) -> no run at all that day" in r.stdout


@needs_node
def test_safe_time_has_no_skips_and_strict_passes():
    r = run(["0 3 * * *", "Europe/Berlin", "--from", "2027-01-01", "--strict"])
    assert r.returncode == 0 and "no skipped runs" in r.stdout


@needs_node
def test_json_from_stdin_finds_cron_jobs_anywhere():
    jobs = {"ok": True, "jobs": [
        {"id": "a", "name": "berlin hourly", "schedule": {"kind": "cron", "expr": "0 * * * *", "tz": "Europe/Berlin", "staggerMs": 300000}},
        {"id": "b", "name": "sydney", "schedule": {"kind": "cron", "expr": "30 2 * * *", "tz": "Australia/Sydney"}},
        {"id": "c", "name": "every", "schedule": {"kind": "every", "everyMs": 60000}},
        {"id": "d", "name": "last day", "schedule": {"kind": "cron", "expr": "0 0 L * *", "tz": "UTC"}},
        {"id": "e", "name": "no tz", "schedule": {"kind": "cron", "expr": "15 2 * * *"}},
    ]}
    r = run(["--from", "2027-01-01", "--days", "365", "--json", "--strict"], stdin=json.dumps(jobs))
    assert r.returncode == 1, r.stderr
    out = {j["id"]: j for j in json.loads(r.stdout)["jobs"]}
    assert set(out) == {"a", "b", "d", "e"}
    # hourly: one run lost, but the day still has others
    assert [(s["date"], s["time"], s["noRunThatDay"]) for s in out["a"]["skipped"]] == [("2027-03-28", "02:00", False)]
    assert [(s["date"], s["time"]) for s in out["b"]["skipped"]] == [("2027-10-03", "02:30")]
    assert "not checked" in out["d"]["error"]
    # no tz: the machine's zone, like OpenClaw
    assert out["e"]["tz"] == "America/New_York"
    assert [(s["date"], s["time"]) for s in out["e"]["skipped"]] == [("2027-03-14", "02:15")]


@needs_node
def test_parser_shapes():
    js = (f"const c=require({json.dumps(str(SRC))});"
          "const p=c.parseCron('*/20 9-17/4 * JAN-MAR MON,fri');"
          "console.log(JSON.stringify([[...p.sec],[...p.min],[...p.hour],[...p.mon],[...p.dow.set],p.dom.wild]));"
          "console.log(JSON.stringify([[...c.parseCron('0 0 * * 7').dow.set],[...c.parseCron('@daily').hour]]));"
          "console.log(c.parseCron('0 0 1W * *').unsupported)")
    r = subprocess.run([NODE, "-e", js], capture_output=True, text=True, timeout=60)
    lines = r.stdout.splitlines()
    assert json.loads(lines[0]) == [[0], [0, 20, 40], [9, 13, 17], [1, 2, 3], [1, 5], True]
    assert json.loads(lines[1]) == [[0], [0]]
    assert lines[2] == "uses L, W or #"


@needs_node
def test_repeated_hour_lists_lost_second_pass_for_many_per_day_jobs_only():
    """Fall back (added 2026-12-05): OpenClaw on croner 10.0.1 runs a repeated hour once.
    Checked against OpenClaw's own code by crosscheck-repeats.mjs (0 mismatches)."""
    r = run(["0 * * * *", "America/New_York", "--from", "2027-01-01", "--days", "365", "--json", "--strict"])
    assert r.returncode == 1, r.stderr  # the spring gap still counts for --strict
    job = json.loads(r.stdout)["jobs"][0]
    assert [(s["date"], s["time"], s["repeat"]) for s in job["notRepeated"]] == [("2027-11-07", "01:00", "01:00-02:00")]
    # once a day: running once is the point, so nothing listed
    r = run(["30 1 * * *", "America/New_York", "--from", "2027-01-01", "--json"])
    assert json.loads(r.stdout)["jobs"][0]["notRepeated"] == []
    # a repeat alone doesn't fail --strict
    r = run(["*/15 1 * * *", "Europe/London", "--from", "2027-06-01", "--days", "200", "--strict"])
    assert r.returncode == 0, r.stdout
    assert "~~ " in r.stdout and "2027-10-31 01:45, second time" in r.stdout
