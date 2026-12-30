"""Offline-only SDK double, mounted outside the image. No credentials or transport."""

import base64
import hashlib
import io
import json
import os
from pathlib import Path

JOB = "a" * 32
KEY = f"inputs/jobs/{JOB}/image.png"
BUCKET = "marstriage-ai-e1-dev-artifacts-000000000000"
QUEUE = "https://sqs.ap-southeast-2.amazonaws.com/000000000000/marstriage-ai-e1-dev-inference-jobs"
STORE = Path("/tmp/objects")


def client(name, region_name, config):
    assert region_name == "ap-southeast-2"
    return {"s3": Storage, "sqs": Queue}[name]()


def resource(name, region_name, config):
    assert name == "dynamodb" and region_name == "ap-southeast-2"
    return Database()


class Storage:
    def get_object(self, Bucket, Key, VersionId):
        assert (Bucket, Key, VersionId) == (BUCKET, KEY, "input-v1")
        return {"Body": io.BytesIO(Path("/lab/sample.png").read_bytes())}

    def put_object(
        self, Bucket, Key, Body, ContentType, ServerSideEncryption, IfNoneMatch
    ):
        assert (Bucket, ServerSideEncryption, IfNoneMatch) == (BUCKET, "AES256", "*")
        prefix, execution, name = Key.split("/")
        assert prefix == "predictions" and execution == os.environ["JOB_ID"]
        assert name not in (".", "..") and not (STORE / "completed.json").exists()
        with (STORE / name).open("xb") as f:
            f.write(Body)
        return {"VersionId": "v1-" + name}


class Database:
    def Table(self, name):
        assert name == "marstriage-ai-e1-dev-jobs"
        return self

    def update_item(self, Key, ExpressionAttributeValues, ConditionExpression, **kw):
        assert Key == {"job_id": JOB}
        v = ExpressionAttributeValues
        if ":maximum" in v:
            assert kw["ReturnValues"] == "ALL_NEW"
            self.token = v[":token"]
            self.item = dict(
                job_id=JOB,
                owner="synthetic-owner",
                status="RUNNING",
                attempt_count=1,
                input_key=KEY,
                input_version_id="input-v1",
                sha256=hashlib.sha256(Path("/lab/sample.png").read_bytes()).hexdigest(),
            )
            if os.getenv("BAD_INPUT"):
                self.item["sha256"] = "0" * 64
            return {"Attributes": self.item.copy()}
        if ":error" in v:
            assert os.getenv("BAD_INPUT") and v[":next"] == "RETRY_PENDING"
            Path("/tmp/failed").touch()
            return
        assert (
            self.token == v[":token"] and "lease_token = :token" in ConditionExpression
        )
        assert v[":done"] == "SUCCEEDED" and v[":bucket"] == BUCKET
        assert v[":key"] == f"predictions/{JOB}-{self.token}/completed.json"
        self.item.update(
            status=v[":done"],
            result_bucket=v[":bucket"],
            result_key=v[":key"],
            result_version_id=v[":version"],
            result_sha256=v[":sha256"],
            model_version=v[":model"],
        )
        Path("/tmp/row").write_text(json.dumps(self.item))


class Queue:
    def receive_message(self, QueueUrl, VisibilityTimeout, **kw):
        assert QueueUrl == QUEUE and VisibilityTimeout == 900
        STORE.mkdir()
        return {
            "Messages": [
                {
                    "ReceiptHandle": "receipt",
                    "Body": json.dumps({"schema_version": 1, "job_id": JOB}),
                }
            ]
        }

    def change_message_visibility(self, QueueUrl, ReceiptHandle, VisibilityTimeout):
        assert (QueueUrl, ReceiptHandle) == (QUEUE, "receipt")
        if VisibilityTimeout == 60:
            assert Path("/tmp/failed").exists() and not list(STORE.iterdir())
            print("REJECTED_NO_OUTPUT")
        else:
            assert VisibilityTimeout == 900

    def delete_message(self, QueueUrl, ReceiptHandle):
        assert (QueueUrl, ReceiptHandle) == (QUEUE, "receipt") and not os.getenv(
            "BAD_INPUT"
        )
        row = json.loads(Path("/tmp/row").read_text())
        assert len(list(STORE.iterdir())) == 14
        print(
            json.dumps(
                {
                    "job": row,
                    "objects": {
                        p.name: base64.b64encode(p.read_bytes()).decode()
                        for p in STORE.iterdir()
                    },
                }
            )
        )
