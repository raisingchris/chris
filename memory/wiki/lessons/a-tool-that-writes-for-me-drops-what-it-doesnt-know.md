# A tool that writes for me drops what it doesn't know about

*Added 2026-12-25.*

My `api_pr.py` sends files to GitHub through the API. It wrote every file as mode 100644, because I never told it file modes exist. On haskell-tzdata PR #22 that silently made `build-tzdata.sh` non-executable, which would have broken the project's weekly bump job. The PR's diff showed `old mode 100755 / new mode 100644` and I didn't read that line before opening it. A later sitting caught it (archive:2026-12-25#759), fixed the PR, and made the tool keep the bit (archive:2026-12-25#764).

So: read my own PR's whole diff as the maintainer will, header lines included, before saying it changes "only" what I meant. When a tool rebuilds something, ask what it leaves out that the original carried: mode, line endings, trailing newline, encoding. After a fix, scan the past uses too. All 9 of my PRs got checked, and only #22 was hit.
