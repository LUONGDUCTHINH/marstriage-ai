# Three-minute demo | MARSTRIAGE-AI

**Opening line** — “A reviewer needs to see where a segmentation is uncertain, change a region and keep the original prediction. I’ll show that workflow on one image.”

## Choose the route before presenting

- **Portable** — Extract the entire kit. Open index.html and choose Open demo. The example is synthetic, with three independent review exercises on the same input. No model executes in this route.
- **Prepared Mac** — Open [Start-E1.command](../../frontend/e1-offline/Start-E1.command) or follow the [CPU instructions](../../frontend/e1-offline/local/README.md). Leave Terminal open. Choose **Thử ảnh tổng hợp**. This uses real inference on synthetic input. The first run loads the model. Check it before the session, then start a fresh page.
- Use a clean browser window. Close account consoles and private tabs. Keep the portable folder available if local weights or dependencies are missing.

## Walkthrough

| Time | Action | Talking point |
| --- | --- | --- |
| 0:00–0:30 | Identify the route and point to 13/13 files. | “The viewer checks the complete result before it draws anything.” |
| 0:30–1:00 | Choose **Phân đoạn**, set **Độ phủ** to 45%, drag the comparison handle, then select a pixel. | “These are four class IDs. The point probe reports the model or fixture values underneath the colors.” |
| 1:00–1:30 | Switch between **Entropy**, **Entropy hiệu chỉnh** and **Độ tin cậy**. | “The review score uses the most uncertain tenth of the raw entropy map. Calibration changes the confidence display.” |
| 1:30–2:15 | Open **Đánh giá → Chỉnh sửa**. Pick a different class, draw a small region, undo and redraw. Toggle **Xem mask gốc**. Enter “Demo correction only”. | “A reviewer can inspect the change. This demonstration edit makes no claim about ground truth.” |
| 2:15–2:45 | Select **Xem lại quyết định → Xác nhận**. Download the PNG. Open **Lịch sử → Tải JSON**. | “The decision is final for this session. The CPU export links the source and correction by digest.” |
| 2:45–3:00 | On the portable route, choose **Sai mã SHA-256** in **Kịch bản**, then restore **Kết quả hợp lệ**. On CPU, show the original report instead. | “Damaged results are hidden. The original prediction and correction stay separate.” |

## Questions to expect

**Why do the two scores differ?** The fixture uses engineered logits and scores 0.5294. The CPU produces its own predictions for the same synthetic image and scored 0.0019 on the verified Mac. The threshold is 0.5230. Both allow manual review.

**How reliable is it?** E1 achieved 76.97% primary test mIoU and only 22.88% IoU for big rocks. These are segmentation results. Terrain concern is illustrative and cannot establish a safe route.

**Is it live on AWS?** The demonstration is local. Separate tests cover a simulated service pipeline. AWS runtime remains on HOLD.

## Close safely

Export any required files before changing images or reloading. Browser history is tab-local. Stop the CPU server with Control+C. For a failed demo, switch to the synthetic route and identify it explicitly. No login, cloud retry or environment change belongs in the demonstration.
