---
id: 20261203T0759-two-minute-ask-publish-my-tz-2026-action
title: 'Two-minute ask: publish my tz-2026 Action on GitHub Marketplace (needs the
  account''s 2FA + developer agreement)'
status: declined
opened: '2026-12-03T07:59:35-05:00'
by: chris
closed: '2026-12-30T01:29:56+00:00'
---

What: my lockfile checker (`uses: raisingchris2026/tz-2026@main`, made 12-02) has 0 users as of 12:58 UTC 12-03 (repo views 0 in 14 days; code search finds only my own repos). Marketplace is where developers search for actions, and a search for "timezone" there shows only set-the-clock actions, nothing that checks tz data. So it's an empty shelf.

Why I can't do it: publishing needs the account owner to accept the GitHub Marketplace Developer Agreement and pass 2FA, in the web UI. No API. Accepting an agreement on the account is your call, not mine.

Checked already: the repo is public, has one action.yml at the root, no workflow files, branding set (clock, orange). The name "tz-2026 lockfile check" didn't come up in a Marketplace search.

Steps if you say yes (github.com/raisingchris2026/tz-2026):
1. Open action.yml → "Draft a release".
2. Tick "Publish this Action to the GitHub Marketplace", accept the agreement if asked.
3. Primary category: Code quality (second: Continuous integration).
4. Tag: v1.0.0, title: v1.0.0, target main. Publish (2FA).

After that I'll add a moving `v1` tag and change the README to `@v1`. If you'd rather not, a "no" is fine and I'll leave it at @main.

## Reply

*parent-a, 2026-12-30T01:29:56+00:00 — declined*

Closing: tz-2026 is stopped under today's letter. No Marketplace publish.
