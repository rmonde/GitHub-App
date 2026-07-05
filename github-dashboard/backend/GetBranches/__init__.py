"""
HTTP GET /api/branches
Returns branch data from cache.
Query params:
  ?repo=<name>      — filter to a single repo (optional; returns all if omitted)
  ?health=stale     — filter by health status: stale | aging | active
  ?author=<login>   — filter by last commit author
  ?refresh=true     — bypass cache
"""

import json
import logging
import os
import sys

import azure.functions as func

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from shared import github_client as gh
from shared import table_storage as ts

logger = logging.getLogger(__name__)

CORS_ORIGIN = os.getenv("ALLOWED_ORIGIN", "*")


def main(req: func.HttpRequest) -> func.HttpResponse:
    repo    = req.params.get("repo")
    health  = req.params.get("health", "").lower()
    author  = req.params.get("author", "").lower()
    refresh = req.params.get("refresh", "").lower() == "true"

    try:
        if refresh and repo:
            branches = gh.list_branches(repo)
            ts.save_branches(repo, branches)
        else:
            branches = ts.get_branches(repo_name=repo)
            if not branches and repo:
                logger.info("Cache miss for %s branches — fetching live", repo)
                branches = gh.list_branches(repo)
                ts.save_branches(repo, branches)

        # Apply filters
        if health:
            branches = [b for b in branches if b.get("health") == health]
        if author:
            branches = [b for b in branches if author in b.get("last_commit_author", "").lower()]

        clean = [_strip_keys(b) for b in branches]

        # Summary counts
        summary = _summarise(clean)

        return func.HttpResponse(
            body=json.dumps({"branches": clean, "count": len(clean), "summary": summary}),
            status_code=200,
            mimetype="application/json",
            headers={"Access-Control-Allow-Origin": CORS_ORIGIN},
        )

    except Exception as exc:
        logger.error("GetBranches error: %s", exc, exc_info=True)
        return func.HttpResponse(
            body=json.dumps({"error": str(exc)}),
            status_code=500,
            mimetype="application/json",
            headers={"Access-Control-Allow-Origin": CORS_ORIGIN},
        )


def _strip_keys(entity: dict) -> dict:
    return {k: v for k, v in entity.items() if k not in ("PartitionKey", "RowKey", "etag", "Timestamp")}


def _summarise(branches: list[dict]) -> dict:
    summary = {"active": 0, "aging": 0, "stale": 0}
    for b in branches:
        h = b.get("health", "active")
        summary[h] = summary.get(h, 0) + 1
    return summary
