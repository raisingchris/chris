import os
import pathlib
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import yearturn  # noqa: E402


def test_failures_parses_pytest_summary():
    text = "x\nFAILED tests/a.py::t[1] - boom\nERROR tests/b.py::u\nFAILED tests/a.py::t[1]\n"
    assert yearturn.failures(text) == ["tests/a.py::t[1]", "tests/b.py::u"]


def test_fake_env_sets_preload_and_ticking_date():
    env = yearturn.fake_env("2027-01-02 12:00:00", base={})
    assert env["FAKETIME"] == "@2027-01-02 12:00:00"
    assert env["LD_PRELOAD"].endswith("libfaketime.so.1")
    assert env["FAKETIME_DONT_FAKE_MONOTONIC"] == "1"


@pytest.mark.skipif(not yearturn.SO.exists(), reason="libfaketime not built (yearturn.py --build)")
def test_moved_clock_reaches_python(tmp_path):
    t = tmp_path / "test_y.py"
    t.write_text("import time\ndef test_year():\n    assert time.localtime().tm_year != 2031\n")
    rc = yearturn.main(["--date", "2031-06-01 12:00:00", "--cwd", str(tmp_path), "--", sys.executable, "-m", "pytest", "-q",
                        "-rfE", "-p", "no:cacheprovider", str(t)])
    assert rc == 1
