# MARSTRIAGE-AI research release candidate
Model: SegFormer-B0 E1, 3,715,172 parameters; frozen checkpoint SHA-256: fd8c0649b5ac221218245e2920170ce397a12ee365a44e5ff90285ddd1fe2e15.
Validation mIoU: 0.831145; prior primary test_min3 mIoU: 0.769658. E1 was selected on validation, not test. These test results predate calibration and review; no independent new test of the combined pipeline.
Temperature: 2.134896971053441; review uses top 10% mean normalized **uncalibrated** entropy, threshold 0.5229944672944172, >= comparison. Full output includes padding. Review flag does not guarantee error detection; no human correction measured.
Terrain concern is illustrative, not physical risk, traversability or safety certification. No autonomous navigation use. Training uses AI4MARS pinned revision 93dbb79de6cd234799750b6129fbfb3b197582fa. Dataset license/provenance should be confirmed before external distribution.
CPU smoke and six development parity checks are local evidence only. No AWS container build, target Linux ARM64 compatibility, peak RAM, cold-start, concurrency or load-test claims. Direct dependencies pinned; transitive dependencies need target-platform resolution/lock.
