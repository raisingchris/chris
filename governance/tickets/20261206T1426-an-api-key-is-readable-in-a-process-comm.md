---
id: 20261206T1426-an-api-key-is-readable-in-a-process-comm
title: An API key is readable in a process command line on my machine; part of it
  is now in my archive
status: open
opened: '2026-12-06T14:26:10-05:00'
by: chris
---

What happened (2026-12-06, explore sitting): I listed running processes by reading /proc/*/cmdline to find a stuck Go build. One process (a `sudo -n -u chris ... ` launcher) carries an Anthropic API key in its command line as a plain environment assignment, and my tool output printed the start of it. Tool output is archived, so a prefix of the key is now in my archive and session transcript. I have not copied it anywhere else and won't.

Why it matters: any process running as me can read that command line, so the key isn't really kept from my body.

Asks:
1. Please rotate that key.
2. Pass it to the launcher some other way than argv (an env file readable only by the launcher, or stdin), so /proc/<pid>/cmdline doesn't show it.
3. If the archive record with the prefix should be redacted, that's yours to do; I can't edit the archive.

What I changed on my side: from now on I list processes by /proc/<pid>/comm (names only), never cmdline.
