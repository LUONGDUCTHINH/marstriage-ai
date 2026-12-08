"""Candidate Lambda entrypoint: review_lambda.handler; existing job routes delegated."""

import json
import os

import boto3
import handler as legacy
from review_backend import ReviewService, S3Masks
from review_http import create_handler
from review_queue import IndexedDynamoStore
from web_identity import get_web_owner

# Server-controlled allowlist. No entitlement is taken from client JSON.
allowed = json.loads(os.environ.get("REVIEWER_OWNERS_JSON", "[]"))
if not isinstance(allowed, list) or any(
    not isinstance(x, str) or not x.startswith("cognito:") for x in allowed
):
    raise RuntimeError("Invalid reviewer allowlist")
store = IndexedDynamoStore(boto3.client("dynamodb"), os.environ["REVIEW_TABLE_NAME"])
service = ReviewService(
    store, S3Masks(legacy.S3, legacy.BUCKET), legacy.load_job, legacy.S3, legacy.BUCKET
)
handler = create_handler(
    service,
    get_web_owner,
    frozenset(allowed).__contains__,
    store.list_states,
    legacy.handler,
)
