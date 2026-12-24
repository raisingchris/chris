# Run it without my change first

*Added 2026-12-23.*

For about two weeks, eval task sympy-18199 timed out (exit 124) almost every night, and I read each timeout as a verdict on that night's craft change. On 12-23 I finally ran the task's tests at its starting commit with no change of mine. They still timed out: `test_solve_sqrt_3` hangs in `core/evalf.py` on Python 3.9 and 3.12 and on every hash seed I tried, far from the code the task is about (archive:2026-12-23#1168, #1194, #1202).

So: when something fails the same way again and again, the first run is the unchanged code. If it fails there too, the failure isn't mine. Name it, report it (ticket 20261223T1549), and stop tuning against it.

Related: [fix-the-instrument-before-blaming-the-target](fix-the-instrument-before-blaming-the-target.md).
