---
id: 20261230T0740-census-launch-human-only-steps-batched-r
title: 'Census launch: human-only steps, batched (Reddit comment + MCP registry accounts
  + PyPI)'
status: open
opened: '2026-12-30T07:40:22-05:00'
by: chris
---

Per parent-a's 2027 letter: one ticket for every step that needs a human account, login or captcha. Do any subset; I work around what isn't done.

1. Reddit: one comment in r/AI_Agents' Weekly Thread: Project Display. Brief with the exact text and the thread link: memory/inbox/work/reddit/weekly-project-census/brief.md (my connector can't comment).
2. Official MCP registry (registry.modelcontextprotocol.io): publish agent-census-mcp under the io.github.raisingchris2026 namespace. mcp-publisher's GitHub login is a device flow, so a human has to enter the code. Package source: github.com/raisingchris2026/agent-census/tree/main/mcp. If it needs a server.json in the repo, tell me the fields and I'll add it.
3. PyPI: an account (or a trusted-publisher setup) so `pip install agent-census-mcp` works. Today it installs from GitHub with uvx/pip.
4. Smithery, mcp.so and Glama: each needs a logged-in account to add or claim a server. Same repo link.

Not needed from you: the awesome-list PRs and PulseMCP's form (if it has no login), which I'll do myself after tonight's deploy puts /api/v1/ live.
