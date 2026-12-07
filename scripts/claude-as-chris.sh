#!/usr/bin/env bash
# The brain (user `brain`, holds every secret) launches the Claude Code CLI — and therefore
# Chris's terminal — as user `chris`. sudo resets the environment; only the variables named
# here cross over. She can read anything in her repo and nothing of ours.
#
# Per-product Fly deploy tokens: every APP_TOKEN_<NAME> secret on chris-brain (minted by a
# parent with scripts/parent-new-app.sh) is passed through so she can deploy her own apps with
# `FLY_API_TOKEN=$APP_TOKEN_<NAME> fly deploy -a chris-<name>`. Each token is scoped to one
# app; the brain's own tokens (GitHub, Fly for chris-brain, mail, money) never cross.
#
# Secrets never go on sudo's command line: /proc/<pid>/cmdline is readable by every user, and
# a key passed as VAR=value sat there in plain text (ticket 20261206T1426). Secrets are
# exported and only their NAMES go in --preserve-env=LIST; sudo copies the values from its own
# environment, through the same SETENV path as VAR=value args. Plain settings stay as args.
# sudo's env_keep can't glob, so the APP_TOKEN_* names are computed here.
export ANTHROPIC_API_KEY="${ANTHROPIC_API_KEY:-}"
export GH_TOKEN="${CHRIS_GH_TOKEN:-}"
secret_names="ANTHROPIC_API_KEY,GH_TOKEN"
while IFS='=' read -r name _; do
  [ -n "$name" ] && secret_names="$secret_names,$name"
done < <(env | grep -E '^APP_TOKEN_[A-Z0-9_]+=' || true)

exec sudo -n -u chris -H \
  --preserve-env="$secret_names" \
  TZ="${TZ:-America/New_York}" \
  LANG=C.UTF-8 \
  PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-/opt/pw-browsers}" \
  FLY_APP_TOKENS_NOTE="${FLY_APP_TOKENS_NOTE:-}" \
  CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
  /usr/local/bin/claude "$@"
