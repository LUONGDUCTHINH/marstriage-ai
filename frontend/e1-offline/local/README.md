# E1.12 | Local CPU inference and SQLite review

From Finder, double-click Start-E1.command in the parent directory. Alternatively, run the following from the repository root and open the printed loopback address.

```sh
.venv/bin/python -I -B frontend/e1-offline/local/server.py
```

Keep Terminal open while working. Stop with Control+C. The browser launcher adds --open. No package installation, Docker, external API, cloud session or network downloads are required. Use the existing pinned Python environment and private artifacts/docker-build-e1-rc5/bundle. Predictor code comes from services/research_v1/inference/bundle. Do not publish the private model bundle or local evidence.

## Workflow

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
