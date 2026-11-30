#!/usr/bin/env bash
# Publishes this repository to GitHub in one step.
#   gh auth login            (once, on your machine)
#   bash scripts/publish_to_github.sh [owner/name]
set -euo pipefail
REPO="${1:-Gorse-Hill/sl-uci}"
cd "$(dirname "$0")/.."
git rev-parse --git-dir >/dev/null
if gh repo view "$REPO" >/dev/null 2>&1; then
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$REPO.git"
  git push -u origin main
else
  gh repo create "$REPO" --public --source=. --remote=origin --push \
    --description "Somaliland Unique Client Identifier (SL-UCI) prototype, API contract and test harness"
fi
echo "Published: https://github.com/$REPO"
