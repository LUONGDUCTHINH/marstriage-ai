# E1.24 · RC7 private ECR decision

**NO-GO for RC7. Prepare RC8.** This is a release recommendation for this
project. ECR was not contacted. Keep deployment and runtime on HOLD.

Trivy 0.77.0 scanned the same Linux ARM64 image pinned in ECR-HOLD.md with
the project-local DB updated 2026-12-28 13:15 UTC. The previous DB was dated
2026-12-14. The image was scanned locally with vulnerability and secret scanners.
The raw report, DB metadata and per-package comparison are private files under
`artifacts/e1_24`. Use `--cache-dir "$PWD/artifacts/e1_24/cache"` from the root
for this cache. The global cache is independent.

All 48 previous HIGH ID/package/version tuples remain. Nine more appear with
the new database. 57 entries represent 19 IDs. There are zero CRITICAL entries,
90 MEDIUM, 96 LOW, 29 UNKNOWN and zero detected secrets. Scanner results do
not establish exploitability or absence of secrets.

| Group | Previous | Current | Disposition |
|---|---:|---:|---|
| util-linux | 36 | 36 | Four IDs across nine binary packages. No mount or namespace operation in the worker path. Keep capabilities dropped and reassess base updates. |
| ncurses | 4 | 4 | No interactive terminal in the worker. Keep open. |
| SQLite | 3 | 6 | No SQLite CLI in RC7. Shared library present. No direct SQL input in the inference path. |
| systemd libraries | 2 | 2 | No systemd-homed executable observed. Retain library findings. |
| ACL | 1 | 1 | No explicit ACL operations in application code. Retain for OS refresh. |
| Perl | 1 | 1 | Deferred fix. No Perl archive workflow in inference. |
| pip vendored setuptools | 1 | 1 | Review separately below. |
| glibc | 0 | 2 | Core runtime, retain both pending updated packages and reassessment. |
| dpkg | 0 | 1 | No runtime package installation intended. Retain. |
| Debian shadow | 0 | 2 | Patch login.defs and passwd in RC8. |
| Transformers | 0 | 1 | Update the pinned inference dependency in RC8. |

Four rows list a fixed version. 52 are marked affected and one fix deferred.
The lack of a listed fix is not acceptance. No finding was suppressed.

- [Debian shadow advisory](https://security-tracker.debian.org/tracker/CVE-2026-150246). Replace 1:4.17.4-2 with a patched trixie release, at least 1:4.17.5-0+deb13u1. Verify both binary packages.
- [Transformers advisory](https://github.com/advisories/GHSA-p9cj-vqc4-6qf6). RC7 uses 5.23.0 and a local SegFormer model with local_files_only=True. The affected serve interface is not the worker entrypoint. Select a compatible patched release at least 5.25.0, regenerate ARM64 locks and hashes and check model compatibility.
- [Setuptools advisory](https://github.com/pypa/setuptools/security/advisories/GHSA-5rjg-fvgr-3xxf). Runtime metadata is 84.2.1. pip 26.3 lists 70.3.0 in both _vendor/bom.cdx.json and vendor.txt. Its vendor tree contains pkg_resources but no package_index.py. The affected PackageIndex path was not established. Review removing build tooling from the final image and rescan. Do not downgrade or blanket-ignore.

Build RC8 from a verified refreshed base. The RC7 Dockerfile inherits RC6,
so merely editing requirements will not install fixes. Recheck Linux ARM64,
UID 10001, locked dependencies, local-only loading, all 13 outputs, review
and rejection tests, and RC7 parity. Investigate any numerical differences.
Refresh the scan again and document remaining risk before a separate push decision.
