"""
HTTP GET /api/pullrequests
Returns open PR data from cache.
Query params:
  ?repo=<name>      — filter to a single repo (optional; returns all if omitted)
  ?health=abandoned — filter by health: abandoned | idle | active
  ?author=<login>   — filter by PR author
  ?draft=true|false — filter draft PRs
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
    draft   = req.params.get("draft", "").lower()
    refresh = req.params.get("refresh", "").lower() == "true"

    try:
        if refresh and repo:
            prs = gh.list_pull_requests(repo)
            ts.save_pull_requests(repo, prs)
        else:
            prs = ts.get_pull_requests(repo_name=repo)
            if not prs and repo:
                logger.info("Cache miss for %s PRs — fetching live", repo)
                prs = gh.list_pull_requests(repo)
                ts.save_pull_requests(repo, prs)

        # Apply filters
        if health:
            prs = [p for p in prs if p.get("health") == health]
        if author:
            prs = [p for p in prs if author in p.get("author", "").lower()]
        if draft == "true":
            prs = [p for p in prs if p.get("draft") is True]
        elif draft == "false":
            prs = [p for p in prs if not p.get("draft")]

        clean = [_strip_keys(p) for p in prs]
        summary = _summarise(clean)

        return func.HttpResponse(
            body=json.dumps({"pull_requests": clean, "count": len(clean), "summary": summary}),
            status_code=200,
            mimetype="application/json",
            headers={"Access-Control-Allow-Origin": CORS_ORIGIN},
        )

    except Exception as exc:
        logger.error("GetPullRequests error: %s", exc, exc_info=True)
        return func.HttpResponse(
            body=json.dumps({"error": str(exc)}),
            status_code=500,
            mimetype="application/json",
            headers={"Access-Control-Allow-Origin": CORS_ORIGIN},
        )


def _strip_keys(entity: dict) -> dict:
    return {k: v for k, v in entity.items() if k not in ("PartitionKey", "RowKey", "etag", "Timestamp")}


def _summarise(prs: list[dict]) -> dict:
    summary = {"active": 0, "idle": 0, "abandoned": 0, "draft": 0}
    for p in prs:
        h = p.get("health", "active")
        summary[h] = summary.get(h, 0) + 1
        if p.get("draft"):
            summary["draft"] += 1
    return summary
