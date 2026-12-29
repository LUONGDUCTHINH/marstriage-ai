# E1.40 • Offline browser integration

This separate browser target uses the E1 viewer and job adapter. It leaves the Local app, mock session API and replay page unchanged. Only the Playwright harness supplies the virtual localhost page, callback, Cognito redirects, token exchange, API responses and signed object downloads. The build points exclusively to reserved .invalid service names. Opening index.html from disk is intentionally blocked.

Run from the repository root on the workstation with E1.35 and E1.37 evidence, boto3, Chrome and Playwright installed.

```sh
.venv/bin/python -IB frontend/e1-offline/local/check_aws.py
.venv/bin/python -IB frontend/e1-offline/cloud/build.py
export NODE_PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
export CHROME_BIN="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
node frontend/e1-offline/cloud/test.cjs
```

See the desktop and mobile screenshots under ignored artifacts/e1_40. The test uses the synthetic input and saved outputs from E1.38. E1.41 pins a single synthetic job ID in the build. The API and Dispatcher must enforce the same restriction independently.

## Boundaries

- The OAuth endpoint origin is the hosted login domain. JWT issuer and audience validation belong to the gateway and guarded API. Request only the jobs scope. No client secret, refresh or ID token is needed by the viewer.
- The PKCE transaction is held in sessionStorage for a single callback with a five-minute age check. The access token stays in memory and expires early. Reload requires sign-in. Logout clears the local token and navigates to hosted logout.
- The viewer permits a single submission per page, shows the job ID and never resubmits automatically. On failure, reconcile that ID before creating another job. Closing the viewer or ending polling does not cancel ECS. There is no server-side single-job guarantee in this UI.
- Review writes remain unavailable. API 403 stops the flow. The browser test checks PUT payload length before Chromium adds Content-Length. Interception does not establish live CORS, signature acceptance, token validation, IAM permissions or runtime readiness.
- Any later live build needs a separate approved endpoint configuration, exact origin and callback handling, validated CORS, API stage and permissions, restricted admission and independent stop controls. No AWS activation is part of this build.

## E1.47 · Private HOLD candidate

Run locally from the repository root with the original E1.44 plan, E1.45 input and E1.38 fixture. Use the Chrome and NODE_PATH environment above.

```sh
.venv/bin/python -B frontend/e1-offline/cloud/candidate.py
.venv/bin/python -B frontend/e1-offline/cloud/check_candidate.py
node frontend/e1-offline/cloud/test.cjs --candidate
.venv/bin/python -IB services/research_v1/packaging/build_e147.py
```

For a locked preview use the candidate builder with `--preview` and open http://localhost:5173/. Only / and /auth/callback serve the same inert page. No local file browsing, callback logging, API calls or login. The hosted domain follows infra/aws/web-auth.tf and needs a fresh read-only comparison before activation. The mock build remains separate. Treat artifacts/e1_47 as private.

The operator process is separate from the browser. An explicitly approved job must already be UPLOADED. The handoff in services/research_v1/dispatcher/admission.py requires the pinned job, owner digest, SHA-256, input version, task revision and an expiry within 120 seconds. Use injected clients with retries disabled. The operator creates a conditional ARMED row, checks an independent watch heartbeat, rereads the upload and requests one synchronous dispatch. The dispatcher conditionally consumes the row. A timeout or ambiguous result requires reconciliation of the control rows, queue, job and task. Never rearm or resend automatically. STOPPED describes task state only. Success requires the job result and all 13 files.

The UI allows up to 14 minutes of polling including admission. With a 15-minute token it reserves 30 seconds for clock skew and 15 seconds for overhead. A late submission requires fresh login. Networking delays can still interrupt observation. Closing the page never cancels a task. Both stop paths target 630 seconds from admission with 90 seconds of margin. This is a stop request, without a guaranteed upper bound on actual termination.

No activation entry point is included. Terraform still refers to E1.42. Any later change requires checking the three new package digests, runtime compatibility, IAM and a separate reviewed plan. Preserve concurrency zero, disabled flags and disabled rule until explicit runtime authorization.

## E1.51 · Cognito-only preview

Run `.venv/bin/python -B frontend/e1-offline/cloud/auth_preview.py` from the repository root for the locked page at http://localhost:5173/. Stop any other process on that port before starting a preview. The server binds only to IPv4 loopback. The page cannot create jobs, upload images, or call the API. Login stays disabled by default.

For a separately approved user sign-in check, the optional `--cognito-only` argument enables only Cognito authorization, token exchange and logout. Use the local browser and keep the callback URL and credentials private. The origin and public client are derived from the verified local snapshots. No client secret or job identifier is included. The callback clears the authorization code from browser history. Receiving a token does not verify JWT acceptance by the API. Sign out and stop the loopback server when done.

For offline tests run `node frontend/e1-offline/cloud/auth-test.cjs` with NODE_PATH and CHROME_BIN set as above. DNS resolution is disabled for the test page and Playwright intercepts its requests. The E1.47 job viewer still defaults to HOLD.
