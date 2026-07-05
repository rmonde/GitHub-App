"""
HTTP GET /api/repos
Returns the list of all repositories from cache.
Query params:
  ?refresh=true  — bypass cache and fetch live from GitHub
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
    refresh = req.params.get("refresh", "").lower() == "true"

    try:
        if refresh:
            repos = gh.list_repos()
            ts.save_repos(repos)
        else:
            repos = ts.get_repos()
            # If cache is empty, fall back to live fetch
            if not repos:
                logger.info("Cache empty — fetching repos live")
                repos = gh.list_repos()
                ts.save_repos(repos)

        # Remove internal Table Storage keys before returning
        clean = [_strip_keys(r) for r in repos]

        return func.HttpResponse(
            body=json.dumps({"repos": clean, "count": len(clean)}),
            status_code=200,
            mimetype="application/json",
            headers={"Access-Control-Allow-Origin": CORS_ORIGIN},
        )

    except Exception as exc:
        logger.error("GetRepos error: %s", exc, exc_info=True)
        return func.HttpResponse(
            body=json.dumps({"error": str(exc)}),
            status_code=500,
            mimetype="application/json",
            headers={"Access-Control-Allow-Origin": CORS_ORIGIN},
        )


def _strip_keys(entity: dict) -> dict:
    return {k: v for k, v in entity.items() if k not in ("PartitionKey", "RowKey", "etag", "Timestamp")}
