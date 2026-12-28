# MARSTRIAGE-AI interfaces

The [portable viewer](e1-offline/README.md) uses a fixed synthetic dataset. The [CPU viewer](e1-offline/local/README.md) runs a private SegFormer-B0 checkpoint through a loopback service. The CPU viewer saves predictions and confirmed reviews in local SQLite. The portable demo keeps reviews in the tab only.

The older `local-demo/` expects a seven-file job API and external configuration. Use the E1 viewer for the thirteen-file contract. See the [demo guide](../docs/portfolio/DEMO.md) for the offline path. Cloud runtime remains HOLD.
