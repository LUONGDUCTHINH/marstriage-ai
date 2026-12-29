# E1.19 | Local CPU and simulated AWS Cloud

From Finder, double-click Start-E1.command in the parent directory. Alternatively, run the following from the repository root and open the printed loopback address.

```sh
.venv/bin/python -I -B frontend/e1-offline/local/server.py
```

Keep Terminal open while working. Stop with Control+C. The browser launcher adds --open. No package installation, Docker, external API, cloud session or network downloads are required. Use the existing pinned Python environment and private artifacts/docker-build-e1-rc5/bundle. Predictor code comes from services/research_v1/inference/bundle. Do not publish the private model bundle or local evidence.

## Choose a mode

The app starts in **Local** on a fresh tab. **AWS Cloud · Mô phỏng** switches to a loopback simulator. Select **Đăng nhập thử** and **Thử ảnh tổng hợp** or upload a square PNG or JPEG. Both modes run the same local CPU predictor. No AWS credentials are required. Switching modes reloads the page and discards unconfirmed edits after confirmation.

The mock session keeps up to eight jobs in process memory, independent of Local SQLite. Its opaque token and pending job reference are scoped to browser session storage. The token expires after 30 minutes. Expired sessions are removed on subsequent simulator requests. Logging out removes the session. Stopping the server ends all sessions. Export confirmed decisions and masks before leaving. The mock login represents one reviewer and does not implement Cognito JWT validation.

### Simulated API

All routes below use the same loopback origin with a /mock prefix. Only the simulation uses /login and /logout. The browser never contacts a cloud host. Input transfer and object retrieval use local, session-bound handles instead of real signed URLs. The mock uses the source results and human review handlers. It imitates job control, storage, and identity. It does not exercise gateway authorization, CORS, Lambda, ECS, SQS or S3 permissions.

| Request | Browser behavior |
| --- | --- |
| POST /web/jobs | Send request_id, content_type, size_bytes and sha256. Check the returned upload instructions. |
| PUT /upload/{id} | Transfer bytes with checksum, MIME, AES256 and create-only headers. The browser supplies the length. |
| POST /web/jobs/{id}/complete-upload | Start one background CPU job after upload verification. |
| GET /web/jobs/{id} | Poll for completion with a bounded wait. Reloading during processing resumes reads without a second upload. |
| GET /web/jobs/{id}/results | Download exactly 13 objects and verify their versions, sizes, digests and model report. |
| GET or POST /web/jobs/{id}/review | Register the prediction or submit a final decision with request_id, expected_revision and optional mask_base64. |
| GET /web/jobs/{id}/review/history and /review/correction | Restore the audit event and verified correction mask. |
| GET /web/reviews | Display the current session's registered reviews. |

Run the offline browser check from the project root after setting NODE_PATH and CHROME_BIN for your local Playwright installation. It uses a disposable home, tests session isolation and verifies that mock jobs leave no records in the local database.

```sh
.venv/bin/python -IB frontend/e1-offline/local/check_cloud.py
```

## Local workflow

1. Choose a square single-frame JPEG or PNG, up to 10 MiB and 4096 pixels per side. The sample button uses the synthetic E1.10.1 PNG. Both paths run actual CPU inference. The first request loads and checks the model. Predictor.run_file includes a warm forward. The reported warm timing excludes model startup and file transfer.
2. The server validates all 13 outputs, returns inline bytes and per-file hashes, then removes temporary inputs and outputs on normal completion. Browser verification includes input identity, model hash, output inventory, size, checksum and report consistency. No file URLs are followed. The internal loopback response is specific to this viewer.
3. Inspect the five layers and pixel probe. The score is the top-decile mean of raw entropy. NOT_FLAGGED allows manual review. It does not certify safety.
4. Export the original class mask and inference report. Use Đánh giá to finalize one decision for the current prediction. Export corrected grayscale class IDs and Lịch sử JSON separately. The history includes source and correction digests. The original result stays unchanged.
5. Select **Ảnh mới / Lịch sử** to browse saved predictions. A reload or restart returns to this list. Reopening a row verifies stored results without running the model. Each inference creates a new record, even for repeated input. A confirmed decision is final for that record. Drafts disappear after reload.

## Storage and privacy

The application creates `~/Library/Application Support/MARSTRIAGE-AI/reviews.sqlite3` on first launch. It retains the 13 outputs including the resized image, a thumbnail, input digest, metadata, confirmed comments and corrections. The uploaded full-resolution file is temporary. The server saves verified predictions even if the browser later loses the response. No automatic purge or application-level encryption. Keep the database private. Use the verified SQLite snapshots below for backup. Older tab-only reviews are not imported.

The app binds to a random port on 127.0.0.1. The single local reviewer shares one history across tabs. Origin, host and session checks restrict POST requests. This is for a trusted, single-user Mac. It has no remote login or cloud transport.

- /infer runs the local model and commits the prediction and initial review state together.
- /history lists 20 records per page. /open returns the stored prediction, metadata and saved decision.
- /review uses the existing ReviewService and SQLiteStore. It validates a grayscale correction, persists the PNG inside the event, and commits the event and status update atomically. A matching retry returns the same event. A conflicting request returns HTTP 409. Reopen the record before acting on an uncertain outcome.

## Offline regression

From the project root with the existing Node, Playwright, Chromium and Python environments, run the following. Set NODE_PATH and CHROME_BIN to the installed paths if needed.

