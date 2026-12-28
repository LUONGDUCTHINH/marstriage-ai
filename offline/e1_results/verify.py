"""Validate only local fixture responses. Never resolve a URL."""

import json

import aws_job
from fixtures import CFG, HERE, JOB, NAMES, OWNER, Store, encode, marker, sha, url
from jsonschema import Draft202012Validator

SCHEMA = json.loads((HERE / "results.schema.json").read_bytes())
Draft202012Validator.check_schema(SCHEMA)
BODY = Draft202012Validator(SCHEMA)


def require(ok, stage):
    if not ok:
        raise ValueError(stage)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate field")
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique)


def verify(response, folder, job, who):
    # job is a trusted harness input, never taken from the response.
    require(who == OWNER == job["owner"], "owner")
    require(
        response["statusCode"] == 200
        and response["headers"]
        == {"content-type": "application/json", "cache-control": "no-store"},
        "response",
    )
    body = decode(response["body"])
    require(BODY.is_valid(body), "schema")
    require(body["job_id"] == JOB and type(body["url_ttl_seconds"]) is int, "job")
    require(
        not folder.is_symlink() and {p.name for p in folder.iterdir()} == set(NAMES),
        "inventory",
    )
    for name in NAMES:
        rec = body["files"][name]
        path = folder / name
        require(rec["url"] == url(name, rec["version_id"]), "fixture URL")
        require(
            type(rec["size_bytes"]) is int
            and not path.is_symlink()
            and path.is_file()
            and path.stat().st_size == rec["size_bytes"],
            "size",
        )
        require(sha(path.read_bytes()) == rec["sha256"], "checksum")
    expected = marker(folder, job["sha256"])
    require(
        job == Store(expected).job and sha(encode(expected)) == job["result_sha256"],
        "manifest",
    )
    for name, ref in expected["outputs"].items():
        require(
            body["files"][name]["version_id"] == ref["version_id"], "object version"
        )
    require(
        sha((folder / "input_resized.png").read_bytes()) == job["sha256"],
        "synthetic input",
    )
    decode((folder / "result.json").read_bytes())
    aws_job.verify_outputs(folder, job["sha256"], CFG)
    return body
