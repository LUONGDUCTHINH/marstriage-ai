# Operations and CI

Owners: Khoa — DevOps & Frontend; Long — AWS & Backend.

## Foundation CI

[CI configuration](../../.github/workflows/ci.yml) runs on pull requests targeting
`main`, pushes to `main`, and manual dispatch. It configures:

- Ruff lint and formatting checks on Python 3.13.
- Source distribution and wheel builds, plus wheel imports in a fresh environment.
- Unit tests on Python 3.11, 3.12, 3.13, and 3.14.

Actions are pinned to commit SHAs, job permissions are `contents: read`, checkout
does not persist credentials, and jobs have timeouts. CI has no AWS login, model
training, dataset downloads, publishing, or deployment steps.

Workflow configuration is not proof that a run passed. Inspect the PR checks and
linked Actions run for actual status. Do not describe an unexecuted matrix as
verified. Tests cover packaging and offline loader behavior, not backend or model
behavior. The optional data extra and real dataset downloads are not part of CI.

The workflow uses the installed development dependency ranges from
`pyproject.toml`; they are not a fully locked environment. Record tool versions
for reproducibility and revisit locking when application dependencies are added.

GitHub Actions references:
[checkout](https://github.com/actions/checkout) and
[setup-python](https://github.com/actions/setup-python).

## AWS work still to design

See [AWS placeholders](../../infra/aws/README.md). Define the environment model,
service selection, least-privilege roles, GitHub OIDC federation, state storage,
cost limits, logging, rollback, and teardown before adding deployment automation.
No AWS infrastructure or deployment workflow exists at this stage.

Thịnh and Khoa still need to agree on required reviews and checks before
configuring branch protection. Long and Khoa must review any future cloud changes.

## Offline E1 regression

Run from the project root in the existing research environment with the foundation package installed, pytest 9, boto3, Pillow and the local inference dependencies. Use Python 3.13 and a trusted local artifact directory.

```sh
.venv/bin/python -IB offline/check_ci.py
```

For a private source snapshot, use the prepared interpreter by absolute path and pass `--artifacts /absolute/path/to/artifacts`. The runner expects the original `aws_pipeline_integration/20261208T031636_021925Z_review.zip` and `docker-build-e1-rc5/bundle` including model files. It checks that the predictor matches the source. Never include the artifact tree in a source release.

The runner uses synthetic Cognito settings, a temporary home and offline model settings. It runs the review and HTTP helpers plus the foundation and research pytest suites. Missing prerequisites, skipped tests and pytest return-value warnings fail the run. The parent hook blocks socket connections and subprocesses except the local predictor. The child uses offline model settings. These guards do not provide OS-level isolation. No deployment, cloud credentials or cloud tests are needed.

Run Ruff separately with `ruff check --no-cache .` and `ruff format --check --no-cache .`. The Linux ARM64 security workflow and hosted CI require separate verification. A foundation wheel covers the Python namespaces only. The UI, services and private model are separate dependencies.
