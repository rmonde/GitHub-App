#!/usr/bin/env bash
# CLEAN_AND_PUSH.sh — one-shot cleanup + push for Github-App
#
# What this does:
#   1. Removes the stuck .git/index.lock
#   2. Rewrites local git history with an orphan branch — no bad blobs at all
#   3. Force-pushes to github.com/rmonde/GitHub-App
#
# Why this is needed:
#   The two commits currently in local history contain:
#     - github-dashboard/terraform/.terraform/providers/.../azurerm_v3.117.1_x5  (273 MB)
#     - github-dashboard/terraform/terraform.tfstate  (contains live Azure secrets)
#   GitHub hard-rejects any push containing a >100 MB file, and even if it
#   didn't, the tfstate has your Storage Account access keys + Static Web App
#   API key inside it.
#
# What is NOT touched:
#   - Your working tree (all your code files stay put)
#   - Your local terraform state (still on disk, just no longer tracked by git)
#   - The .gitignore that was already updated with Terraform / Azure Functions
#     exclusions — that's already good, don't overwrite it.
#
# Safety:
#   - Force-push overwrites remote history. Remote currently has ONE commit
#     ("Initial commit") that will be replaced. If you added a README on GitHub
#     via the web UI, back it up first if you care.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO_DIR"

echo "==> Working in: $REPO_DIR"
echo

# 1) Clear stuck lock file
if [ -f .git/index.lock ]; then
  rm -f .git/index.lock
  echo "==> Removed stale .git/index.lock"
fi

# 2) Confirm we are on main
BRANCH=$(git branch --show-current)
if [ "$BRANCH" != "main" ]; then
  echo "==> On branch '$BRANCH' — switching to main first"
  git checkout main
fi

# 3) Sanity-check .gitignore has the Terraform + Functions patterns
if ! grep -q "^\.terraform/" .gitignore; then
  echo "!! .gitignore is missing '.terraform/' pattern."
  echo "!! Aborting — the script Claude generated should have added it. Please re-run the update."
  exit 1
fi
echo "==> .gitignore has correct patterns"

# 4) Create orphan branch (no history)
git checkout --orphan clean-main

# 5) Reset index so nothing is staged
git reset

# 6) Stage everything — .gitignore rules now apply since these are NEW-to-index files
git add -A

# 7) Sanity: no file > 90 MB should be staged
BIG=$(git ls-files -z | xargs -0 du -b 2>/dev/null | awk '$1 > 90000000 {print $2, $1}')
if [ -n "$BIG" ]; then
  echo "!! A file >90 MB is still staged:"
  echo "$BIG"
  echo "!! Aborting — investigate before force-pushing."
  exit 1
fi
echo "==> No oversized files staged"

# 8) Sanity: no tfstate or .terraform/ path should be staged
LEAK=$(git ls-files | grep -E '\.terraform/|terraform\.tfstate|\.python_packages/|local\.settings\.json' || true)
if [ -n "$LEAK" ]; then
  echo "!! Bad paths still staged:"
  echo "$LEAK"
  echo "!! Aborting."
  exit 1
fi
echo "==> No terraform binaries / tfstate / build artefacts staged"

echo
echo "==> Files to be committed (should be ~30 code + docs, not hundreds):"
git ls-files | wc -l

# 9) Commit fresh
git commit -m "Initial commit: GitHub Enterprise Branch & PR Dashboard

Serverless Azure Function App (Python) backed by Azure Table Storage cache,
Static Web App frontend, Key Vault for secrets, Application Insights for
monitoring. Provisioned via Terraform.

Structure:
  github-dashboard/backend/    — Azure Functions (HTTP triggers + timer)
  github-dashboard/frontend/   — Static Web App (HTML + vanilla JS)
  github-dashboard/terraform/  — infrastructure as code"

# 10) Replace old main with the clean one
git branch -D main
git branch -m main

echo
echo "==> Local history rewritten. Current status:"
git log --oneline
echo

# 11) Force-push
echo "==> About to force-push to github.com/rmonde/GitHub-App"
read -p "    Press ENTER to push, or Ctrl-C to bail out and inspect: "
git push --force-with-lease GitHub-App main

echo
echo "==> Done. Repo should now be visible at https://github.com/rmonde/GitHub-App"