```sh
.venv/bin/python -IB frontend/e1-offline/local/check_local.py
```

This runs test.cjs against a disposable home, then history-test.cjs against a separately restored profile. It checks that the original database stayed byte-identical. Use this launcher for automated tests to avoid writing test data to personal history. Browser requests are restricted to the test origin. The portable HTML demo remains session-only.

## E1.14.3 • Local backup and recovery

Use the prepared Mac environment from the repository root. Stop the server after saving decisions for a clear cut-off. The SQLite backup API includes committed WAL data and skips uncommitted work. Each snapshot contains all saved predictions with their 13 outputs, previews, review records, comments, timestamps and inline corrections. Drafts, original full-resolution uploads, model weights and source code are outside the database.

Choose new names on each run. The example below targets the default profile and uses a private local directory.

```sh
mkdir -p -m 700 "$HOME/MARSTRIAGE-Backups"
tool=frontend/e1-offline/local/backup.py
archive="$HOME/MARSTRIAGE-Backups/reviews-01.zip"
profile="$HOME/MARSTRIAGE-Backups/restored-01"
.venv/bin/python -IB "$tool" backup "$archive"
.venv/bin/python -IB "$tool" verify "$archive"
.venv/bin/python -IB "$tool" restore "$archive" "$profile"
.venv/bin/python -IB frontend/e1-offline/local/server.py --profile "$profile" --open
```

Check the printed counts against expectations, especially if zero jobs are reported. Open the history, compare a saved prediction, correction and comments, then exit with Control+C. A restored profile is writable. Continue using the same --profile option to retain subsequent work there. The ordinary launcher still opens the original database. There is no automatic merge, overwrite or default profile switch. To back up a restored profile, pass its database explicitly.

```sh
.venv/bin/python -IB "$tool" backup "$HOME/MARSTRIAGE-Backups/reviews-02.zip" --database "$profile/reviews.sqlite3"
```

The archive contains a standalone reviews.sqlite3 and manifest.json with UTC creation time, format, byte count, counts and SHA-256. Verification reads only these fixed entries, verifies schema and integrity, checks event links, revision and decision, recomputes request and correction digests, and validates the frozen E1 output contract. Only the current schema with at most one final decision per record is supported. Verification uses the checked-in pipeline configuration without running inference.

Keep archives on a private local filesystem supporting hard links, such as APFS. Allow temporary space for about three database copies during backup plus space for per-job validation. A failed publication may leave an empty directory. Retry with a fresh name. Never remove a WAL or journal to force validation. If a profile fails, preserve it and verify another trusted backup in a new directory.

The ZIP contains unencrypted private data. Its checksum detects accidental corruption. It cannot authenticate the sender or prevent deliberate replacement. Use trusted archives only. For device-loss protection, keep a separate encrypted copy on another device and verify the copied archive. A snapshot on the same Mac alone cannot protect against disk loss.

### Offline integrity regression

```sh
.venv/bin/python -IB frontend/e1-offline/local/check_backup.py
.venv/bin/python -IB frontend/e1-offline/local/check_local.py
```

Tests use disposable inputs and directories. The integrity suite uses the private CPU bundle and synthetic image. The browser suite additionally requires the local Playwright and Chrome setup described above.

## E1.38 • Offline replay of the Fargate result

Run from the repository root on the workstation that holds the private E1.35 input and E1.37 evidence. The generator needs boto3 in the virtual environment. The browser test needs Node, Playwright and Chrome.

```sh
.venv/bin/python -IB frontend/e1-offline/local/check_aws.py
export NODE_PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
export CHROME_BIN="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
node frontend/e1-offline/local/aws-test.cjs
open artifacts/e1_38/preview.html
```

Select **Xem kết quả**. The standalone page renders the saved synthetic result, including all five layers. It contains embedded output data and stays under ignored artifacts. The normal Local and AWS simulation modes remain unchanged.

The generator checks the original completion marker against its recorded SHA-256, matches the input and verifies all 13 outputs. It exercises the guarded Python API with simulated Gateway claims and mocked storage. It substitutes job and version identifiers before embedding responses. The browser replays those responses in memory with network connections disabled. No token, signature or AWS resource is obtained from a live service. The simulated owner does not gain access to the original ECS job.

The bridge uses an injected transport and access-token provider. It sends the bearer token only to the API, checks the signed PUT requirements, binds completion and polling to the uploaded version and checks all result URLs before downloading. Polling ends after at most 60 status reads. Stopping observation does not stop a task. The preview has no review writes and never automatically submits a replacement job.

### Outstanding before live integration

- Align the browser origin with the configured HTTP API and S3 CORS origin `http://localhost:5173`. The normal loopback server uses a different host and a dynamic port. Preserve the offline content security policy.
- Verify Cognito sign-in, callback and PKCE, access-token scope `marstriage-api/jobs.access`, issuer and app client. The fixture starts after JWT validation. Keep reviewer permissions separate.
- Verify the deployed handler, identity environment, API stage, reachable endpoint, invoke permission and actual browser preflights. The Terraform integration disables the default endpoint. Verify signed PUT and GET requests and exposed version headers with a separately approved live test.
- Confirm dispatcher admission, duplicate prevention, timeout, stop authority and cost limits before any runtime approval. The replay substitutes a saved success for execution. The previous one-task approval does not cover another job.
