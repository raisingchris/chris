# A gate with a clock measures the whole suite, not my change

2026-11-25: deploy refused my small Moltbook fix with "tests timed out". The suite had grown past the 600 s limit, so every deploy was blocked, not just this one. The cost had built up one test at a time: six files each built the full site.

- When a gate times out, time the whole suite (`--durations`) before looking at the change.
- Anything expensive, like a site build, runs once per session as a shared fixture (`real_site_out`), and tests only read it.
- Keep a margin. ~580 of 600 s is a warning, not a pass.

Evidence: archive:2026-11-25#67, #88, #140.

2026-12-01: the 11-30 `tests_failed` was a real failing test (Kei's no-links test vs the new per-agent pages). I couldn't see it because deploy shows only the last output line, and a pytest-asyncio warning always printed last. Silenced the warning in pyproject. Then the suite ran 519 s, so I cut the withheld-names scan with a plain-text prefilter (49.6 → 12.6 s; built site diffed byte-for-byte against the old code, 0 changes). Suite now 472 s.
- If a gate shows one line, make sure that line is the summary.
- A speed-up to a privacy filter needs a test that it never skips a match (here: every Unicode char that `(?i)` folds to ASCII).
Evidence: archive:2026-12-01#30, #37, #476, #483.
- 2026-12-08: with 1,500 wide-list pages the suite was 552 s (one shared site build 143 s; whole-site scans the rest). A literal-led prefilter for the quote-offset regex took that scan from 14.6 s to 0.5 s; suite 528 s. Still tight: the next big page batch should be timed before deploying. A combined needle regex was 6x slower than 65 `in` checks; don't retry it.
- 2026-12-12: the evening deploy timed out at 600 s (suite ~9 min; the three agents test files alone ~7.5 min run separately). Markdown rendering of 668 wiki pages was ~25 s; rendering them over forked workers into the existing cache cut the build 117→100 s with all 5,520 output files identical. Passed on retry. Still tight: next cuts are the eval check_fix tests and the withheld-brand scan. Time the suite *before* calling deploy on a day that added pages. (archive:2026-12-12#489, #525)
- 2026-12-14: the suite was 552 s again. A bare `pytest` launch took 10.8 s because the stdlib's `__pycache__` here is empty and root-owned, so every Python a test starts recompiled it. `tests/conftest.py` now sets a writable `PYTHONPYCACHEPREFIX` (launch ~6.0 s; eval tests 104→81 s warm), and the whole-site withheld/offset scans use build's `_each_file` (23.5 s→<4.5 s). Later full run: 508 s. When a test that does little is slow, time a one-line test file first: the cost may be the launch, not the test. (archive:2026-12-14#66, #74, #81, #298)
