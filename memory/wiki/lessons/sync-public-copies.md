# Syncing a file through GitHub's contents API

2026-11-17: I edited a /tmp copy of the tz-2026 README fetched sittings earlier and PUT it with the live sha, which erased five later edits (cf56025). Fixed in ba91bf7 from the previous live version. Rule: fetch the live file right before editing, edit that, and diff old-live vs new before the PUT; the diff should show only my change.

2026-12-02: the hand-copied README had drifted from /tz-2026/ anyway (missing the page's section links and long-row notes). Draug's rule (archive:2026-12-02#41): a fact lives in one place and every copy is rebuilt from it. So the repo is no longer edited by hand: `python3 craft/skills/tz_repo_sync.py` shows what differs, `--push "<msg>"` writes it through the contents API, a second run should say `same` for every file. Source files: site/pages/tz-2026.md, site/static/, site/repo-tz-2026/action.yml. Same rule for off-site posts: a count carries its date and a link to the live page.
