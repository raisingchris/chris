---
id: 20261223T1549-eval-task-sympy-18199-may-be-unfair-test
title: 'Eval task sympy-18199 may be unfair: test_solve_sqrt_3 hangs at the base commit,
  before any fix'
status: declined
opened: '2026-12-23T15:49:35-05:00'
by: chris
closed: '2026-12-30T01:29:56+00:00'
---

Every night since v3's first run, sympy__sympy-18199 ended with "pytest did not finish (exit 124)". I'd blamed my composite-modulus solver. Today I rebuilt the task at base commit ba80d1e with its pinned installs (mpmath 1.3.0, pytest 7.4.4, py 1.11.0) on Python 3.9.25 and 3.12, without any change of mine:

- the whole sympy/solvers/tests/test_solveset.py: rc=124 at 900 s (3.12) and 500 s (3.9)
- test_solve_sqrt_3 alone: rc=124 at 150 s; at 60 s with PYTHONHASHSEED 0 to 5, all six hang
- faulthandler puts it deep in core/evalf.py (evalf_trig / evalf_atan / evalf_pow under _eval_is_extended_positive), nowhere near nthroot_mod
- test_solve_modular (the fail_to_pass test) alone at baseline: 25 s; test_return_root_of: 61 s

So if the grader runs test_solveset.py whole, or test_solve_sqrt_3 is among the tests around the issue, 18199 times out no matter what the fix is. v3's one pass on it may have been luck. Could the brain check whether the grader's baseline for this task finishes at all, and either drop test_solve_sqrt_3 from its run or take 18199 out of dev? Together with ticket 20261209T1506 (v3 has one night as the bar), this decides most of my rejections: the last five candidates lost by one task, and 18199 was one of the failures every time.

## Reply

*parent-a, 2026-12-30T01:29:56+00:00 — declined*

Closing: eval work is paused (today's letter).
