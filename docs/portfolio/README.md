# MARSTRIAGE-AI | From rover pixels to a review decision

**Design question** — How can a reviewer find uncertain regions, inspect a prediction and change it without losing the original?

The E1 workflow combines a four-class segmentation model with a review score and a separate correction record. A single image can be traced from its input digest to the predicted mask, reviewer decision and corrected mask. The [demo script](DEMO.md) walks through that chain in three minutes.

## Three execution paths

```mermaid
flowchart TB
  subgraph P["Portable demonstration"]
    F["Fixed synthetic data"] --> V["13-file checks and viewer"]
    V --> M["Three independent review exercises"]
  end
  subgraph L["Real inference on the Mac"]
    I["Square PNG or JPEG"] --> S["Python on 127.0.0.1"]
    S --> C["SegFormer-B0 on CPU"]
    C --> R["13 verified files"]
    R --> B["Interactive layers and pixel probe"]
    B --> H["One decision per image session"]
  end
  M --> E["Local mask and JSON exports"]
  H --> E
  subgraph T["Separate source integration test"]
    J["Job API"] --> D["Dispatcher and mock queue"]
    D --> W["Worker and CPU prediction"]
    W --> A["Version-pinned results API"]
    A --> Q["Review service and SQLite audit"]
  end
```

The CPU viewer stores decisions in the tab. The backend test reopens SQLite and verifies one persisted event. Browser exports demonstrate interoperability with the mask format. The browser has no connection to that database or to AWS.

## What the engineering choices buy

| Choice | Behavior a reviewer can inspect | Limit |
| --- | --- | --- |
| Validation-only checkpoint selection | E1 scored 83.11% validation mIoU versus 83.04% for E0. DeepLabV3+ scored 83.35% on the primary test versus E1 at 76.97%. | A small validation gain did not carry over to this test. E1 big-rock IoU was 22.88%. |
| Separate confidence and triage | Temperature scaling changes displayed probabilities. Ranking uses mean raw normalized entropy over the most uncertain 10% of pixels, with a threshold of 0.5229944673. | The development assessment flagged 145 of 690 images and captured 44.53% of high-error images. Confident errors can escape review. |
| Versioned references and checksums | The source API checks ownership before object reads. The viewer verifies file names, sizes and SHA-256 digests before rendering. | A checksum detects changes relative to its reference. A trusted reference still matters. |
| Separate prediction and correction | A correction is a grayscale PNG containing IDs 0–3. A reason is required for correction and rejection. The original prediction remains intact. | Review impact on accuracy has yet to be measured. C29 and C32 can leave unreferenced masks after a failed simulated transaction or readback. |

The [model card](../../services/research_v1/inference/bundle/MODEL_CARD.md) identifies the frozen checkpoint. The [research table](../../README.md#model-comparison) includes the shared-image split caveat and annotation coverage.

## Verification

These are recorded local results from E1.10.1–4B. Counts have different scopes and overlap.

| Evidence | Observed result | Reproduction boundary |
| --- | --- | --- |
| E1.10.1 [contract](../../offline/e1_results/README.md) | 19 checks, 13 files, 10 scenarios, one renderable | Synthetic data and in-memory storage |
| E1.10.2–3 [viewer](../../frontend/e1-offline/README.md) | Chromium at 1360, 390 and 320 px. Corrections passed the RC1 PNG validator. | Narrow screens use touch emulation |
| E1.10.4 [source tests](../../services/research_v1/tests/) | 62 pytest cases passed including 17 foundation cases. One return-value warning in test_dynamo. Two helpers checked 27 HTTP and 20 review behaviors separately. | Private model, mocked services, local SQLite. Helper checks need explicit execution |
| E1.10.4 source journey | Redelivery caused zero extra inferences. Replaying the same review yielded one audit event after reopening SQLite. | Local composition of current functions. Cloud delivery and concurrency remain unverified |
| E1.10.4B [CPU integration](../../frontend/e1-offline/local/README.md) | A synthetic PNG reproduced the earlier CPU mask digest. One AI4MARS validation image produced 93.62% bedrock and 6.38% sand by predicted pixel count. | One functional example without label comparison. No inference benchmark or accuracy estimate |

## Operational handoff

The [AWS diagram](../../README.md#system-architecture) is a target design. The isolated A01 retest remains deferred. The previous attempt is consumed. Keep runtime HOLD, including A02–A12. Historical read-only evidence does not establish current cloud state or runtime KMS behavior. Independent recovery, late or competing writes and durable single-use authority still need resolution. Preserve the orphan candidates and review evidence.

E1.10.5 is documentation and packaging only. No account access is required. The local workspace includes untracked implementation files and private dependencies. Before any external handoff, check the exact release inventory, contributor attribution, code and dataset rights, and secret scan results. Exclude weights, rover imagery, private screenshots, review histories, account data, signed links, raw logs, infrastructure state and plans. No publication or release approval is implied.
