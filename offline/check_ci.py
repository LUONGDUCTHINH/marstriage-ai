"""Run the local source and model regression suite in a dedicated interpreter."""

import argparse
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "services/research_v1"


def main():
    if not __debug__:
        raise SystemExit("Assertions are required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=ROOT / "artifacts")
    artifacts = parser.parse_args().artifacts.resolve()
    bundle = artifacts / "docker-build-e1-rc5/bundle"
    evidence = artifacts / "aws_pipeline_integration/20261208T031636_021925Z_review.zip"
    predictor = bundle / "predict.py"
    for path in (
        predictor,
        bundle / "model/model.safetensors",
        bundle / "pipeline.json",
        evidence,
    ):
        if not path.is_file():
            raise SystemExit(f"Missing private prerequisite: {path.name}")
    if predictor.read_bytes() != (SERVICE / "inference/bundle/predict.py").read_bytes():
        raise SystemExit("Private predictor differs from current source")

    def guard(event, args):
        if event == "subprocess.Popen":
            executable, command, *_ = args
            if executable == sys.executable and command[:2] == [
                sys.executable,
                str(predictor),
            ]:
                return
        if event.startswith(
            ("socket.connect", "socket.getaddrinfo", "subprocess.", "os.system")
        ):
            raise PermissionError(event)

    os.chdir(ROOT)
    os.environ.clear()
    sys.addaudithook(guard)
    sys.path[:0] = [
        str(ROOT / "src"),
        str(ROOT / "offline"),
        str(SERVICE / "reconciliation"),
        *(str(SERVICE / d) for d in ("api", "dispatcher", "inference", "tests")),
    ]
    with tempfile.TemporaryDirectory(prefix="e1-ci-") as home:
        os.environ.update(
            HOME=home,
            PATH=os.defpath,
            COGNITO_ISSUER="https://issuer.invalid",
            COGNITO_CLIENT_ID="offline-test",
            AWS_EC2_METADATA_DISABLED="true",
            E1_BUNDLE=str(bundle),
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            PYTHONDONTWRITEBYTECODE="1",
        )
        import pytest
        import test_http
        import test_review

        with zipfile.ZipFile(evidence) as archive:
            marker = json.loads(archive.read("mock_completion_marker.json"))
            result = json.loads(archive.read("local_inference_result.json"))
        for name, checks in (
            ("Review", test_review.run_tests(marker, result)),
            ("HTTP", test_http.run_tests(marker, result)),
        ):
            assert checks and all(value is True for value in checks.values()), name
            print(f"{name} checks passed: {len(checks)}")

        class RequiredTests:
            skipped = False

            def pytest_runtest_logreport(self, report):
                if report.skipped:
                    self.skipped = True

            def pytest_collectreport(self, report):
                if report.skipped:
                    self.skipped = True

        required = RequiredTests()
        code = pytest.main(
            [
                "-q",
                "-W",
                "error::pytest.PytestReturnNotNoneWarning",
                "-p",
                "no:cacheprovider",
                "tests/unit",
                "services/research_v1/tests",
            ],
            plugins=[required],
        )
        if required.skipped:
            raise SystemExit("Required tests skipped")
        return code


if __name__ == "__main__":
    raise SystemExit(main())
