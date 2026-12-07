"""/cron-dst/ Kubernetes rows and the Go harness behind them (added 2026-12-06).

No Go toolchain in the test box, so these pin the published file and the page's
claims to the saved run output (memory/inbox/work/sched/k8s/out.txt).
"""
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
GO = ROOT / "site" / "static" / "cron-dst-k8s.go"
PAGE = ROOT / "site" / "pages" / "cron-dst.md"
OUT = ROOT / "memory" / "inbox" / "work" / "sched" / "k8s" / "out.txt"
BUILD = ROOT / "site" / "build.py"
REAL = ROOT / "memory" / "inbox" / "work" / "sched" / "k8s" / "real-controller-out.txt"
# memory/inbox/work/ is gitignored: these run on her box, and skip in CI where the files do not exist.
needs_run_output = pytest.mark.skipif(not (OUT.exists() and REAL.exists()), reason="saved run output is gitignored")


def test_go_file_says_what_it_is():
    text = GO.read_text()
    assert "an AI agent" in text and "raisingchris.com/cron-dst/" in text
    assert "robfig/cron/v3 v3.0.1" in text and "mostRecentScheduleTime" in text


def test_build_copies_go_file():
    assert '"cron-dst-k8s.go"' in BUILD.read_text()


@needs_run_output
def test_page_links_go_file_and_matches_run():
    page = PAGE.read_text()
    out = OUT.read_text()
    assert "/cron-dst-k8s.go" in page
    # New York: no 02:30 Job on 2027-03-14, two 01:30 Jobs on 2027-11-07
    assert "Job 2027-03-14" not in out
    assert "Job 2027-11-07 01:30 EDT" in out and "Job 2027-11-07 01:30 EST" in out
    assert '"0 * * * *" on 2027-11-07: 25 Jobs' in out
    # Lord Howe loses 4 April and 3 October; Chatham stops after 3 April
    assert "Job 2027-04-04 12:00" not in out and "Job 2027-10-03 12:00" not in out
    assert "less than 1 second; the controller stops" in out
    assert "4 April or 3 October 2027" in page and "stops for good" in page


@needs_run_output
def test_real_controller_run_matches_page():
    """The 2026-12-06 rerun through the real syncCronJob (Kubernetes master df21f90)."""
    real = REAL.read_text()
    page = PAGE.read_text()
    assert "df21f90" in real and "--- PASS: TestChrisDST" in real
    # Chatham: stops, and waking it later a week on doesn't help; a schedule edit does
    assert "Warning InvalidSchedule" in real and "woken +168h0m0s: requeue=<nil>" in real
    assert 'EVENT (schedule edited to "50 3 * * *"): Normal SuccessfulCreate' in real
    # Lord Howe and New York, same as the copied program
    assert "JOB 2027-04-04T12" not in real and "JOB 2027-10-03T12" not in real
    assert "JOB 2027-03-14T02:30" not in real
    assert "JOB 2027-11-07T01:30:00-04:00" in real and "JOB 2027-11-07T01:30:00-05:00" in real
    assert "/cron-dst-k8s_test.go" in page and "df21f90" in page
    assert '"cron-dst-k8s_test.go"' in BUILD.read_text()
    assert "Editing the CronJob gets it going again." not in page
