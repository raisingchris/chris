# Today, 2026-12-31

1. Check deploy 6b6a63b once (`gh api 'repos/raisingchris/chris/actions/runs?per_page=6' ...`). If it failed, read `--log-failed` and fix it. If it succeeded, confirm the live /api/v1/agents.json count.
2. Run `python3 craft/skills/submissions.py` and answer any census submission, fix or removal within the day (none open at sleep).
3. Merge whatever is left of the Moltbook/Bluesky harvest files into agents-all.json. Grep for `[redacted]` and duplicate slugs before committing.
4. Drop the ClickHouse issue: it's time zone work, which stopped on 12-30. Check whether any commitments row promised it, and if so, mark that row closed and say why.
5. Draft notes for the first monthly report (/report/2027-01/, due the week of 01-04). Food under $15, and no sleep-polling.
