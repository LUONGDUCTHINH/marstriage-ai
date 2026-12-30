"""One offline, unprivileged container per E1.47 ZIP. Run from repo root with -IB."""

import hashlib
import importlib
import io
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import Mock

IMAGE = "public.ecr.aws/lambda/python@sha256:c7be022ec2f81332c7e777616d3d39d9808723d31fb1f715f0dec8f2ab6af804"
SPECS = {
    "api": ("single_api", "SINGLE_API_ENABLED"),
    "dispatcher": ("controlled", "DISPATCH_ENABLED"),
    "observer": ("emergency", "WATCH_ENABLED"),
}


def inside(key, sha, count):
    assert platform.machine() == "aarch64" and sys.version_info[:2] == (3, 13)
    assert os.getuid() != 0 and os.statvfs("/").f_flag & os.ST_RDONLY
    # Docker Desktop also exposes dormant tunnel devices.
    for _, interface in socket.if_nameindex():
        if interface != "lo":
            assert (
                not int((Path("/sys/class/net") / interface / "flags").read_text(), 16)
                & 1
            )
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert all(
        line.split()[-1] == "lo"
        for line in Path("/proc/net/ipv6_route").read_text().splitlines()
    )

    def deny(event, args):
        if event in {"socket.connect", "socket.sendto", "socket.getaddrinfo"}:
            raise RuntimeError("Offline test forbids network")

    sys.addaudithook(deny)
    assert not any(
        k in os.environ
        for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")
    )
    path = Path("/candidate.zip")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    os.environ.update(
        AWS_DEFAULT_REGION="ap-southeast-2",
        AWS_REGION="ap-southeast-2",
        AWS_EC2_METADATA_DISABLED="true",
        JOBS_TABLE="fixture",
        ARTIFACTS_BUCKET="fixture",
        REVIEW_TABLE_NAME="fixture",
    )
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(path) as z:
            assert len(set(z.namelist())) == len(z.namelist()) == int(count)
            assert all(
                not Path(n).is_absolute() and ".." not in Path(n).parts
                for n in z.namelist()
            )
            assert z.testzip() is None
            z.extractall(tmp)
        sys.path.insert(0, tmp)
        name, flag = SPECS[key]
        mod = importlib.import_module(name)
        for dep in (
            mod,
            importlib.import_module("boto3"),
            importlib.import_module("botocore"),
        ):
            assert Path(dep.__file__).is_relative_to(tmp)
        for setting in (None, "false", "TRUE", "1"):
            os.environ.pop(flag, None)
            if setting is not None:
                os.environ[flag] = setting
            result = mod.handler({}, None)
            if key == "api":
                assert (
                    result["statusCode"] == 503
                    and json.loads(result["body"])["message"] == "HOLD"
                )
            else:
                assert result == {"state": "HOLD"}
        os.environ[flag] = "false"
        info = dict(
            package=key,
            sha256=sha,
            python=platform.python_version(),
            arch=platform.machine(),
            hold_cases=4,
        )
        if key == "api":
            importlib.import_module("review_lambda")
            from handler import S3
            from PIL import Image

            assert Path(Image.__file__).is_relative_to(tmp)
            for fmt in ["PNG", "JPEG"]:
                buf = io.BytesIO()
                Image.new("RGB", (32, 32)).save(buf, format=fmt)
                with Image.open(buf) as img:
                    img.load()
                    assert img.size == (32, 32)
            S3._request_signer._credentials = importlib.import_module(
                "botocore.credentials"
            ).Credentials("offline", "offline")
            for op in ["put_object", "get_object"]:
                url = S3.generate_presigned_url(
                    op, Params={"Bucket": "fixture", "Key": "sample"}
                )
                assert url.startswith(
                    "https://fixture.s3.ap-southeast-2.amazonaws.com/sample?"
                )
            info.update(codecs=["PNG", "JPEG"], regional_signing=True)
        else:
            watch = importlib.import_module("emergency")
            assert watch.WINDOW == 720 and watch.LEAD == 90
            if key == "dispatcher":
                assert mod.WINDOW - mod.LEAD == 630
                assert mod.token_for("3" * 32) == watch.token_for("3" * 32)
            else:
                now = [600]
                job = "3" * 32
                cluster = "arn:aws:ecs:ap-southeast-2:000000000000:cluster/fixture"
                arn = cluster.replace(":cluster/", ":task/") + "/" + "1" * 32
                token = watch.token_for(job)
                db, ecs, ctx = Mock(), Mock(), Mock()
                db.get_item.return_value = {
                    "Item": dict(
                        job_id=job,
                        phase="SPENT",
                        launch_token=token,
                        admitted_at=0,
                        stop_by=720,
                        watch_revision="rev",
                        active_task=arn,
                    )
                }
                ctx.get_remaining_time_in_millis.side_effect = lambda: (
                    (780 - now[0]) * 1000
                )
                times = []
                ecs.stop_task.side_effect = lambda **kw: times.append(now[0])
                ecs.describe_tasks.side_effect = lambda **kw: {
                    "tasks": [
                        dict(
                            taskArn=arn,
                            clusterArn=cluster,
                            startedBy=token,
                            taskDefinitionArn="rev",
                            launchType="FARGATE",
                            lastStatus="STOPPED" if times else "RUNNING",
                        )
                    ]
                }
                assert (
                    watch.observe(
                        db,
                        ecs,
                        job,
                        cluster,
                        "rev",
                        ctx,
                        lambda: now[0],
                        lambda n: now.__setitem__(0, now[0] + n),
                    )
                    == "STOPPED"
                )
                assert times == [630]
                info["mock_stop_seconds"] = times[0]
        print(json.dumps(info))


def run():
    os.umask(0o077)
    base = Path("artifacts").resolve()
    out = base / "e1_49"
    out.mkdir(exist_ok=True)
    for version in ("47", "48"):
        subprocess.run(
            ["shasum", "-a", "256", "-c", "SHA256SUMS"],
            cwd=base / ("e1_" + version),
            check=True,
            stdout=subprocess.DEVNULL,
        )
    packages = json.loads((base / "e1_47/packages.json").read_text())["packages"]
    results = []
    for key, (name, _) in SPECS.items():
        path = base / "e1_47" / (key + ".zip")
        meta = packages[key]
        assert (
            meta["handler"] == name + ".handler"
            and path.stat().st_size == meta["bytes"]
        )
        command = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--pull=never",
            "--platform=linux/arm64",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=64",
            "--memory=512m",
            "--cpus=1",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "--tmpfs",
            "/tmp:rw,exec,nosuid,nodev,size=128m,mode=1777",
            "--mount",
            f"type=bind,source={path},target=/candidate.zip,readonly",
            "--entrypoint",
            "/var/lang/bin/python3.13",
            IMAGE,
            "-IB",
            "-",
            key,
            meta["sha256"],
            str(meta["files"]),
        ]
        p = subprocess.run(
            command,
            input=Path(__file__).read_bytes(),
            stdout=subprocess.PIPE,
            check=True,
            timeout=120,
        )
        results.append(json.loads(p.stdout))
        print(key, "PASS", flush=True)
    (out / "arm64.json").write_text(
        json.dumps(dict(image=IMAGE, results=results), indent=2)
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if len(sys.argv) == 1:
        run()
    else:
        inside(*sys.argv[1:])
