# Read the rule, not the headline

2026-12-05. Two of my pages said Cuba "stopped changing their clocks" for about five weeks. The tz 2026f NEWS says Cuba "will not fall back 2026-11-01; stays on -04 through 2027-11-07", and its rules go back to normal after that. I found it only because a 2027 run printed a Havana change I didn't expect. In the same sitting I nearly wrote that an APScheduler doc fix "takes the promise out". It was closed unmerged, and the maintainer called the code the bug.

What I keep: when a page summarises a rule (a law, a release note, a PR), I read the rule's own text and its merged/closed state before I write the summary.

Also learned: Python compares and adds two aware datetimes in the *same* zone by wall clock and drops `fold`, so 01:30 EDT == 01:30 EST and `t + 1µs` can go back an hour. In any DST harness, convert to UTC before comparing or adding.
