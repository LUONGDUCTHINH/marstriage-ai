# E1.26 · RC8 private storage decision

**Conditional recommendation for one private upload only. No authorization
to push or run.** Retain all 53 HIGH package findings as open. There is no
need for another rebuild solely to store this verified candidate privately.
This decision does not cover production, public distribution, or future images.

## Scope and evidence

E1.25 report verified against SHA256SUMS. Trivy 0.77.0 with database
2026-12-28 13:15 UTC reported zero CRITICAL, 53 HIGH, 89 MEDIUM, 93 LOW,
29 UNKNOWN and zero detected secrets. A scan cannot rule out undiscovered
issues or prove a path is unreachable. All HIGH rows are Debian OS packages.
52 affected, one deferred, no fixed version listed for these rows.
The private E1.26 high.csv and review.md map all rows to 16 Debian advisories.
Debian tracker showed vulnerable trixie packages for all 16 at review.
No exception file or severity filter is applied.

| Group | Rows / IDs | Exposure and runtime follow-up |
|---|---:|---|
| util-linux | 36 / 4 | No mount or namespace operation in the worker. mount and nsenter exist. mount and umount have setuid bits. Review removing unneeded privileges before activation. |
| SQLite | 6 / 6 | libsqlite3 is present. No sqlite3 CLI or SQL/database input in this image worker. Do not extend this assessment to the local SQLite application. |
| ncurses | 4 / 1 | Batch worker has no interactive terminal workflow. Do not add untrusted terminal input or environment overrides. |
| glibc | 2 / 1 | Core library present. Observed C.UTF-8, not CP1255. Keep locale and conversion settings controlled. Recheck native dependencies. |
| systemd | 2 / 1 | Libraries present, systemd-homed absent from PATH. No home-record processing. |
| ACL | 1 / 1 | Library present, setfacl absent from PATH. Review shared scratch ownership and symlink safety. |
| dpkg | 1 / 1 | dpkg-source absent from PATH. No runtime package installation or patch processing. |
| Perl | 1 / 1 | Perl present. No Archive/Tar.pm found under /usr or archive ingestion in the worker. Deferred upstream fix remains open. |

Selected references include [util-linux](https://security-tracker.debian.org/tracker/CVE-2026-78410),
[glibc](https://security-tracker.debian.org/tracker/CVE-2026-146838),
[SQLite](https://security-tracker.debian.org/tracker/CVE-2026-119374)
and [Perl](https://security-tracker.debian.org/tracker/CVE-2026-9538).

## Exact storage boundary

- Sydney private repository `marstriage-ai/dev/inference`, new tag
  `segformer-b0-e1-20261201-rc8`. Linux ARM64 only.
- Verified local index `sha256:18c3f6f6569b4dc47980271446bdbba3e96fae3a5055aff1150c4c87506936e2`.
- Verified child manifest `sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85`.
  Single-platform publication omits other index descriptors, including the
  attached provenance. Retain the original locally. If provenance must travel
  with the image, review the index separately.
- At 2026-12-28 16:41 UTC the read-only check matched the Sydney E1 bucket
  owner. Repository IMMUTABLE, AES256, scanOnPush true. Registry BASIC with
  empty rules. Tag and child digest absent. No repository policy, lifecycle
  policy, regional replication rule or enabled default-bus event pattern found.
  This does not inventory external consumers or prove effective IAM isolation.

## Before any upload

1. Obtain explicit approval for storing this private model and the residual
   findings in that account. Confirm authorized pull access and absence of
   external automation that could deploy or execute from this repository.
2. Recheck account, repository, new tag, automation and exact digests immediately
   before transfer. Stop if changed or if the tag exists. Refresh the DB when
   due and reassess new HIGH, CRITICAL, secrets or newly fixable findings.
3. Limit any authorization to the single tag and manifest above. No role,
   infrastructure, schedule or runtime changes. Do not reuse RC7 commands.
4. After a separately approved push, compare remote digest and confirm scan
   completion using DescribeImageScanFindings. Do not assume automatic scanning
   succeeded. Missing, failed or unexpected results keep runtime blocked.
   [ECR scan behavior](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-scanning.html)

## Runtime remains on HOLD

The local validation added no-new-privileges. A separate read-only Docker probe
with UID 10001 and all capabilities dropped, without that additional option,
showed CapEff zero but NoNewPrivs zero. Nine setuid files remain. Do not infer
Fargate behavior from the local probe. Evaluate stripping unnecessary setuid
bits in a new candidate or demonstrate equivalent protection before running.
The current task also has a UID 0 scratch initializer sharing the task role.
Review this separately, including writable scratch permissions. Terraform still
uses RC7 naming and inputs. Update and retest before any deployment, and keep
the pre-existing Lambda and dispatcher locks. A push is never a runtime approval.
