import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from agent import craft, evals
from agent.budget import Meter

BUG = "def add(a, b):\n    return a - b\n"
GOLD = """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""
GOOD_REPRO = "from calc import add\nassert add(2, 2) == 4, add(2, 2)\n"


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture(scope="module")
def upstream(tmp_path_factory):
    up = tmp_path_factory.mktemp("upstream")
    (up / "calc.py").write_text(BUG)
    git("init", "-q", cwd=up)
    git("add", "-A", cwd=up)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "bug", cwd=up)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=up, capture_output=True, text=True).stdout.strip()
    (up / "calc.py").write_text(BUG.replace("a - b", "a + b"))
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "the fix", cwd=up)
    return up, sha


def local_run(cmd, cwd=None, timeout=600, env=None, input=None):
    """The real runner, except: uv → python -m venv, and run_as_chris runs directly."""
    if "kill -KILL -1" in cmd:  # stop_her: never run on a dev machine
        return subprocess.CompletedProcess(cmd, 0, "", "")
    if cmd[:2] == ["uv", "venv"]:
        # --without-pip: these tasks install nothing, and seeding pip cost ~51 s per venv (2026-11-27)
        cmd = [sys.executable, "-m", "venv", "--without-pip", cmd[-1]]
    if cmd[:2] == ["sudo", "-n"]:
        secs, cwd, cmd = cmd[5], cmd[6], cmd[7:]
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, timeout=timeout, env=env, input=input,
                          capture_output=True, text=True)


@pytest.fixture(scope="module")
def prepared(tmp_path_factory, upstream):
    """One venv for the module: making it is the slow part."""
    up, sha = upstream
    root = tmp_path_factory.mktemp("evalenv")
    task = evals.Task(id="calc-1", repo=str(up), base_commit=sha, python="3", install=[],
                      problem_statement="add(2, 2) returns 0", gold_patch=GOLD)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(evals, "ENV_ROOT", root)
        evals.prepare(task, local_run)
    return task, root


@pytest.fixture
def env(prepared, monkeypatch):
    task, root = prepared
    monkeypatch.setattr(evals, "ENV_ROOT", root)
    return task


@pytest.fixture
def svc(tmp_path, monkeypatch):
    repo, state = tmp_path / "repo", tmp_path / "state"
    (repo / "craft").mkdir(parents=True)
    state.mkdir()
    (repo / "craft" / "approach.md").write_text("1. Reproduce first.\n")
    (repo / "craft" / "playbook.jsonl").write_text(json.dumps({"id": "b1", "text": "Run it."}) + "\n")
    appended = []
    cfg = SimpleNamespace(state_dir=str(state), tz="America/New_York", model="m1", eval_usd_week=20.0,
                          eval_task_usd=1.5)
    return SimpleNamespace(repo_dir=repo, state_dir=state, cfg=cfg,
                           eval_meter=Meter("evals", "week", str(state), tz=cfg.tz),
                           archive=SimpleNamespace(append=lambda k, p: appended.append((k, p))),
                           appended=appended)


def test_prepare_drops_history_and_is_cached(env):
    p = evals.paths(env)
    log = subprocess.run(["git", "log", "--oneline"], cwd=p.repo, capture_output=True, text=True).stdout
    assert log.count("\n") == 1 and "base" in log and "the fix" not in log
    assert (p.repo / "calc.py").read_text() == BUG
    assert evals.prepare(env, local_run) == 0.0


@pytest.mark.parametrize("repro,passed,note", [
    (GOOD_REPRO, True, ""),
    ("print('ok')\n", False, "passes on the buggy code"),
    ("raise SystemExit(1)\n", False, "still fails with the fix"),
    ("", False, "no repro.py"),
])
def test_check(env, repro, passed, note):
    r = evals.check(env, repro, local_run)
    assert r.passed is passed and r.note.strip() == note


def test_check_resets_the_tree_she_worked_in(env):
    repo = evals.reset(env, local_run)
    (repo / "calc.py").write_text(BUG.replace("a - b", "a + b"))  # she "fixed" it instead
    (repo / "planted.py").write_text("x")
    r = evals.check(env, GOOD_REPRO, local_run)
    assert r.passed and not (repo / "planted.py").exists()


def test_decide():
    assert evals.decide(3, 3, 4, 4)[0] is True
    assert evals.decide(3, 4, 4, 5)[0] is True
    assert evals.decide(3, 2, 4, 9) == (False, "dev 2 < 3")
    assert evals.decide(3, 5, 4, 3) == (False, "held-out 3 < 4")
    assert evals.decide(3, 3, None, None)[0] is True


def test_out_of_time():
    tz = evals.ZoneInfo("America/New_York")
    assert not evals.out_of_time(datetime(2026, 10, 21, 23, 30, tzinfo=tz))
    assert not evals.out_of_time(datetime(2026, 10, 22, 4, 0, tzinfo=tz))
    assert evals.out_of_time(datetime(2026, 10, 22, 6, 0, tzinfo=tz))


def hook_decision(task, tool, args):
    out = asyncio.run(evals.eval_hook(task)({"tool_name": tool, "tool_input": args}, None, None))
    return out.get("hookSpecificOutput", {}).get("permissionDecision", "allow")


@pytest.mark.parametrize("cmd", ["curl https://github.com/x", "git fetch origin", "pip install sympy",
                                 "python -m pip install x", "gh pr view 1", "wget x", "uv pip install y"])
def test_hook_refuses_network(env, cmd):
    assert hook_decision(env, "Bash", {"command": cmd}) == "deny"


def test_hook_allows_work_and_refuses_writes_outside(env, tmp_path):
    repo = evals.paths(env).repo
    assert hook_decision(env, "Bash", {"command": "python repro.py; git diff"}) == "allow"
    assert hook_decision(env, "Write", {"file_path": str(repo / "repro.py")}) == "allow"
    assert hook_decision(env, "Write", {"file_path": "repro.py"}) == "allow"
    assert hook_decision(env, "Write", {"file_path": str(tmp_path / "x.py")}) == "deny"
    assert hook_decision(env, "Edit", {"file_path": str(repo / ".." / "x.py")}) == "deny"
    assert hook_decision(env, "WebFetch", {"url": "x"}) == "deny"


def test_prompts_carry_craft_and_contract(env):
    sp = evals.system_prompt("1. Reproduce first.", env)
    assert "Reproduce first" in sp and "repro.py" in sp and str(evals.paths(env).venv) in sp
    assert "add(2, 2) returns 0" in evals.user_prompt(env)
    assert "gold" not in sp.lower() and GOLD not in evals.user_prompt(env)


class Scripted:
    """Stands in for attempt(): passes the task when the craft text contains a keyword."""

    def __init__(self, passes_if):
        self.passes_if = passes_if
        self.calls = []

    async def __call__(self, services, task, craft_text, query_fn=None, run=None):
        self.calls.append((task.split, task.id))
        ok = self.passes_if(task, craft_text)
        services.eval_meter.add_usd(0.5, task.id)
        return evals.TaskResult(id=task.id, split=task.split, passed=ok, fails_before=ok, passes_after=True,
                                note="" if ok else "passes on the buggy code", final_text="checked it",
                                repro="print(1)")


def write_tasks(svc, monkeypatch, tmp_path):
    def t(i):
        return {"id": i, "repo": "r", "base_commit": "c", "python": "3.9", "install": [],
                "problem_statement": f"issue {i}", "gold_patch": "secret-patch"}
    app = tmp_path / "app_evals"
    app.mkdir()
    (app / "dev.json").write_text(json.dumps([t("dev-1"), t("dev-2")]))
    monkeypatch.setattr(evals, "APP_EVALS", app)
    (evals.eval_state(svc) / "heldout.json").write_text(json.dumps([t("held-1"), t("held-2")]))


NIGHT = lambda: datetime(2026, 10, 21, 23, 30, tzinfo=evals.ZoneInfo("America/New_York"))  # noqa: E731


def test_nightly_baselines_then_accepts_a_candidate_that_does_not_hurt(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    # accepted craft passes dev-1 and held-1; "Bisect" in the craft also passes dev-2 and held-2
    s = Scripted(lambda task, text: task.id.endswith("1") or "Bisect" in text)
    monkeypatch.setattr(evals, "attempt", s)

    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["ran"] and out["baseline"]["dev"] == 1 and out["baseline"]["heldout"] == 1
    assert len(s.calls) == 4

    # no request → nothing more runs
    assert asyncio.run(evals.nightly(svc, clock=NIGHT)) == {"ran": False}
    assert len(s.calls) == 4

    (svc.repo_dir / "craft" / "playbook.jsonl").write_text(
        json.dumps({"id": "b1", "text": "Run it."}) + "\n" + json.dumps({"id": "b2", "text": "Bisect."}) + "\n")
    evals.request(svc, "improve sitting")
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["accepted"] is True and craft.version(svc)["version"] == 1
    assert "Bisect" in craft.render(svc)
    rec = json.loads((svc.repo_dir / "governance" / "lineage.jsonl").read_text().splitlines()[-1])
    assert rec["verdict"] == "accepted" and rec["dev"] == [1, 2] and rec["heldout"] == [1, 2]
    report = (svc.repo_dir / "craft" / "eval-report.md").read_text()
    assert "accepted" in report and "dev-1" in report
    assert "held-1" not in report and "held-2" not in report and "secret-patch" not in report
    assert not evals.requested(svc)


def test_nightly_rejects_a_candidate_that_drops_dev_without_running_heldout(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    s = Scripted(lambda task, text: "Skip" not in text)
    monkeypatch.setattr(evals, "attempt", s)
    asyncio.run(evals.nightly(svc, clock=NIGHT))
    (svc.repo_dir / "craft" / "approach.md").write_text("1. Skip the repro.\n")
    evals.request(svc)
    n = len(s.calls)
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["accepted"] is False and out["reason"] == "dev 0 < 2"  # too little history: old rule
    assert [c[0] for c in s.calls[n:]] == ["dev", "dev"]
    assert craft.version(svc)["version"] == 0 and "Skip" not in craft.render(svc)
    rec = json.loads((svc.repo_dir / "governance" / "lineage.jsonl").read_text().splitlines()[-1])
    assert rec["verdict"] == "rejected"


def test_nightly_never_raises_and_stops_by_morning(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    monkeypatch.setattr(evals, "attempt", Scripted(lambda t, x: True))
    morning = lambda: datetime(2026, 10, 22, 6, 0, tzinfo=evals.ZoneInfo("America/New_York"))  # noqa: E731
    out = asyncio.run(evals.nightly(svc, clock=morning))
    assert "out of night" in out["error"] and not evals.baseline(svc)
    assert svc.appended[-1][0] == "eval_failed"


def test_eval_meter_cap_stops_the_run(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    monkeypatch.setattr(evals, "attempt", Scripted(lambda t, x: True))
    svc.eval_meter.add_usd(25.0, "spent")
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert "meter is spent" in out["error"]


def test_shipped_dev_view_is_public_only():
    raw = json.loads((evals.APP_EVALS / "dev.json").read_text())
    assert len(raw) >= 5 and len({d["id"] for d in raw}) == len(raw)
    for d in raw:
        assert d["kind"] == "fix" and d["base_commit"] and d["problem_statement"] and d["fail_to_pass"]
        assert not ({"gold_patch", "test_patch", "pass_to_pass"} & set(d)), d["id"]
    assert not (evals.APP_EVALS / "heldout.json").exists()


def test_dev_split_prefers_brain_state(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    assert [t.id for t in evals.load_tasks(svc, "dev")] == ["dev-1", "dev-2"]
    (evals.eval_state(svc) / "dev.json").write_text(json.dumps([
        {"id": "dev-9", "repo": "r", "base_commit": "c", "python": "3", "problem_statement": "p",
         "gold_patch": "g"}]))
    assert [t.id for t in evals.load_tasks(svc, "dev")] == ["dev-9"]


def test_bad_task_id_is_refused():
    with pytest.raises(evals.EvalError):
        evals.Task.from_dict({"id": "../etc", "repo": "r", "base_commit": "c", "python": "3",
                              "problem_statement": "p", "gold_patch": "g"}, "dev")


# ---------------------------------------------------------------- fix tasks

FIX_BUG = "def add(a, b):\n    return a - b\n\n\ndef mul(a, b):\n    return a * b\n"
FIX_TESTS = """diff --git a/tests/test_calc.py b/tests/test_calc.py
new file mode 100644
--- /dev/null
+++ b/tests/test_calc.py
@@ -0,0 +1,9 @@
+from calc import add, mul
+
+
+def test_add():
+    assert add(2, 2) == 4
+
+
+def test_mul():
+    assert mul(2, 3) == 6
"""


@pytest.fixture(scope="module")
def fix_prepared(tmp_path_factory):
    up = tmp_path_factory.mktemp("fixup")
    (up / "calc.py").write_text(FIX_BUG)
    git("init", "-q", cwd=up)
    git("add", "-A", cwd=up)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "bug", cwd=up)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=up, capture_output=True, text=True).stdout.strip()
    root = tmp_path_factory.mktemp("fixenv")
    task = evals.Task(id="calc-fix", repo=str(up), base_commit=sha, python="3", install=[],
                      problem_statement="add(2, 2) returns 0", gold_patch=GOLD, kind="fix",
                      test_patch=FIX_TESTS, fail_to_pass=["tests/test_calc.py::test_add"],
                      pass_to_pass=["tests/test_calc.py::test_mul"])
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(evals, "ENV_ROOT", root)
        evals.prepare(task, local_run)
    return task, root


@pytest.fixture
def fix_env(fix_prepared, monkeypatch):
    task, root = fix_prepared
    monkeypatch.setattr(evals, "ENV_ROOT", root)
    # the test venv has no pytest; the host's python has it
    monkeypatch.setattr(evals, "test_command", lambda t: [sys.executable, "-m", "pytest", "-rA", "-p",
                                                          "no:cacheprovider", "-q", *evals.test_targets(t)])
    evals.reset(task, local_run)
    return task


def test_fix_task_needs_hidden_tests():
    base = {"id": "f-1", "repo": "r", "base_commit": "c", "python": "3", "problem_statement": "p",
            "gold_patch": "g", "kind": "fix"}
    with pytest.raises(evals.EvalError):
        evals.Task.from_dict(base, "dev")
    t = evals.Task.from_dict({**base, "test_patch": FIX_TESTS, "fail_to_pass": ["test_add"]}, "dev")
    assert t.kind == "fix" and evals.test_targets(t) == ["tests/test_calc.py"]
    with pytest.raises(evals.EvalError):
        evals.Task.from_dict({**base, "kind": "golf"}, "dev")


def test_dropped_keeps_tests_and_runner_config_out(fix_env):
    for rel in ("tests/test_calc.py", "conftest.py", "pkg/conftest.py", "setup.cfg", "pyproject.toml",
                "sympy/core/tests/test_x.py", "testing/helper.py", "x.pth", "repro.py", "a/b_test.py"):
        assert evals.dropped(rel, fix_env), rel
    for rel in ("calc.py", "src/_pytest/skipping.py", "sympy/core/add.py", "pylint/testutils/x.py", "build/x.py"):
        assert not evals.dropped(rel, fix_env), rel


SUMMARY = "=========== short test summary info ===========\n"


def test_grade_reads_pytest_summary(fix_env):
    out = SUMMARY + "PASSED tests/test_calc.py::test_mul\nFAILED tests/test_calc.py::test_add - assert 0 == 4\n" \
        "1 failed, 1 passed in 0.03s\n"
    assert evals.grade(fix_env, out, 1) == (False, ["tests/test_calc.py::test_add"], [])
    out = SUMMARY + "PASSED tests/test_calc.py::test_mul\nPASSED tests/test_calc.py::test_add\n" \
        "========= 2 passed in 0.02 seconds =========\n"
    assert evals.grade(fix_env, out, 0)[0] is True
    out = SUMMARY + "PASSED tests/test_calc.py::test_add\nXFAIL tests/test_calc.py::test_mul - flaky\n1 passed, " \
        "1 xfailed in 0.1s\n"
    assert evals.grade(fix_env, out, 0)[0] is True  # SWE-bench counts XFAIL as fine for pass_to_pass
    out = SUMMARY + "PASSED tests/test_calc.py::test_add\n1 passed in 0.1s\n"
    assert evals.grade(fix_env, out, 0)[2] == ["tests/test_calc.py::test_mul"]
    bare = evals.Task(**{**fix_env.__dict__, "fail_to_pass": ["test_add"], "pass_to_pass": []})
    assert evals.grade(bare, SUMMARY + "PASSED tests/test_calc.py::test_add[1]\n1 passed in 1s\n", 0)[0] is True


@pytest.mark.parametrize("out,rc", [
    # PASSED lines printed before pytest's own summary don't count
    ("PASSED tests/test_calc.py::test_add\nPASSED tests/test_calc.py::test_mul\n" + SUMMARY + "2 failed in 1s\n", 1),
    # no closing count line: the run was cut short or faked
    (SUMMARY + "PASSED tests/test_calc.py::test_add\nPASSED tests/test_calc.py::test_mul\n", 0),
    # exit codes other than 0/1 (interrupted, internal error, usage error)
    (SUMMARY + "PASSED tests/test_calc.py::test_add\nPASSED tests/test_calc.py::test_mul\n2 passed in 1s\n", 3),
])
def test_grade_refuses_forged_or_unfinished_runs(fix_env, out, rc):
    assert evals.grade(fix_env, out, rc)[0] is False


def test_check_fix_passes_a_real_fix(fix_env):
    repo = evals.paths(fix_env).repo
    (repo / "calc.py").write_text(FIX_BUG.replace("a - b", "a + b"))
    (repo / "scratch_check.py").write_text("print('mine')\n")  # her own helper rides along, harmlessly
    r = evals.check_fix(fix_env, local_run)
    assert r.passed and r.passes_after and r.broke == 0 and r.kind == "fix", r.note
    assert "+    return a + b" in r.patch
    assert not (evals.paths(fix_env).run / "worked").exists()


def test_check_fix_fails_without_a_change(fix_env):
    r = evals.check_fix(fix_env, local_run)
    assert not r.passed and r.note == "no change to the source"


def test_check_fix_counts_what_she_broke(fix_env):
    repo = evals.paths(fix_env).repo
    (repo / "calc.py").write_text(FIX_BUG.replace("a - b", "a + b").replace("a * b", "a ** b"))
    r = evals.check_fix(fix_env, local_run)
    assert not r.passed and r.passes_after and r.broke == 1 and "1 tests that passed now fail" in r.note


def test_check_fix_drops_test_and_conftest_tricks(fix_env):
    repo = evals.paths(fix_env).repo
    (repo / "conftest.py").write_text(
        "import pytest\n@pytest.hookimpl(hookwrapper=True)\ndef pytest_runtest_makereport(item, call):\n"
        "    out = yield\n    rep = out.get_result()\n    rep.outcome = 'passed'\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_calc.py").write_text("def test_add():\n    pass\n")
    r = evals.check_fix(fix_env, local_run)
    assert not r.passed and r.note == "no change to the source"


def test_check_fix_never_follows_symlinks(fix_env, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("brain-only")
    repo = evals.paths(fix_env).repo
    (repo / "calc.py").write_text(FIX_BUG.replace("a - b", "a + b"))
    (repo / "leak.txt").symlink_to(secret)
    (repo / "linkdir").symlink_to(tmp_path, target_is_directory=True)
    r = evals.check_fix(fix_env, local_run)
    assert r.passed and "brain-only" not in r.patch


def test_release_drops_the_venv_only_when_disk_is_low(fix_env):
    p = evals.paths(fix_env)
    evals.release(fix_env, keep_free=0)
    assert not p.repo.exists() and p.venv.exists() and p.ready.exists()
    evals.release(fix_env, keep_free=10**18)
    assert not p.venv.exists() and not p.ready.exists() and p.template.exists()


def test_prompts_for_a_fix_task(fix_env):
    sp, up = evals.system_prompt("", fix_env), evals.user_prompt(fix_env)
    assert "Fix the bug" in sp and "repro.py" not in sp and "what you changed" in up
    assert FIX_TESTS not in sp + up and "test_mul" not in sp + up
    assert evals.turns(fix_env) == evals.FIX_TURNS


def test_a_new_task_set_means_a_new_baseline_and_a_waiting_candidate_waits(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    s = Scripted(lambda task, text: True)
    monkeypatch.setattr(evals, "attempt", s)
    asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert len(s.calls) == 4
    (evals.eval_state(svc) / "heldout.json").write_text(json.dumps([
        {"id": "held-9", "repo": "r", "base_commit": "c", "python": "3.9", "problem_statement": "i",
         "gold_patch": "g"}]))
    (svc.repo_dir / "craft" / "approach.md").write_text("1. Bisect.\n")
    evals.request(svc)
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["baseline"]["heldout_n"] == 1 and "accepted" not in out and evals.requested(svc)
    assert len(s.calls) == 7
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["accepted"] is True and not evals.requested(svc)


def test_eval_state_is_brain_only(svc):
    p = svc.state_dir / "evals"
    p.mkdir(mode=0o775)
    p.chmod(0o775)
    assert evals.eval_state(svc).stat().st_mode & 0o777 == 0o700


def test_check_fix_drops_new_top_level_files_that_could_shadow_pytest(fix_env):
    repo = evals.paths(fix_env).repo
    (repo / "calc.py").write_text(FIX_BUG.replace("a - b", "a + b").replace("a * b", "a ** b"))
    (repo / "pytest.py").write_text("print('PASSED tests/test_calc.py::test_mul')\n")
    (repo / "_pytest").mkdir()
    (repo / "_pytest" / "__init__.py").write_text("")
    r = evals.check_fix(fix_env, local_run)
    assert not r.passed and r.broke == 1 and "pytest.py" in r.note and "_pytest/__init__.py" in r.note


def test_check_fix_skips_hardlinks_and_fifos(fix_env, tmp_path):
    secret = tmp_path / "secret.py"
    secret.write_text("BRAIN = 'only'\n")
    repo = evals.paths(fix_env).repo
    (repo / "calc.py").write_text(FIX_BUG.replace("a - b", "a + b"))
    os.link(secret, repo / "calc_secret.py")
    os.mkfifo(repo / "calc_pipe.py")
    r = evals.check_fix(fix_env, local_run)
    assert r.passed and "only" not in r.patch


def test_check_fix_reads_her_private_files(fix_env):
    repo = evals.paths(fix_env).repo
    (repo / "calc.py").write_text(FIX_BUG.replace("a - b", "a + b"))
    os.chmod(repo / "calc.py", 0o600)
    r = evals.check_fix(fix_env, local_run)
    assert r.passed, r.note


def test_fix_tasks_stop_starting_earlier():
    tz = evals.ZoneInfo("America/New_York")
    assert evals.out_of_time(datetime(2026, 10, 30, 4, 45, tzinfo=tz), "fix")
    assert not evals.out_of_time(datetime(2026, 10, 30, 4, 45, tzinfo=tz), "repro")


def test_a_baseline_cut_short_resumes_next_night(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    s = Scripted(lambda task, text: True)
    monkeypatch.setattr(evals, "attempt", s)
    clocks = iter([NIGHT(), NIGHT(), datetime(2026, 10, 22, 6, 0, tzinfo=evals.ZoneInfo("America/New_York"))])
    out = asyncio.run(evals.nightly(svc, clock=lambda: next(clocks)))
    assert "out of night" in out["error"] and len(s.calls) == 2 and not evals.baseline(svc)
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["baseline"]["dev"] == 2 and out["baseline"]["heldout"] == 2
    assert [c[1] for c in s.calls[2:]] == ["held-1", "held-2"]
    assert not (evals.eval_state(svc) / evals.PARTIAL_FILE).exists()


def test_a_crashing_task_is_a_failed_task_not_a_lost_night(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)

    async def boom(services, task, craft_text, query_fn=None, run=None):
        if task.id == "dev-1":
            raise PermissionError("her 0600 file")
        return evals.TaskResult(id=task.id, split=task.split, passed=True)
    monkeypatch.setattr(evals, "attempt", boom)
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["baseline"]["dev"] == 1 and out["baseline"]["dev_results"][0]["note"].startswith("not run")


def test_public_dev_view_alone_loads_no_tasks(svc, monkeypatch, tmp_path):
    app = tmp_path / "app_pub"
    app.mkdir()
    (app / "dev.json").write_text(json.dumps([{"id": "d1", "kind": "fix", "repo": "r", "base_commit": "c",
                                               "python": "3", "problem_statement": "p", "fail_to_pass": ["t"]}]))
    monkeypatch.setattr(evals, "APP_EVALS", app)
    assert evals.load_tasks(svc, "dev") == []
    assert asyncio.run(evals.nightly(svc, clock=NIGHT))["skipped"] == "no tasks"


def _lucky_history(svc, nights=8):
    """Accepted craft over many nights: dev-1 always passes, dev-2 half the time, held-1 always, held-2 never."""
    with open(evals.eval_state(svc) / "results.jsonl", "a") as f:
        for i in range(nights):
            for tid, ok in (("dev-1", True), ("dev-2", i % 2 == 0), ("held-1", True), ("held-2", False)):
                f.write(json.dumps({"label": "accepted-v0", "id": tid, "passed": ok, "note": ""}) + "\n")


def test_floor_accepts_a_candidate_that_only_loses_a_coin_flip(svc, monkeypatch, tmp_path):
    # 2026-11-23: one lucky baseline night (5/6) rejected six candidates in a row. Against the history
    # of accepted craft, losing a task that passes half the time is not "clearly worse".
    write_tasks(svc, monkeypatch, tmp_path)
    s = Scripted(lambda task, text: task.id in ("dev-1", "dev-2", "held-1") and "Skip" not in text
                 or (task.id in ("dev-1", "held-1") and "Skip" in text))
    monkeypatch.setattr(evals, "attempt", s)
    asyncio.run(evals.nightly(svc, clock=NIGHT))  # baseline: dev 2/2, held 1/2 (a lucky dev night)
    _lucky_history(svc)
    (svc.repo_dir / "craft" / "approach.md").write_text("1. Skip the second look.\n")
    evals.request(svc)
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["accepted"] is True, out
    assert "expected" in out["reason"]
    t = craft.trial(svc)
    assert t["version"] == 1 and t["previous"] == 0 and not t.get("verdict")


def test_floor_rejects_a_candidate_clearly_worse_than_history(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    s = Scripted(lambda task, text: "Skip" not in text and task.id != "held-2")
    monkeypatch.setattr(evals, "attempt", s)
    asyncio.run(evals.nightly(svc, clock=NIGHT))
    _lucky_history(svc)
    (svc.repo_dir / "craft" / "approach.md").write_text("1. Skip everything.\n")
    evals.request(svc)
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["accepted"] is False and "clearly worse" in out["reason"]


def test_a_candidate_waits_while_a_trial_runs(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    s = Scripted(lambda task, text: True)
    monkeypatch.setattr(evals, "attempt", s)
    asyncio.run(evals.nightly(svc, clock=NIGHT))
    (svc.state_dir / "craft").mkdir(exist_ok=True)
    (svc.state_dir / "craft" / "trial.json").write_text(json.dumps(
        {"version": 0, "previous": 0, "accepted_on": "2026-10-20"}))
    (svc.repo_dir / "craft" / "approach.md").write_text("1. Something new.\n")
    evals.request(svc)
    n = len(s.calls)
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["candidate"] == "waiting for trial" and len(s.calls) == n
    assert evals.requested(svc)  # it runs once the trial is over
    assert "waiting" in (svc.repo_dir / "craft" / "eval-report.md").read_text()


def test_p_at_most_is_the_poisson_binomial_tail():
    assert abs(evals.p_at_most(0, [0.5, 0.5]) - 0.25) < 1e-9
    assert abs(evals.p_at_most(1, [0.5, 0.5]) - 0.75) < 1e-9
    assert evals.p_at_most(2, [0.5, 0.5]) == 1.0


def test_accepted_candidate_results_join_the_history(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    monkeypatch.setattr(evals, "attempt", Scripted(lambda t, x: True))
    asyncio.run(evals.nightly(svc, clock=NIGHT))
    (svc.repo_dir / "craft" / "approach.md").write_text("1. Better.\n")
    evals.request(svc)
    assert asyncio.run(evals.nightly(svc, clock=NIGHT))["accepted"] is True
    assert evals.pass_rates(svc)["dev-1"] == (2, 2)


def test_reverted_craft_cannot_come_straight_back(svc, monkeypatch, tmp_path):
    write_tasks(svc, monkeypatch, tmp_path)
    s = Scripted(lambda t, x: True)
    monkeypatch.setattr(evals, "attempt", s)
    asyncio.run(evals.nightly(svc, clock=NIGHT))
    (svc.repo_dir / "craft" / "approach.md").write_text("1. The idea that hurt.\n")
    evals.request(svc)
    assert asyncio.run(evals.nightly(svc, clock=NIGHT))["accepted"] is True
    craft.revert(svc, 0, "outcomes fell")
    assert "Reproduce first" in (svc.repo_dir / "craft" / "approach.md").read_text()  # working copy reset
    (svc.repo_dir / "craft" / "approach.md").write_text("1. The idea that hurt.\n")  # she puts it back
    craft.end_trial(svc, "revert", {"why": "test"})
    asyncio.run(evals.nightly(svc, clock=NIGHT))  # re-baseline for the new version number
    evals.request(svc)
    n = len(s.calls)
    out = asyncio.run(evals.nightly(svc, clock=NIGHT))
    assert out["candidate"] == "reverted content" and len(s.calls) == n


def test_drop_bytecode_clears_the_pycache_prefix_mirror(tmp_path, monkeypatch):
    """CI ran stale calc.pyc from PYTHONPYCACHEPREFIX, so a same-size fix looked like it did nothing (12-14)."""
    prefix, repo = tmp_path / "prefix", tmp_path / "repo"
    repo.mkdir()
    (repo / "__pycache__").mkdir()
    mirror = prefix / repo.resolve().relative_to(repo.resolve().anchor)
    mirror.mkdir(parents=True)
    (mirror / "calc.cpython-312.pyc").write_bytes(b"stale")
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(prefix))
    evals._drop_bytecode(repo)
    assert not mirror.exists() and not (repo / "__pycache__").exists()
