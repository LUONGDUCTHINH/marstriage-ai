# E1.60 | Localhost demo

See [Demo setup and prerequisites](DEMO.md) for image selection, CPU inference, simulated cloud processing and the optional saved AWS result. The launcher keeps AWS on HOLD.

# E1.10.2 | Offline E1 results viewer

Open MARSTRIAGE-E1.html directly in a modern browser supporting Web Crypto for local files. No server, account, model, backend or network is needed. The Vietnamese interface shows fixed synthetic data. Runtime remains HOLD.

From the repository root, choose an unused HTML filename. The builder reads the original E1.10.1 fixture directory pinned in build.py. It fails on missing or modified source files. The archive and local build evidence are ignored by Git. The standalone output works without that directory.

```sh
python3 -B frontend/e1-offline/build.py artifacts/MARSTRIAGE-E1.html
node frontend/e1-offline/test.cjs artifacts/MARSTRIAGE-E1.html
```

The test requires locally available Playwright and Chromium. Set NODE_PATH or CHROME_BIN for nonstandard installations. Screenshots are written beside the supplied HTML. Browser contexts run offline with service workers blocked. The tests check 1360×950, 390×844 and 320×640 Chromium layouts, layer changes, keyboard and pointer interaction, overlay parity at 45%, ten scenarios, clearing and rapid switching, and modified payload rejection. Small viewports emulate touch. No physical phone or Safari validation.

The page embeds public fixture responses and 13 assets. Internal job and marker records stay out of the HTML. The builder verifies source checksums and the browser verifies the embedded payload, file inventory, metadata and bytes before display. The fixed synthetic URL and version conventions apply only to this fixture. Integrity checks detect damage relative to a trusted build. They do not authenticate a replaced HTML file. No URL is fetched. No upload, external import, persistence, review submission or cloud control exists.

The probe reads raw float32 maps with zero-based coordinates from the top left. Heatmap colors encode values from 0 to 1. Opacity and split settings only affect rendering. The review flag comes from the frozen result report. Terrain concern is illustrative. No real inference or safety determination is made.

## E1.10.3 | Offline human review

Open the generated HTML and choose Đánh giá. Three synthetic jobs reuse the same verified input. Choose a decision and confirm to finalize. Rejection and correction require a reason. Correction also requires at least one changed pixel. Select a class and brush radius, drag or tap on the canvas, or use arrow keys and Space. Undo covers 30 strokes. The original analysis remains unchanged.

The queue, drafts and decisions live in memory for this tab only. Export history from Lịch sử and individual grayscale PNG corrections from their finalized jobs before closing or refreshing. Use synthetic comments only. The JSON uses public event fields and excludes mask bytes. Downloads are local. Browser ownership, revision and replay rules are simulations. No real authentication, durable audit, multi-tab coordination, cloud storage or submission is provided.

Run the browser tests above before checking exports. Use a dedicated output directory because tests save synthetic PNGs, histories and screenshots beside the HTML. From the repository root run the following with that directory as the final argument.

```sh
.venv/bin/python -B frontend/e1-offline/check_exports.py artifacts
```

The checker uses the existing RC1 mask validator and a mocked submission stage with in-memory objects. C29 and C32 now exercise [offline reconciliation](../../services/research_v1/reconciliation/README.md). The checker verifies one reversible quarantine per failed version and preserves the successful replay. There is no live cleanup or deletion authority. The browser tests use Chromium with touch emulation for narrow screens.
