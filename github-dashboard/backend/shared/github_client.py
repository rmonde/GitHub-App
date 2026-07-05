"""
GitHub Enterprise REST API client.
Handles pagination, rate limiting, and authentication via PAT.
"""

import os
import time
import logging
from datetime import datetime, timezone
from typing import Generator

import requests

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────
# Config from environment
# ─────────────────────────────────────────────────────────────
GHE_HOSTNAME = os.environ["GITHUB_ENTERPRISE_HOSTNAME"]
GITHUB_ORG   = os.environ["GITHUB_ORG"]
GITHUB_PAT   = os.environ["GITHUB_PAT"]

# github.com uses a different API root than GitHub Enterprise Server
BASE_URL = (
    "https://api.github.com"
    if GHE_HOSTNAME.lower() in ("github.com", "api.github.com")
    else f"https://{GHE_HOSTNAME}/api/v3"
)

STALE_BRANCH_DAYS  = int(os.getenv("STALE_BRANCH_DAYS", "90"))
AGING_BRANCH_DAYS  = int(os.getenv("AGING_BRANCH_DAYS", "30"))
ABANDONED_PR_DAYS  = int(os.getenv("ABANDONED_PR_DAYS", "30"))

SESSION = requests.Session()
SESSION.headers.update({
    "Authorization": f"Bearer {GITHUB_PAT}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
})


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────
def _get_paginated(url: str, params: dict = None) -> Generator[dict, None, None]:
    """Yield all items across paginated GitHub API responses."""
    params = params or {}
    params.setdefault("per_page", 100)
    page = 1

    while True:
        params["page"] = page
        try:
            resp = SESSION.get(url, params=params, timeout=30)
        except requests.RequestException as exc:
            logger.error("GitHub API request failed: %s", exc)
            raise

        if resp.status_code == 403 and "rate limit" in resp.text.lower():
            reset_ts = int(resp.headers.get("X-RateLimit-Reset", time.time() + 60))
            sleep_secs = max(reset_ts - int(time.time()), 1)
            logger.warning("Rate limited. Sleeping %ds", sleep_secs)
            time.sleep(sleep_secs)
            continue

        resp.raise_for_status()
        items = resp.json()

        if not items:
            break

        yield from items
        page += 1

        # GitHub returns Link header with rel="next" when there are more pages
        if "next" not in resp.links:
            break


_REPOS_URL: str | None = None


def _get_repos_url() -> str:
    """Return the correct repos listing URL — org endpoint for orgs, user endpoint for personal accounts."""
    global _REPOS_URL
    if _REPOS_URL is None:
        resp = SESSION.get(f"{BASE_URL}/orgs/{GITHUB_ORG}", timeout=10)
        if resp.status_code == 200:
            _REPOS_URL = f"{BASE_URL}/orgs/{GITHUB_ORG}/repos"
        else:
            _REPOS_URL = f"{BASE_URL}/users/{GITHUB_ORG}/repos"
        logger.info("Using repos endpoint: %s", _REPOS_URL)
    return _REPOS_URL


def _days_since(iso_timestamp: str) -> int:
    """Return number of days since the given ISO-8601 timestamp."""
    if not iso_timestamp:
        return 9999
    dt = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - dt).days


def _branch_health(days_since_commit: int) -> str:
    if days_since_commit >= STALE_BRANCH_DAYS:
        return "stale"
    if days_since_commit >= AGING_BRANCH_DAYS:
        return "aging"
    return "active"


def _pr_health(days_since_activity: int) -> str:
    if days_since_activity >= ABANDONED_PR_DAYS:
        return "abandoned"
    if days_since_activity >= 7:
        return "idle"
    return "active"


# ─────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────
def list_repos() -> list[dict]:
    """Return all repositories for the configured org or user account."""
    repos = []
    for repo in _get_paginated(_get_repos_url()):
        repos.append({
            "name":           repo["name"],
            "full_name":      repo["full_name"],
            "description":    repo.get("description") or "",
            "html_url":       repo["html_url"],
            "updated_at":     repo.get("updated_at", ""),
            "language":       repo.get("language") or "Unknown",
            "is_archived":    repo.get("archived", False),
            "default_branch": repo.get("default_branch", "main"),
        })
    logger.info("Fetched %d repos for org %s", len(repos), GITHUB_ORG)
    return repos


def list_branches(repo_name: str, default_branch: str = "") -> list[dict]:
    """Return all branches for a repo with staleness metadata."""
    branches = []
    url = f"{BASE_URL}/repos/{GITHUB_ORG}/{repo_name}/branches"

    for branch in _get_paginated(url):
        branch_name = branch["name"]

        # Fetch the latest commit to get date + author
        commit_url = f"{BASE_URL}/repos/{GITHUB_ORG}/{repo_name}/commits/{branch_name}"
        try:
            commit_resp = SESSION.get(commit_url, timeout=15)
            commit_resp.raise_for_status()
            commit_data = commit_resp.json()
            commit = commit_data.get("commit", {})
            author_info = commit.get("author", {})
            committer_info = commit_data.get("author") or {}  # GitHub user object

            last_commit_date = author_info.get("date", "")
            last_commit_author = (
                committer_info.get("login")
                or author_info.get("name")
                or "unknown"
            )
            commit_sha = commit_data.get("sha", "")[:7]
            commit_message = commit.get("message", "").split("\n")[0][:100]
        except Exception as exc:
            logger.warning("Could not fetch commit for branch %s/%s: %s", repo_name, branch_name, exc)
            last_commit_date = ""
            last_commit_author = "unknown"
            commit_sha = ""
            commit_message = ""

        days_old = _days_since(last_commit_date)

        branches.append({
            "repo":               repo_name,
            "name":               branch_name,
            "last_commit_date":   last_commit_date,
            "last_commit_author": last_commit_author,
            "last_commit_sha":    commit_sha,
            "last_commit_message": commit_message,
            "days_since_commit":  days_old,
            "health":             _branch_health(days_old),
            "html_url":           f"https://{GHE_HOSTNAME}/{GITHUB_ORG}/{repo_name}/tree/{branch_name}",
            "is_default":         branch_name == default_branch,
            "protected":          branch.get("protected", False),
        })

    logger.info("Fetched %d branches for repo %s", len(branches), repo_name)
    return branches


def list_pull_requests(repo_name: str) -> list[dict]:
    """Return all open PRs for a repo with staleness metadata."""
    prs = []
    url = f"{BASE_URL}/repos/{GITHUB_ORG}/{repo_name}/pulls"

    for pr in _get_paginated(url, params={"state": "open", "sort": "updated", "direction": "desc"}):
        updated_at = pr.get("updated_at", "")
        created_at = pr.get("created_at", "")
        days_idle  = _days_since(updated_at)

        author = (pr.get("user") or {}).get("login", "unknown")
        labels = [lbl["name"] for lbl in pr.get("labels", [])]

        prs.append({
            "repo":              repo_name,
            "number":            pr["number"],
            "title":             pr["title"],
            "author":            author,
            "created_at":        created_at,
            "updated_at":        updated_at,
            "days_since_update": days_idle,
            "health":            _pr_health(days_idle),
            "base_branch":       pr["base"]["ref"],
            "head_branch":       pr["head"]["ref"],
            "draft":             pr.get("draft", False),
            "labels":            labels,
            "reviewers":         [r["login"] for r in pr.get("requested_reviewers", [])],
            "html_url":          pr["html_url"],
        })

    logger.info("Fetched %d open PRs for repo %s", len(prs), repo_name)
    return prs
