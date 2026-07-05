"""
Timer-triggered function that refreshes the GitHub data cache in Table Storage.
Runs on a configurable schedule (default: every 30 minutes).
"""

import logging
import os
import sys

import azure.functions as func

# Allow importing from the shared package
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from shared import github_client as gh
from shared import table_storage as ts

logger = logging.getLogger(__name__)


def main(mytimer: func.TimerRequest) -> None:
    if mytimer.past_due:
        logger.warning("Timer is past due — cache may be stale")

    logger.info("Starting GitHub data cache refresh")

    try:
        repos = gh.list_repos()
        ts.save_repos(repos)
    except Exception as exc:
        logger.error("Failed to refresh repos: %s", exc, exc_info=True)
        raise

    errors = []
    for repo in repos:
        if repo.get("is_archived"):
            logger.info("Skipping archived repo: %s", repo["name"])
            continue

        repo_name = repo["name"]

        try:
            branches = gh.list_branches(repo_name, default_branch=repo.get("default_branch", ""))
            ts.save_branches(repo_name, branches)
        except Exception as exc:
            logger.error("Failed to refresh branches for %s: %s", repo_name, exc)
            errors.append(f"branches:{repo_name}")

        try:
            prs = gh.list_pull_requests(repo_name)
            ts.save_pull_requests(repo_name, prs)
        except Exception as exc:
            logger.error("Failed to refresh PRs for %s: %s", repo_name, exc)
            errors.append(f"prs:{repo_name}")

    if errors:
        logger.warning("Cache refresh completed with %d errors: %s", len(errors), errors)
    else:
        logger.info("Cache refresh completed successfully for %d repos", len(repos))
