# E1.14.2 • Correction mask reconciliation

Runtime HOLD. The classifier lives outside the ten-file RC1 API package. The existing submission flow, AWS roles, live storage, original Batch C evidence and local inline SQLite masks are unchanged. This stage verifies a backend policy against an isolated, versioned memory store. It grants no production cleanup authority.

## Contract

[Inventory](mask_inventory.py) accepts a single bucket, a mapping from exact Version records to immutable mask bytes, the review events and all attempt outcomes by version. Default completeness is false. A caller must know the complete event and writer inventory for that scope. A paginated owner queue or an absent event alone cannot prove completeness.

| Result | Handling |
| --- | --- |
| REFERENCED | Keep the exact bucket, key and version pinned by a correction event. A reference takes priority over a failed retry. |
| HOLD_INCOMPLETE | Preserve unreferenced objects when the snapshot is partial or a reference cannot be verified. |
| HOLD_INTEGRITY | Preserve an unexpected bucket, invalid review key, missing version or changed bytes. |
| HOLD_UNRESOLVED | Preserve versions with missing provenance, active writers, uncertain commits or any outcome other than a confirmed C29/C32 failure. |
| CANDIDATE | Every recorded attempt ended in one of the two definite failures and the complete history has no matching reference. No automatic deletion. |

C29 requires a rejected conditional commit and the final conflict. C32 requires observed bad read-back before any commit and a checksum mismatch. The synthetic storage retains the original bytes. A mismatch in the stored bytes themselves is held for investigation. The error text alone cannot authorize quarantine.

## Offline behavior

[The memory adapter](../../../offline/reconciliation/masks.py) registers writers on upload or conditional reuse, including concurrent attempts on the same version. It completes each attempt after the real ReviewService submission stage. Registration and source lookup are simulated. The dry run never moves an object. Explicit simulated isolation rechecks references and writers under the same process lock and records the exact version and outcomes. Repeating isolation has no further effect. A restored version is held, and restoration refuses to replace an active key. A later retry can create a fresh version without changing quarantined bytes.

The lock, event map, quarantine and audit trail exist only in memory for the experiment. They do not survive process loss or coordinate distributed writers. No S3 or DynamoDB reconciliation adapter is connected. Live use would need authoritative durable attempt tracking, a complete version inventory, exclusion of concurrent writers across hosts, independently verifiable recovery and separate authorization. Existing unknown objects remain on hold.

## Verification

Run the prepared regression from the repository root.

```sh
.venv/bin/python -IB offline/check_ci.py
```

[Submission tests](../tests/test_mask_reconciliation.py) include a paused concurrent writer, ambiguous outcomes before and after commit, conflicting requests, exact-version protection, retries, restoration, incomplete snapshots and integrity failures. For real exported synthetic masks, use the [viewer export checks](../../../frontend/e1-offline/README.md) with a dedicated output directory. No cloud access is required.
