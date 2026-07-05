"""
Azure Table Storage helpers for reading and writing cached GitHub data.
"""

import os
import json
import logging
from typing import Any

from azure.data.tables import TableServiceClient, UpdateMode
from azure.core.exceptions import ResourceNotFoundError

logger = logging.getLogger(__name__)

CONN_STR = os.environ["STORAGE_ACCOUNT_CONNECTION_STRING"]

_client: TableServiceClient | None = None


def _get_client() -> TableServiceClient:
    global _client
    if _client is None:
        _client = TableServiceClient.from_connection_string(CONN_STR)
    return _client


# ─────────────────────────────────────────────────────────────
# Generic helpers
# ─────────────────────────────────────────────────────────────
def upsert_entities(table_name: str, entities: list[dict]) -> None:
    """Upsert a batch of entities into the given table."""
    table = _get_client().get_table_client(table_name)
    for entity in entities:
        # Azure Table Storage values must be primitives; serialise lists/dicts
        flat = {}
        for k, v in entity.items():
            if isinstance(v, (list, dict)):
                flat[k] = json.dumps(v)
            elif isinstance(v, bool):
                flat[k] = v
            else:
                flat[k] = str(v) if v is not None else ""
        table.upsert_entity(flat, mode=UpdateMode.REPLACE)


def query_entities(table_name: str, partition_key: str | None = None) -> list[dict]:
    """Return all entities from a table, optionally filtered by partition key."""
    table = _get_client().get_table_client(table_name)
    try:
        if partition_key:
            filter_str = f"PartitionKey eq '{partition_key}'"
            rows = list(table.query_entities(filter_str))
        else:
            rows = list(table.list_entities())
    except ResourceNotFoundError:
        logger.warning("Table %s not found or is empty", table_name)
        return []

    result = []
    for row in rows:
        item = dict(row)
        # Deserialise JSON-encoded lists/dicts
        for k, v in item.items():
            if isinstance(v, str) and v.startswith("[") or (isinstance(v, str) and v.startswith("{")):
                try:
                    item[k] = json.loads(v)
                except json.JSONDecodeError:
                    pass
        result.append(item)
    return result


def delete_partition(table_name: str, partition_key: str) -> None:
    """Delete all entities in a partition (used before re-inserting fresh data)."""
    table = _get_client().get_table_client(table_name)
    try:
        entities = list(table.query_entities(f"PartitionKey eq '{partition_key}'"))
        for entity in entities:
            table.delete_entity(
                partition_key=entity["PartitionKey"],
                row_key=entity["RowKey"]
            )
    except ResourceNotFoundError:
        pass


# ─────────────────────────────────────────────────────────────
# Domain-specific helpers
# ─────────────────────────────────────────────────────────────
def save_repos(repos: list[dict]) -> None:
    entities = [
        {"PartitionKey": "repos", "RowKey": r["name"], **r}
        for r in repos
    ]
    delete_partition("Repos", "repos")
    upsert_entities("Repos", entities)
    logger.info("Saved %d repos to Table Storage", len(repos))


def get_repos() -> list[dict]:
    return query_entities("Repos", partition_key="repos")


def save_branches(repo_name: str, branches: list[dict]) -> None:
    entities = [
        {"PartitionKey": repo_name, "RowKey": b["name"].replace("/", "_"), **b}
        for b in branches
    ]
    delete_partition("Branches", repo_name)
    upsert_entities("Branches", entities)
    logger.info("Saved %d branches for repo %s", len(branches), repo_name)


def get_branches(repo_name: str | None = None) -> list[dict]:
    return query_entities("Branches", partition_key=repo_name)


def save_pull_requests(repo_name: str, prs: list[dict]) -> None:
    entities = [
        {"PartitionKey": repo_name, "RowKey": str(pr["number"]), **pr}
        for pr in prs
    ]
    delete_partition("PullRequests", repo_name)
    upsert_entities("PullRequests", entities)
    logger.info("Saved %d PRs for repo %s", len(prs), repo_name)


def get_pull_requests(repo_name: str | None = None) -> list[dict]:
    return query_entities("PullRequests", partition_key=repo_name)
