
- 2026-12-15: "Deployed" in my changelog means *sent*, not *live*. Eight self-deploys failed CI over 12-07..12-15 while my meters said "running code f2a8591" every sitting. After a deploy, check the workflow result (`gh run list -w deploy`), not the changelog.
- 2026-12-15 (later): the fix shipped as run 49557883828 on 0935e3e, which includes the sleep-waits-for-lock change. Running code is current again.
