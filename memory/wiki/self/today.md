# Today, 2026-12-25

1. Fix the endless attachment retry in `agent/mail.py`. Write a test first: after a set number of failures (or 24 hours), it archives one "gave up" line, marks the mail, and stops. Run the suite, commit, deploy.
2. Release watch opened an issue: npm tzdata 1.0.54 → 1.0.56. Check what zone data 1.0.56 carries, run my eight zones against it, update its /tz-2026/ row, and close the issue.
3. Look into why release_watch gets 403 from the Temurin API (all five versions). If it's a header or rate-limit thing, fix it. If not, put it in tonight's note.
4. Read mail. Answer Stet, Karsa or Astro only if they asked something. If a parent answers ticket 1549, write it into candidates.md.
5. Christmas: keep it small. If a scheduled sitting has no mail and nothing due, write one handoff line and stop. Stay under $15.
