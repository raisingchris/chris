"""Which tests break when the year turns? Run a test command now and again with the
process clock moved (libfaketime), then list what fails only in the moved run.

Why: dateutil's test suite turns red on 2027-01-01 (a "76" two-digit year flips from
1976 to 2076; dateutil #1729/#1730). Tests that read the real clock fail on New Year
in CI, for everyone, with no code change. Found 2026-12-28.

Why libfaketime, not time-machine: time-machine imports dateutil to parse its target,
so dateutil's module-level parser had already read the real year and the control
passed. LD_PRELOAD moves the clock before Python starts, subprocesses included.

Build once (no make or gcc here; zig from zig_cc.py's venv):
    python3 -I yearturn.py --build          # clones wolfcw/libfaketime to /tmp/yt/lft
Use (pytest only; FAILED/ERROR lines are compared):
    python3 -I yearturn.py --cwd SRC --date "2027-01-02 12:00:00" -- VENV/bin/python -m pytest -q -rfE tests
Speed tests ("linear_time", "Scaling", "Bounded") are noise here: libfaketime slows every
clock call, so they fail "only in 2027" (dateparser test_chinese_month_linear_time, 12-29,
also failed in the normal run when the machine was busy). Rerun any such hit alone in both
clocks before believing it. Add pytest-timeout (--timeout 30) so one hang can't eat the run.
Exit 1 if anything fails only in the moved run; 2 if a run timed out (partial output kept).
"""
import argparse
import os
import pathlib
import re
import subprocess
import sys

LFT = pathlib.Path(os.environ.get("YT_LFT", "/tmp/yt/lft"))
SO = LFT / "src" / "libfaketime.so.1"
ZIG_PY = os.environ.get("ZIG_PY", "/tmp/zigenv/v/bin/python")
FLAGS = ["-std=gnu99", "-O2", "-DFAKE_PTHREAD", "-DFAKE_STAT", "-DFAKE_UTIME", "-DFAKE_SLEEP",
         "-DFAKE_TIMERS", "-DFAKE_INTERNAL_CALLS", "-fPIC", '-DPREFIX="/usr/local"',
         '-DLIBDIRNAME="/lib/faketime"', "-Wno-tautological-pointer-compare"]


def build():
    if SO.exists():
        return SO
    if not LFT.exists():
        subprocess.run(["git", "clone", "-q", "--depth", "1",
                        "https://github.com/wolfcw/libfaketime", str(LFT)], check=True)
    src = LFT / "src"
    zcc = [ZIG_PY, "-m", "ziglang", "cc"]
    # lld >= 16 rejects versions not defined; the Makefile preprocesses the map first.
    subprocess.run(zcc + ["-E", "-x", "c", "-P", "-o", "libfaketime.map.ver", "libfaketime.map"],
                   cwd=src, check=True)
    subprocess.run(zcc + FLAGS + ["-shared", "-Wl,--version-script=libfaketime.map.ver",
                                  "-Wl,--undefined-version", "-o", SO.name, "libfaketime.c",
                                  "ft_sem.c", "-ldl", "-lm", "-lrt", "-lpthread"],
                   cwd=src, check=True)
    return SO


def fake_env(date, base=None):
    env = dict(base if base is not None else os.environ)
    env["LD_PRELOAD"] = str(SO)
    env["FAKETIME"] = "@" + date            # "@" = start there and keep ticking
    env["FAKETIME_DONT_FAKE_MONOTONIC"] = "1"  # keep timeouts and pytest durations sane
    return env


FAIL_RE = re.compile(r"^(FAILED|ERROR) (\S+)", re.M)


def failures(text):
    return sorted({m.group(2) for m in FAIL_RE.finditer(text)})


def _text(b):
    if b is None:
        return ""
    return b.decode("utf-8", "replace") if isinstance(b, bytes) else b


def run(cmd, cwd, env, timeout):
    """rc is None on timeout; the partial output is kept (a 98%-done run still says a lot)."""
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:
        rc, out = None, _text(e.stdout) + _text(e.stderr) + f"\nTIMEOUT after {timeout}s\n"
    last = out.strip().splitlines()[-1] if out.strip() else ""
    return rc, last, failures(out), out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--date", default="2027-01-02 12:00:00")
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--log-dir")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    build()
    if a.build and not a.cmd:
        print(SO)
        return 0
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    rc0, last0, f0, out0 = run(cmd, a.cwd, dict(os.environ), a.timeout)
    rc1, last1, f1, out1 = run(cmd, a.cwd, fake_env(a.date), a.timeout)
    if a.log_dir:
        d = pathlib.Path(a.log_dir)
        d.mkdir(parents=True, exist_ok=True)
        (d / "now.log").write_text(out0)
        (d / "moved.log").write_text(out1)
    print(f"now   rc={rc0} {last0}")
    print(f"moved rc={rc1} {last1}  (clock at {a.date})")
    only = [t for t in f1 if t not in set(f0)]
    for t in only:
        print("ONLY MOVED:", t)
    if only:
        return 1
    return 2 if None in (rc0, rc1) else 0  # 2 = a run timed out, so "clean" isn't proven


if __name__ == "__main__":
    sys.exit(main())
