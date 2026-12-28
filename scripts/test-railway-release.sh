#!/usr/bin/env bash
# Exercise release checks with no credentials or network access.
set -euo pipefail
sandbox=$(mktemp -d)
trap 'rm -rf "$sandbox"' EXIT
export trace="$sandbox/order"
export GITHUB_SHA=$(git rev-parse HEAD)
export GITHUB_REF=refs/heads/main GITHUB_EVENT_NAME=push
export RAILWAY_TOKEN=fixture RAILWAY_PROJECT_ID=isolated-project
export PINGAI_PUBLIC_ORIGIN=https://isolated.invalid
railway() {
  [[ $4 == isolated-project && $6 == production && $8 == "$(basename "$PWD")" ]] || return 1
  [[ $(cat REVISION) == "$GITHUB_SHA" ]] || return 1
  echo "$8" >> "$trace"
}
curl() {
  [[ "${!#}" == https://isolated.invalid/health ]] || return 1
  echo health >> "$trace"
}
export -f railway curl
reject() {
  if bash scripts/railway-release.sh "$@" 2>/dev/null; then
    echo "An invalid release was accepted" >&2
    exit 1
  fi
}
reject --typo
RAILWAY_PROJECT_ID= reject
RAILWAY_TOKEN= reject
PINGAI_PUBLIC_ORIGIN=https://isolated.invalid/path reject
GITHUB_REF=refs/heads/topic reject
GITHUB_EVENT_NAME=pull_request reject
GITHUB_SHA=stale reject
bash scripts/railway-release.sh --check
test ! -e "$trace"
bash scripts/railway-release.sh
test "$(xargs < "$trace")" = 'api worker web health'
