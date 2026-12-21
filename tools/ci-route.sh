#!/usr/bin/env bash
# Checkout must contain the tested tree and origin/main (or the PR base).
set -euo pipefail
export GIT_NO_REPLACE_OBJECTS=1
anchor=${PR_BASE:-}
if [[ $GITHUB_EVENT_NAME == push && $GITHUB_REF == refs/heads/work/* ]]; then
    anchor=$(git rev-parse --verify refs/remotes/origin/main || true)
fi
if [[ ! $anchor =~ ^[0-9a-f]{40}$ ]] ||
   ! git diff --quiet --no-ext-diff "$anchor" HEAD -- .github tools/ci-route.sh tools/ci-change-scope.py; then
    echo 'scope=full'
    echo 'reason=full event or policy changed or unavailable'
    exit 0
fi
# Read the selector from the base. Never import candidate Python modules.
git cat-file blob "$anchor:tools/ci-change-scope.py" | python3 -I - "$anchor"
