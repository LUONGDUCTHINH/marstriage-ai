# Private E1.14.4 offline build

Use the prepared Apple Silicon Mac, the project Python 3.13.9 environment and the original local research bundle. Run from the repository root. Select a new private destination outside the source tree.

```sh
work="$(mktemp -d)"
.venv/bin/python -IB offline/packaging/build_mac.py "$work/E1.zip"
ditto -x -k "$work/E1.zip" "$work/clean"
app="$work/clean/MARSTRIAGE-AI-E1.14.4"
"$app/Verify.command"
"$app/runtime/bin/python3.13" -IB frontend/e1-offline/local/check_local.py
```

The last command uses the installed Python and application launchers and a disposable HOME. It needs Node, Playwright, Chrome and loopback access on the test host. Set NODE_PATH and CHROME_BIN for local installations. These tools are test dependencies only. Verify the outer SHA-256 independently before running any code from an archive.

The builder selects app files explicitly, resolves local installed dependencies from the six pinned model requirements and checks package files against their installed RECORD hashes. Botocore is limited to the exception imports needed by manifest_ref. The included CPython runtime is a curated subset of the local Anaconda distribution with its loadable libraries. Keep the archive private. This is an internal build for local use. No redistribution review, signing or notarization was performed. Never add the archive, extracted runtime, review database or personal artifacts to Git.

The application uses the bundled local interpreter. Verify.command checks listed file content and Python search paths. It cannot establish publisher identity. A new folder on the build Mac tests relocation only. Compatibility on another device, other macOS versions and Gatekeeper treatment of downloaded copies require separate checks.
