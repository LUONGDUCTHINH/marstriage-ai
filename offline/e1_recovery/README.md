# E1.13.1 | A01 offline recovery lab

**HOLD. No live interface, credentials, cloud transport or approval.** This is a standalone fault model alongside E1.9.8N/O. It models concurrency and recovery across local processes. It does not replace the previous request serializer or wire a controller into the application.

From the repository root, run the suite with Python 3.11 or newer.

```sh
.venv/bin/python -IB offline/e1_recovery/acceptance.py
```

Every test creates a private temporary working directory. Only the harness provisions synthetic fixtures. Worker processes use an isolated interpreter, minimal environment and audit checks for network, credential-file and subprocess access. All request effects are rows in the simulator. The workers do not receive real account IDs, session tokens or deployment credentials. The fixed package digest is an identity field for comparison, not verification of deployed code.

## Invariants

- The same admission file is shared by competing workers. BEGIN IMMEDIATE and a single permit serialize claims. CLAIMED precedes preparation, ZERO_OWED precedes the modeled change, and CONSUMED is committed before a simulated request. Each step validates the previous records. A crash does not grant a replacement slot. A fresh fixture is a separate experiment.
- A second file models the provider, its clock and its trace. The supervisor uses only this file, so a locked admission journal cannot block its emergency response. A real monotonic watchdog detects stalled processes even if the scenario clock stops. The one-second lab lease and the synthetic 30–120 window are test values only.
- The supervisor requires a clean baseline before indicating readiness. A missing heartbeat, stale observation, insufficient margin or changed state prevents forward progress. Uncertainty keeps an incident open. A returned zero cannot clear it. Only an ordinary reconciled path may produce CLOSED_MOCK. This describes recovery and is independent of the simulated response verdict.
- The fallback worker models one delivery at virtual second 300. The harness supplies the tick and launches the worker. No timer or notification is installed on the Mac. ALERT is only a local trace entry. In the negative control, both processes die, fallback restores zero and a delayed write at 301 reopens the simulated target. Passing this test means the failure was reproduced.

## Limits

The three processes share a Mac, filesystem and trust boundary. SQLite is local, not a distributed lock. Copying or rolling back a fixture, host failure, unavailable provider state, real time skew, permission enforcement and remote response delivery are outside this model. Serialization inside the mock provider is stronger than a real network boundary. A real service must enforce durable unique admission and reconcile or prevent unresolved writes. Independent recovery must survive loss of the operator or host and include a verified escalation path. No online integration, live KMS validation, A01 reuse or A02–A12 authorization follows.
