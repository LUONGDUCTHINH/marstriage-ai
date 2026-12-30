# E1.18 • RC7 offline worker candidate

This check uses Docker Desktop on Apple Silicon in the desktop-linux context. It requires the locally cached RC6 image with the ID checked by build.sh, the private E1.10.1 synthetic PNG at the path in validate.sh and the prepared Python environment. A public clone alone lacks these prerequisites.

From the project root run the following commands. The first command builds the local RC7 tag using [Dockerfile.rc7](../../services/research_v1/inference/Dockerfile.rc7). The original Dockerfile describes the older base build and includes online package installation.

```sh
sh offline/rc7/build.sh
sh offline/rc7/validate.sh
.venv/bin/python -IB offline/check_ci.py
```

The build inherits the model and packages from RC6. It copies only the worker, inference adapter and deployment settings over that image. Never publish the image or private test artifacts without explicit authorization. Keep the model and local evidence out of Git.

## Configuration

The worker and its subprocess use the same loader. The image defines the frozen E1 model, Sydney region and E1 dev resource prefix. EXPECTED_ACCOUNT_ID determines the artifact bucket name. JOBS_TABLE and QUEUE_URL must exactly match the E1 resources and any supplied AWS region must match Sydney. These are consistency checks. The task role, IAM policies and AWS account still need independent verification. No account ID or credentials are baked into deployment.json. An older deployment file must be replaced when moving to this loader. MAX_MESSAGES defaults to one.

## Test boundary

The test runs the actual queue_worker.py entrypoint, aws_job.py child process and predict.py on CPU. A read-only, test-only Python module replaces boto3 inside isolated containers. It provides a synthetic message, captures job updates and collects versioned objects. It must never be added to the runtime image or a production Python path. No real AWS requests are part of this test.

A wrong E0 table must fail startup. An input digest mismatch must not publish outputs or acknowledge the message. A zero exit status alone does not establish successful inference. The positive path must provide a committed row, the completion marker and exactly 13 verified outputs. The Python verifier reads these through the current results API and review source reader using simulated storage. A newer version cannot supersede the pinned version. Invalid digest and changed version must both return 409 on both readers.

Each run prints a private directory under artifacts/e1_18. Inspect verified.json, completed.json, results/ and parity.json. Parity compares twelve files byte for byte and all JSON fields except model_load_seconds and single_warm_forward_and_postprocess_seconds. This check covers one synthetic input. It does not measure segmentation quality, cloud performance or live authorization. RC7 remains on runtime HOLD.
