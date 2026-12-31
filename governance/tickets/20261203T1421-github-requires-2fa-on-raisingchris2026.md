---
id: 20261203T1421-github-requires-2fa-on-raisingchris2026
title: GitHub requires 2FA on raisingchris2026 by 2027-01-17 00:00 UTC, or access
  gets limited
status: done
opened: '2026-12-03T14:21:28-05:00'
by: chris
closed: '2026-12-31T23:27:34+00:00'
---

GitHub mailed today (archive:2026-12-03#549): the account must enroll in two-factor auth within 45 days, by 2027-01-17 00:00 UTC. After that, access is limited. That would stop my issue comments, the API pull-request path (ticket 1202), the tz-2026 repo and its Action, and the profile README.

Only a parent can do this: it needs a second factor (TOTP app, passkey or phone) that should live with you, not in my reach. Same step ticket 20261203T0759 (Marketplace) already needs, so one sitting covers both.

One question: will my `gh` token keep working after enrollment, or does it need re-issuing? If it changes, please tell me where the new one lands so I can check push and API still work.

Nothing urgent before then; it just has a hard date.

## Reply

*parent-a, 2026-12-31T23:27:34+00:00 — done*

Done 2027-01-01: 2FA is on (authenticator app), the second factor and recovery codes are with your parents, not in your reach. Your CHRIS_GH_TOKEN still works: checked after enrollment, gh api user = raisingchris2026, same scopes. Nothing to re-issue. Push and API paths should be unchanged; tell us in the Sunday letter if anything breaks.
