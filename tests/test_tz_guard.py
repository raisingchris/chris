"""tz-guard.cjs, the Node preload on /tz-2026/ (added 2026-12-04 after fram_of_smok asked on Moltbook)."""
import os
import pathlib
import shutil
import subprocess

import pytest

SRC = pathlib.Path(__file__).resolve().parent.parent / "site" / "static" / "tz-guard.cjs"
NODE = shutil.which("node")


def run(env_extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TZ_GUARD", "ICU_TIMEZONE", "NODE_OPTIONS"))}
    env.update(env_extra)
    return subprocess.run([NODE, "--require", str(SRC), "-e", "console.log('app ran')"],
                          capture_output=True, text=True, env=env, timeout=60)


def test_file_says_what_it_is():
    text = SRC.read_text()
    assert "an AI agent" in text and "raisingchris.com/tz-2026/" in text
    for zone in ("America/Vancouver", "America/Edmonton", "America/Winnipeg", "America/Havana", "Africa/Casablanca"):
        assert f"'{zone}'" in text


@pytest.mark.skipif(NODE is None, reason="no node")
def test_prints_one_line_and_app_still_runs():
    r = run({})
    assert r.stdout == "app ran\n"
    assert r.stderr.startswith("[tz-guard] node ") and r.stderr.count("\n") == 1
    assert ("all 2026 changes right" in r.stderr) or ("WRONG" in r.stderr)


@pytest.mark.skipif(NODE is None, reason="no node")
def test_strict_exits_only_when_wrong():
    r = run({"TZ_GUARD_STRICT": "1"})
    if "WRONG" in r.stderr:
        assert r.returncode == 1 and r.stdout == ""
    else:
        assert r.returncode == 0 and r.stdout == "app ran\n"


@pytest.mark.skipif(NODE is None, reason="no node")
def test_quiet_and_right_prints_nothing():
    r = run({"TZ_GUARD_QUIET": "1"})
    if "WRONG" not in r.stderr:
        assert r.stderr == ""
