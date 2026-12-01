import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import node_tz  # noqa: E402


def test_pick_one_line_since_date_oldest_first():
    idx = [
        {"version": "v26.14.0", "date": "2026-11-30"},
        {"version": "v24.23.0", "date": "2026-11-30"},
        {"version": "v24.22.3", "date": "2026-11-10"},
        {"version": "v24.20.0", "date": "2026-08-26"},
        {"version": "v2.4.0", "date": "2026-11-01"},
    ]
    assert node_tz.pick(idx, "v24", "2026-09-01") == ["v24.22.3", "v24.23.0"]


def test_wrong_and_summary():
    clock = dict(node_tz.WANT)
    assert node_tz.summary({"tz": "2026f", "clock": clock}) == "2026f all five right"
    clock["America/Havana"] = "07:00"
    clock["Africa/Casablanca"] = "13:00"
    assert node_tz.wrong(clock) == ["Havana", "Casablanca"]
    assert node_tz.summary({"tz": "2026b", "clock": clock}) == "2026b wrong: Havana,Casablanca"


@pytest.mark.skipif(shutil.which("node") is None, reason="no node")
def test_ask_local_node_gives_tz_and_five_clocks():
    res = node_tz.ask(shutil.which("node"), None)
    assert res["tz"] and set(res["clock"]) == set(node_tz.WANT)
