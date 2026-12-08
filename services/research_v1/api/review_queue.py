"""Registered owner queue; never scan all reviews or expose global queue."""

import json

from review_store import DynamoStore, SQLiteStore


class IndexedDynamoStore(DynamoStore):
    def item(self, obj, sk):
        item = super().item(obj, sk)
        if sk == "STATE":
            item["review_owner"] = {"S": obj["owner"]}
        return item

    def list_states(self, owner, limit, cursor):
        args = {
            "TableName": self.table,
            "IndexName": "review-owner-index",
            "KeyConditionExpression": "review_owner = :o",
            "ExpressionAttributeValues": {":o": {"S": owner}},
            "Limit": limit,
        }
        if cursor:
            args["ExclusiveStartKey"] = {
                **self.key(cursor, "STATE"),
                "review_owner": {"S": owner},
            }
        page = self.client.query(**args)
        rows = []
        for item in page.get("Items", []):
            state = self.get(item["job_id"]["S"], "STATE")
            if state and state["owner"] == owner:
                rows.append(state)
        key = page.get("LastEvaluatedKey")
        return rows, key["job_id"]["S"] if key else None


class IndexedSQLiteStore(SQLiteStore):
    def list_states(self, owner, limit, cursor):
        rows = self.db.execute(
            "SELECT payload FROM reviews WHERE json_extract(payload,'$.owner')=? AND job_id>? ORDER BY job_id LIMIT ?",
            (owner, cursor or "", limit + 1),
        ).fetchall()
        states = [json.loads(r[0]) for r in rows[:limit]]
        return states, states[-1]["job_id"] if len(rows) > limit else None
