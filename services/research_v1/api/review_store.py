"""Local SQLite reference and DynamoDB staging adapter with atomic audit writes."""

import json
import sqlite3


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False)


class SQLiteStore:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=10, isolation_level=None)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS reviews(job_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(job_id TEXT NOT NULL, request_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(job_id,request_id));
        """)

    def initialize(self, state):
        self.db.execute(
            "INSERT OR IGNORE INTO reviews VALUES(?,?,?)",
            (state["job_id"], state["revision"], encode(state)),
        )
        return json.loads(
            self.db.execute(
                "SELECT payload FROM reviews WHERE job_id=?", (state["job_id"],)
            ).fetchone()[0]
        )

    def get_event(self, job_id, request_id):
        row = self.db.execute(
            "SELECT payload FROM events WHERE job_id=? AND request_id=?",
            (job_id, request_id),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def history(self, job_id):
        return [
            json.loads(row[0])
            for row in self.db.execute(
                "SELECT payload FROM events WHERE job_id=? ORDER BY request_id",
                (job_id,),
            )
        ]

    def commit(self, old, new, event):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            updated = self.db.execute(
                "UPDATE reviews SET revision=?,payload=? WHERE job_id=? AND revision=? AND payload=?",
                (
                    new["revision"],
                    encode(new),
                    old["job_id"],
                    old["revision"],
                    encode(old),
                ),
            )
            if updated.rowcount != 1:
                self.db.rollback()
                return False
            self.db.execute(
                "INSERT INTO events VALUES(?,?,?)",
                (event["job_id"], event["request_id"], encode(event)),
            )
            self.db.commit()
            return True
        except sqlite3.IntegrityError:
            self.db.rollback()
            return False
        except BaseException:
            self.db.rollback()
            raise


class DynamoStore:
    """Low-level DynamoDB client. Payload stored as canonical JSON for exact comparisons."""

    def __init__(self, client, table):
        self.client, self.table = client, table

    @staticmethod
    def key(job_id, sk):
        return {"job_id": {"S": job_id}, "entry": {"S": sk}}

    def item(self, obj, sk):
        return {
            **self.key(obj["job_id"], sk),
            "payload": {"S": encode(obj)},
            "revision": {"N": str(obj["revision"])},
        }

    def get(self, job_id, sk):
        row = self.client.get_item(
            TableName=self.table, Key=self.key(job_id, sk), ConsistentRead=True
        ).get("Item")
        return json.loads(row["payload"]["S"]) if row else None

    def initialize(self, state):
        from botocore.exceptions import ClientError

        try:
            self.client.put_item(
                TableName=self.table,
                Item=self.item(state, "STATE"),
                ConditionExpression="attribute_not_exists(job_id)",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
        current = self.get(state["job_id"], "STATE")
        if current is None:
            raise RuntimeError("Review state disappeared")
        return current

    def get_event(self, job_id, request_id):
        return self.get(job_id, "EVENT#" + request_id)

    def history(self, job_id):
        args = {
            "TableName": self.table,
            "ConsistentRead": True,
            "KeyConditionExpression": "job_id = :j AND begins_with(#e, :p)",
            "ExpressionAttributeNames": {"#e": "entry"},
            "ExpressionAttributeValues": {":j": {"S": job_id}, ":p": {"S": "EVENT#"}},
        }
        rows = []
        while True:
            result = self.client.query(**args)
            rows.extend(json.loads(x["payload"]["S"]) for x in result.get("Items", []))
            if not result.get("LastEvaluatedKey"):
                return sorted(rows, key=lambda x: x["revision"])
            args["ExclusiveStartKey"] = result["LastEvaluatedKey"]

    def commit(self, old, new, event):
        from botocore.exceptions import ClientError

        actions = [
            {
                "Put": {
                    "TableName": self.table,
                    "Item": self.item(new, "STATE"),
                    "ConditionExpression": "#r = :r AND #p = :p",
                    "ExpressionAttributeNames": {"#r": "revision", "#p": "payload"},
                    "ExpressionAttributeValues": {
                        ":r": {"N": str(old["revision"])},
                        ":p": {"S": encode(old)},
                    },
                }
            },
            {
                "Put": {
                    "TableName": self.table,
                    "Item": self.item(event, "EVENT#" + event["request_id"]),
                    "ConditionExpression": "attribute_not_exists(job_id)",
                }
            },
        ]
        try:
            self.client.transact_write_items(TransactItems=actions)
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                reasons = exc.response.get("CancellationReasons", [])
                codes = {r.get("Code") for r in reasons}
                if "ConditionalCheckFailed" in codes and codes <= {
                    "None",
                    "ConditionalCheckFailed",
                    None,
                }:
                    return False
            raise
